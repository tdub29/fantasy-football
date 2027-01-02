"""Write site/data/idp-prospects.js: draft-day IDP ranks for the open NFL classes and current college defenders.

Nothing beat draft pick in the held-out comparison (notes/prospect-research/idp-prospect-charter.md), so the
rank is build_idp_prospects.M0: a log-pick curve per position, which is pick order inside a position and only
decides how positions interleave. College players are read on that curve at the median pick of the public mocks
that name them. A college player no mock names gets no rank, only his 2026 college line in yuH scoring.

    python projections/serve_idp_prospects.py              # refreshes the mocks; fits on the committed inputs
    python projections/serve_idp_prospects.py freeze       # once: every model's 2024-2026 order, before those classes close
    python projections/serve_idp_prospects.py --self-check # checks the written file
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import pathlib
import re
import sys

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "site" / "data")]
import build_idp_prospects as idp  # noqa: E402
import build_mock_consensus as mocks  # noqa: E402

OUT = idp.ROOT / "site" / "data" / "idp-prospects.js"
FREEZE = idp.ROOT / "notes" / "prospect-research" / "experiments" / "idp-prospective-2024-2026.json"
SEASON, NEXT = 2026, 2027
OPEN = range(idp.LAST_MATURE + 1, idp.LAST_DRAFT + 1)
# Mock spelling -> ESPN roster spelling, each checked against one same-school defender.
ALIAS = {"samuel omosigho": "sammy omosigho", "oj frederique": "romanas frederique", "tae johnson": "brauntae johnson"}
MIN_MOCKS = 4               # below this a median is one site's opinion; the last good file stays
PER_CLASS = 30              # college players without a mock, per position and class
GROUP = {**dict.fromkeys(["DL", "DE", "DT", "NT", "EDGE", "IDL", "DI"], "DL"),
         **dict.fromkeys(["LB", "OLB", "ILB", "MLB"], "LB"), **dict.fromkeys(["DB", "CB", "S", "SAF", "FS", "SS"], "DB")}


def training() -> pd.DataFrame:
    d = pd.read_csv(idp.INPUTS)
    return d[d.season <= idp.LAST_MATURE]


def rank(rows: list[dict]) -> None:
    """Adds rk (across positions) and pr (inside one) to rows that have a pick. Equal picks share a rank."""
    have = [r for r in rows if r.get("pk")]
    te = pd.DataFrame({"pos": [r["p"] for r in have], "role": "", "pick": [float(r["pk"]) for r in have]})
    te["v"] = idp.ridge(training(), te, "M0", 0.0)
    for p, g in te.groupby("pos"):
        assert idp.spear(g.v.round(9), -g.pick) > .9999, f"{p}: the curve must fall with pick"
    te["rk"] = te.v.round(9).rank(method="min", ascending=False).astype(int)
    te["pr"] = te.groupby("pos").pick.rank(method="min").astype(int)
    for r, a, b in zip(have, te.rk, te.pr):
        r["rk"], r["pr"] = int(a), int(b)


def drafted() -> dict:
    d = pd.read_csv(idp.INPUTS)
    d = d[d.season.isin(OPEN)]
    ros = pd.concat([pd.read_parquet(idp.CACHE / f"roster_{y}.parquet")[["gsis_id", "sleeper_id"]] for y in OPEN])
    sid = ros.dropna().drop_duplicates("gsis_id", keep="last").set_index("gsis_id").sleeper_id
    dump = json.loads((idp.ROOT / "players-nfl.json").read_text(encoding="utf-8"))
    by_gsis = {str(v["gsis_id"]).strip(): k for k, v in dump.items() if v.get("gsis_id")}
    by_name = {}
    for k, v in dump.items():
        by_name.setdefault((mocks.norm_name(v.get("full_name") or ""), v.get("years_exp")), []).append(k)
    n = idp.nfl_seasons()
    pts = n.merge(d[["gsis_id", "season"]].rename(columns={"gsis_id": "player_id", "season": "dy"}), on="player_id")
    pts = pts[pts.season >= pts.dy].groupby("player_id").pts.sum()
    last = pd.read_parquet(idp.CACHE / "players.parquet").dropna(subset=["gsis_id"]).drop_duplicates("gsis_id").set_index("gsis_id").last_season
    # Ranked as listed at the draft and before anyone is dropped, so a Sleeper relabel or a cut never moves a rank.
    every = [{"p": r.pos, "pk": int(r.pick)} for r in d.itertuples()]
    rank(every)
    out, lost, gone = [], [], []
    for r, k in zip(d.itertuples(), every):
        i = sid.get(r.gsis_id) or by_gsis.get(r.gsis_id)
        if not i or str(i) not in dump:
            same = [k for k in by_name.get((mocks.norm_name(r.name), SEASON - r.season), []) if GROUP.get(dump[k].get("position"))]
            i = same[0] if len(same) == 1 else None
        if not i:
            lost.append(f"{r.name} {r.season} #{r.pick}")
            continue
        s = dump[str(i)]
        pos = GROUP.get(s.get("position"))   # only to drop a player who moved to offense
        if not pos or (not s.get("team") and last.get(r.gsis_id, 0) < SEASON):
            gone.append(f"{r.name} {r.season} #{r.pick}" + ("" if pos else f" ({s.get('position')})"))
            continue
        out.append({"id": str(i), "n": s.get("full_name") or r.name, "p": r.pos, "r": r.role, "y": int(r.season), "rd": int(r.round),
                    "pk": int(r.pick), "sch": r.college, "t": s.get("team") or "FA", "pts": round(float(pts.get(r.gsis_id, 0.0)), 1),
                    "rk": k["rk"], "pr": k["pr"]})
    assert len({r["id"] for r in out}) == len(out), "one Sleeper id on two picks"
    print(f"drafted {OPEN[0]}-{OPEN[-1]}: {len(out)} of {len(d)}; no Sleeper id: {lost}; "
          f"left out, moved to offense or on no NFL roster this season: {gone}")
    return {r.pop("id"): r for r in out}


# ---------------------------------------------------------------- college

def college_pool() -> pd.DataFrame:
    """Every FBS defender on a 2026 roster with his 2026 box-score line and first draft class."""
    con = idp.db()
    bpm, ps, ros, rec = idp.bio_frames(con)
    b = pd.read_parquet(idp.CACHE / "cfb" / f"player_box_{SEASON}.parquet")
    b["cid"], b["team_id"] = b.athlete_id.astype("Int64"), pd.to_numeric(b.team_id, errors="coerce")
    use = {"totalTackles": "tkl", "soloTackles": "solo", "tacklesForLoss": "tfl", "sacks": "sk", "passesDefended": "pd", "interceptions": "int"}
    for c in use:
        b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0.0)
    b.loc[b.category != "interceptions", "interceptions"] = 0.0   # the passing rows reuse the column
    b = b[b.category.isin(["defensive", "interceptions"])]
    box = b.groupby("cid")[list(use)].sum().rename(columns=use)
    tg = b.groupby("team_id").game_id.nunique()
    r = ros[(ros.season == SEASON) & ros.athlete_id.notna()].drop_duplicates("athlete_id").rename(columns={"athlete_id": "cid"})
    cur = ps[ps.season == SEASON].drop_duplicates("player_id").set_index("player_id")
    r["sch"], r["lvl"] = r.cid.map(cur.pos_team), r.cid.map(cur.fbs_class)
    r = r[r.lvl.notna()].join(box, on="cid")
    bio = bpm.player_bio(ps[ps.player_id.isin(r.cid)], ros[ros.athlete_id.isin(r.cid)], rec)
    r["stars"] = r.cid.map(bio.stars)
    r["cls"] = np.maximum(NEXT, r.cid.map(bio.hs_class).astype(float) + 3)
    r["tg"] = r.team_id.map(tg)
    s = idp.yuh_scoring()
    # The league's own weights on what a college box score records. It has no forced fumbles or QB hits.
    r["cy"] = (s["idp_tkl_solo"] * r.solo + s["idp_tkl_ast"] * (r.tkl - r.solo) + s["idp_tkl_loss"] * r.tfl
               + s["idp_sack"] * r.sk + s["idp_pass_def"] * r.pd + s["idp_int"] * r["int"]) / r.tg
    return r


def mock_picks(pool: pd.DataFrame):
    """(cid -> consensus, cid -> mock position, sources, failed, defenders no roster row matched)."""
    mocks.get = functools.lru_cache(None)(mocks.get)
    key = lambda n, s: (ALIAS.get(mocks.norm_name(n), mocks.norm_name(n)), mocks.norm_school(s))
    index = {}
    for r in pool.itertuples():
        index.setdefault(key(r.full_name, r.sch or ""), []).append(int(r.cid))
    found, sources, failed, parsed = {}, [], [], {}
    for sid, name, parse, urls in mocks.SOURCES:
        try:
            date, rows = parse(urls)
            depth = max(p for p, _, _ in rows)
            if len({p for p, _, _ in rows}) < 0.9 * depth:
                raise ValueError(f"partial parse: {len(rows)} picks of {depth}")
            if (dt.date.today() - dt.date.fromisoformat(date)).days > mocks.MAX_AGE_DAYS:
                raise ValueError(f"stale: dated {date}")
        except Exception as e:  # noqa: BLE001  reported, never filled in
            failed.append({"id": sid, "name": name, "why": f"{type(e).__name__}: {e}"[:160]})
            continue
        parsed[sid] = rows
        for pick, n, s in rows:
            ids = index.get(key(n, s), [])
            if len(ids) == 1:
                found.setdefault(str(ids[0]), []).append((sid, pick, date))
        sources.append({"id": sid, "name": name, "date": date, "picks": len(rows), "depth": depth})
    if len(sources) < MIN_MOCKS:
        raise SystemExit(f"only {len(sources)} mock drafts loaded, {MIN_MOCKS} needed; the last file is kept")
    listed = {}   # the two long mocks also print a position
    if "tankathon" in parsed:
        t = mocks.get("https://www.tankathon.com/nfl/mock_draft")
        for n, sp in re.findall(r'class="mock-row-name">([^<]+)<.*?class="mock-row-school-position">([^<]+)<', t, re.S):
            pos, _, sch = mocks.text(sp).partition("|")
            listed[key(mocks.text(n), sch.strip())] = pos.strip()
    if "drafttek" in parsed:
        for rd in (1, 2, 4, 6):
            for c in re.split(r'<div class="pick-card', mocks.get(mocks.DT.format(rd)))[1:]:
                m = re.search(r'pick-player-name[^>]*>(.*?)</div>.*?pick-school-pos">\s*<span>(.*?)</span>.*?<span>([^<]*)</span>\s*</div>', c, re.S)
                if m:
                    listed.setdefault(key(mocks.text(m.group(1)), mocks.text(m.group(2))), mocks.text(m.group(3)))
    lost = sorted({f"{k[0]} ({k[1]}) {p}" for k, p in listed.items() if GROUP.get(p.split("/")[0]) and len(index.get(k, [])) != 1})
    # shortcut: no memory of a mock that later drops a player, so a drop can move him up; add `seen` as
    # build_mock_consensus keeps it if a rank ever jumps for that reason.
    players, _ = mocks.build_players(found, sources, {}, dt.date.today().isoformat())
    pos = {str(index[k][0]): p for k, p in listed.items() if len(index.get(k, [])) == 1}
    return players, pos, sources, failed, lost


def college():
    pool = college_pool()
    picks, listed, sources, failed, lost = mock_picks(pool)
    pool["mpos"] = pool.cid.astype(str).map(listed)
    first = lambda v: str(v).split("/")[0]
    pool["p"] = [GROUP.get(first(m)) or GROUP.get(e) if pd.notna(m) else GROUP.get(e) for m, e in zip(pool.mpos, pool.position_abbreviation)]
    # A mock that lists him on offense settles it; ESPN's listing decides only when no mock printed one.
    offense = pool.mpos.notna() & ~pool.mpos.map(lambda m: first(m) in GROUP)
    pool = pool[pool.p.notna() & ~offense].copy()
    pool["pk"] = pool.cid.astype(str).map({k: v["pick"] for k, v in picks.items()})
    pool.loc[pool.pk.notna(), "cls"] = NEXT
    line = pool[pool.pk.isna() & (pool.cy > 0)].sort_values("cy", ascending=False)
    pool = pd.concat([pool[pool.pk.notna()], line.groupby(["p", "cls"]).head(PER_CLASS)])
    out = []
    nz = lambda v: 0.0 if pd.isna(v) else float(v)
    for r in pool.itertuples():
        m = picks.get(str(r.cid)) if pd.notna(r.pk) else None
        num = lambda v, k=1: None if pd.isna(v) else round(float(v), k)
        out.append({"cid": str(r.cid), "n": r.full_name.replace(" ESPN ", " "),   # the 2026 roster file has one name with the word in it
                    "p": r.p, "sch": r.sch, "lvl": r.lvl, "cls": int(r.cls),
                    # One season of sacks is too little to call a college linebacker a rusher.
                    "r": "OFF" if r.p == "LB" else idp.role_of(r.p, first(r.mpos) if pd.notna(r.mpos) else None, None, r.position_abbreviation, None, nz(r.weight) or 250, 0, 0),
                    "pk": m and m["pick"], "lo": m and m["lo"], "hi": m and m["hi"], "nm": m and m["n"], "thin": bool(m and m.get("thin")) or None,
                    "cy": num(r.cy, 2), "tkl": num(r.tkl), "tfl": num(r.tfl), "sk": num(r.sk), "pd": num(r.pd), "int": num(r.int),
                    "tg": num(r.tg, 0), "st": num(r.stars, 0), "ht": num(r.height, 0), "wt": num(r.weight, 0)})
    rank(out)
    out = [{k: v for k, v in r.items() if v is not None} for r in out]
    out.sort(key=lambda r: (r.get("rk", 9999), r["cls"], -r.get("cy", 0)))
    print(f"college: {sum('rk' in r for r in out)} in mocks, {sum('rk' not in r for r in out)} on production")
    print("mocks:", [(s["id"], s["date"], s["picks"]) for s in sources], "failed:", failed)
    print("defenders in a mock with no single roster match:", lost)
    return out, sources, failed


def load() -> dict:
    raw = OUT.read_text(encoding="utf-8")
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])


def moves(old: list[dict], new: list[dict]) -> None:
    """Log what a refresh did to the college order: a mock that drops a player can move ranks with no other sign."""
    was, now = ({r["cid"]: r for r in rows if "rk" in r} for rows in (old, new))
    far = sorted((k for k in was.keys() & now.keys()), key=lambda k: -abs(now[k]["rk"] - was[k]["rk"]))[:5]
    print(f"college ranks: {len(was)} before, {len(now)} now; lost a rank: {[was[k]['n'] for k in was.keys() - now.keys()]}; "
          f"largest moves: {[(now[k]['n'], was[k]['rk'], now[k]['rk']) for k in far]}")
    if len(was.keys() - now.keys()) > len(was) / 3:
        raise SystemExit("over a third of ranked college defenders lost their rank; the last file is kept")


def serve() -> None:
    nfl = drafted()
    col, sources, failed = college()
    if OUT.exists():
        moves(load()["college"], col)
    t = training()
    res = json.loads(idp.RESULT.read_text(encoding="utf-8"))
    doc = {"generated": dt.date.today().isoformat(), "modelId": res["model"], "league": "yuH", "season": SEASON, "next": NEXT,
           "fit": [int(t.season.min()), int(t.season.max()), len(t)],
           "test": {p: {"n": r["n"], "pick": r["rho"]["M0"], "line": r["rho"]["C0"]} for p, r in res["positions"].items()},
           "mocks": sources, "failed": failed, "nfl": nfl, "college": col}
    assert all(r["serve"] == "M0" for r in res["positions"].values()), "a richer model passed; serve it instead of pick"
    OUT.write_text("window.IDP_PROSPECTS = " + json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
    self_check()


def freeze() -> None:
    """Every model's prediction for the open classes, by position as drafted. Refuses to overwrite."""
    if FREEZE.exists():
        raise SystemExit(f"{FREEZE.name} exists; a freeze is written once")
    d, tr = pd.read_csv(idp.INPUTS), training()
    te = d[d.season.isin(OPEN)].copy()
    for m in idp.MODELS:
        te[m] = idp.ridge(tr, te, m, idp.pick_alpha(tr, m))
    rows = json.loads(te[["season", "pick", "name", "gsis_id", "pos", "role", *idp.MODELS]].round(5).to_json(orient="records"))
    body = json.dumps(rows, separators=(",", ":"))
    FREEZE.write_text(json.dumps({"model": "yuh-idp-prospect-rank-v1", "frozen": dt.date.today().isoformat(), "served": "M0",
                                  "target": "sqrt of yuH points in NFL seasons 1-3", "closes": {str(c): f"after the {c + 2} regular season" for c in OPEN},
                                  "rows_sha256": hashlib.sha256(body.encode()).hexdigest(), "rows": rows}, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(f"{FREEZE.name}: {len(rows)} rows")


def self_check() -> None:
    d = load()
    for rows in (list(d["nfl"].values()), d["college"]):
        for p in idp.POS:
            g = sorted((r for r in rows if r["p"] == p and "rk" in r), key=lambda r: r["pk"])
            assert len(g) > 10 and all(a["pr"] <= b["pr"] and a["rk"] <= b["rk"] for a, b in zip(g, g[1:])), f"{p} is not in pick order"
            assert all(r["r"] in idp.ROLES[p] for r in rows if r["p"] == p)
    ids = [r["cid"] for r in d["college"]]
    assert len(set(ids)) == len(ids) and all(r["cls"] >= d["next"] for r in d["college"])
    assert all("rk" in r or "cy" in r for r in d["college"])
    print(f"self-check ok: {len(d['nfl'])} drafted, {len(ids)} college, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "serve"
    {"serve": serve, "freeze": freeze, "--self-check": self_check}[arg]()
