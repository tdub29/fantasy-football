"""IDP prospect ranking on yuH scoring: inputs, held-out comparison with draft pick, served payload.

Contract, folds and pass rule: notes/prospect-research/idp-prospect-charter.md, committed before the
first held-out score. Steps, each reading only what the one before wrote:

    python projections/build_idp_prospects.py inputs       # nflverse cache, prospect store, fetch_idp_college.py
    python projections/build_idp_prospects.py score        # idp-prospect-inputs.csv -> held-out rows and verdicts
    python projections/build_idp_prospects.py self-check

NFLVERSE_CACHE and PROSPECT_DB point `inputs` at the shared caches, which it only reads.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import pathlib
import sqlite3
import sys

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = pathlib.Path(os.environ.get("NFLVERSE_CACHE") or HERE / "nflverse-cache")
DB = pathlib.Path(os.environ.get("PROSPECT_DB") or HERE / "prospect-db" / "prospect.sqlite")
ESPN = HERE / "idp-prospect-cache" / "espn-college"
INPUTS = HERE / "idp-prospect-inputs.csv"
HELDOUT = HERE / "idp-prospect-heldout.csv"
RESULT = ROOT / "notes" / "prospect-research" / "experiments" / "IDP1.json"

FIRST, LAST_MATURE, LAST_DRAFT = 2008, 2023, 2026   # nflverse has no defensive TFL or QB hits for 2003-2007
WINDOW = 3
TEST = range(2013, LAST_MATURE + 1)
POS = ("DL", "LB", "DB")
ROLES = {"DL": ("EDGE", "IDL"), "LB": ("OFF", "RUSH"), "DB": ("CB", "S")}
PD_FROM = 2016              # ESPN's college line reads 0 passes defended for everyone before this
ALPHAS = (1.0, 10.0, 30.0, 100.0, 300.0, 1000.0)
PROD = ["tkl_best", "tkl_final", "sack_best", "int_rate", "ff_rate"]
BODY = ["age", "college_years", "stars", "power", "weight", "forty"]
# name -> (pick curve per, features, feature slopes per)
MODELS = {"M0": ("pos", [], "pos"), "M1": ("role", [], "pos"), "M2": ("role", PROD, "pos"),
          "M2r": ("role", PROD, "role"), "M3": ("role", PROD + BODY, "pos")}
LADDER = ("M1", "M2", "M2r", "M3")
SAFETY = ("S", "SAF", "FS", "SS")


def yuh_scoring() -> dict:
    return json.loads((ROOT / "Leagues" / "yuH" / "league.json").read_text(encoding="utf-8"))["scoring_settings"]


def yuh_points(d: pd.DataFrame, s: dict) -> pd.Series:
    """yuH points from nflverse season rows. nflverse keeps a tackle that drew an assist in its own
    column; the official solo count, which Sleeper scores, is the two added."""
    v = lambda *names: sum(pd.to_numeric(d[n], errors="coerce").fillna(0.0) for n in names if n in d)
    return (s["idp_tkl_solo"] * v("def_tackles_solo", "def_tackles_with_assist")
            + s["idp_tkl_ast"] * v("def_tackle_assists") + s["idp_tkl_loss"] * v("def_tackles_for_loss")
            + s["idp_sack"] * v("def_sacks") + s["idp_sack_yd"] * v("def_sack_yards")
            + s["idp_qb_hit"] * v("def_qb_hits") + s["idp_int"] * v("def_interceptions")
            + s["idp_int_ret_yd"] * v("def_interception_yards") + s["idp_pass_def"] * v("def_pass_defended")
            + s["idp_ff"] * v("def_fumbles_forced")
            + s["idp_fum_rec"] * v("def_fumble_recovery_opp", "fumble_recovery_opp")
            + s["idp_fum_ret_yd"] * v("def_fumble_recovery_yards_opp", "fumble_recovery_yards_opp")
            + s["idp_def_td"] * v("def_tds") + s["idp_safe"] * v("def_safety", "def_safeties")
            + s["idp_blk_kick"] * v("def_punt_blocks", "def_pat_blocks", "def_fg_blocks"))


def nfl_seasons() -> pd.DataFrame:
    """player_id, season, games, pts: closed regular seasons 2008-2025, then 2026 to date."""
    s = yuh_scoring()
    old = pd.read_csv(ROOT / "historical" / "idp_stats" / "_all_season.csv", low_memory=False)
    old = old[(old.season_type == "REG") & old.season.between(FIRST, 2024)]
    new = pd.read_parquet(CACHE / "stats_player_reg_2025.parquet")
    wk = pd.read_parquet(CACHE / "stats_player_week_2026.parquet")
    wk = wk[wk.season_type == "REG"]
    out = [pd.DataFrame({"player_id": d.player_id, "season": d.season, "pts": yuh_points(d, s),
                         "games": d["games"] if "games" in d else 1}) for d in (old, new, wk)]
    a = pd.concat(out).dropna(subset=["player_id"])
    return a.groupby(["player_id", "season"], as_index=False)[["pts", "games"]].sum()


# ---------------------------------------------------------------- college

def db() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def num(v) -> float:
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return np.nan


def espn_lines(ids) -> pd.DataFrame:
    """One row per player, season and team from the cached ESPN college career lines."""
    rows = []
    for i in ids:
        f = ESPN / f"{int(i)}.json"
        if not f.exists():
            continue
        for c in json.loads(f.read_text(encoding="utf-8")).get("categories", []):
            if c["name"] == "defensive":
                rows += [{"cid": int(i), "season": int(x["season"]["year"]), "team_id": num(x.get("teamId")),
                          **{k: num(v) for k, v in zip(c["names"], x["stats"])}} for x in c["statistics"]]
    return pd.DataFrame(rows).rename(columns={
        "totalTackles": "tkl", "soloTackles": "solo", "assistTackles": "ast", "sacks": "sack",
        "passesDefended": "pd", "interceptions": "int", "fumblesForced": "ff"})


def college_seasons(lines: pd.DataFrame, con) -> pd.DataFrame:
    """One row per cid and season with tg, the games his team played."""
    g = pd.read_sql("SELECT season, team_id, COUNT(*) tg FROM cfb_team_game GROUP BY season, team_id", con)
    g["team_id"] = pd.to_numeric(g.team_id, errors="coerce")
    x = lines.merge(g, on=["season", "team_id"], how="left")
    # Opponent files list an FCS school only for its games against FBS teams, so a short count is not
    # its schedule; 12 is used instead. 2020 schedules really were short.
    x["tg"] = x.tg.where((x.tg >= 8) | ((x.season == 2020) & (x.tg >= 4)), 12.0)
    stats = ["tkl", "solo", "ast", "sack", "int", "ff", "pd"]
    x[stats] = x[stats].fillna(0.0)
    return x.groupby(["cid", "season"], as_index=False).agg({**{c: "sum" for c in stats}, "tg": "max"}).sort_values(["cid", "season"])


def college_features(s: pd.DataFrame) -> pd.DataFrame:
    """Career features per cid. Rates are per game his team played, so missed games count against him."""
    s = s.assign(tkl_g=s.tkl / s.tg, sack_g=s.sack / s.tg)
    b = s.groupby("cid")
    f = pd.DataFrame({"tkl_best": b.tkl_g.max(), "tkl_final": b.tkl_g.last(), "sack_best": b.sack_g.max(),
                      "int_rate": b["int"].sum() / b.tg.sum(), "ff_rate": b.ff.sum() / b.tg.sum(),
                      "c_tkl": b.tkl.sum(), "c_sack": b.sack.sum(), "c_int": b["int"].sum(), "c_ff": b.ff.sum(),
                      "c_seasons": b.size(), "c_last": b.season.max()})
    f["c_pd"] = b.pd.sum().where(b.season.min() >= PD_FROM)
    return f


def role_of(pos, draft_pos, comb, ros, nfl, weight, tkl, sack) -> str:
    """Role from what was listed by draft day. The NFL listing decides only a 'DB' nothing else split."""
    if pos == "DL":
        for p in (comb, draft_pos, ros):
            if p in ("DT", "NT"):
                return "IDL"
            if p in ("DE", "EDGE", "OLB"):
                return "EDGE"
        return "IDL" if weight >= 280 else "EDGE"
    if pos == "LB":
        if comb in ("DE", "EDGE", "DL") or draft_pos == "EDGE":
            return "RUSH"
        return "RUSH" if weight >= 235 and tkl > 0 and sack / tkl >= 0.07 else "OFF"
    for p in (comb, draft_pos, ros, nfl):
        if p == "CB":
            return "CB"
        if p in SAFETY:
            return "S"
    return "CB"


def bio_frames(con):
    """Rosters and recruits shaped for build_prospect_model's linker and bio join."""
    import build_prospect_model as bpm
    import build_prospect_profile as bpp
    r = pd.read_sql("SELECT season, athlete_id, team_id, full_name, position_abbreviation, height, weight, "
                    "date_of_birth, experience_years, games_rostered FROM cfb_roster", con)
    r["athlete_id"] = pd.to_numeric(r.athlete_id, errors="coerce").astype("Int64")
    r["team_id"] = pd.to_numeric(r.team_id, errors="coerce")
    t = pd.read_sql("SELECT season, team_id, MAX(pos_team) pos_team, MAX(fbs_class) fbs_class "
                    "FROM cfb_receiving GROUP BY season, team_id", con)
    t["team_id"] = pd.to_numeric(t.team_id, errors="coerce")
    ps = r.rename(columns={"athlete_id": "player_id", "full_name": "name"})[
        ["season", "player_id", "team_id", "name", "games_rostered"]]
    ps = ps.dropna(subset=["player_id", "name"]).merge(t, on=["season", "team_id"], how="left")
    last_name = t.sort_values("season").drop_duplicates("team_id", keep="last").set_index("team_id").pos_team
    ps["pos_team"] = ps.pos_team.fillna(ps.team_id.map(last_name))
    ps["games"] = pd.to_numeric(ps.games_rostered, errors="coerce").fillna(0)
    rec = pd.read_sql("SELECT season, team_id, player_name, stars FROM cfb_recruit", con)
    rec["team_id"] = pd.to_numeric(rec.team_id, errors="coerce")
    rec["_k"] = rec.player_name.map(bpp.norm_name)
    return bpm, ps, r, rec


def write_inputs() -> None:
    con = db()
    bpm, ps, ros, rec = bio_frames(con)
    p = pd.read_parquet(CACHE / "players.parquet").dropna(subset=["gsis_id"]).drop_duplicates("gsis_id").set_index("gsis_id")
    d = pd.read_parquet(CACHE / "draft_picks.parquet")
    d = d[d.season.between(FIRST, LAST_DRAFT) & d.category.isin(POS)].reset_index(drop=True)
    d["espn_id"] = d.gsis_id.map(p.espn_id)
    how = {}
    d["cid"] = bpm.link_college(d, d.espn_id, ps, how)
    out = pd.DataFrame({"season": d.season, "pick": d.pick, "round": d["round"], "name": d.pfr_player_name,
                        "college": d.college, "nfl_team": d.team, "gsis_id": d.gsis_id, "cid": d.cid,
                        "link": pd.Series(how).reindex(d.index), "draft_pos": d.position, "pos": d.category})
    need = ESPN.parent / "drafted-ids.txt"
    need.parent.mkdir(exist_ok=True)
    need.write_text("\n".join(str(int(i)) for i in d.cid.dropna()))
    miss = [i for i in d.cid.dropna() if not (ESPN / f"{int(i)}.json").exists()]
    if miss:
        raise SystemExit(f"{len(miss)} college lines not cached; run: python projections/fetch_idp_college.py {need}")
    dup = out.cid.dropna()[out.cid.dropna().duplicated()]
    assert dup.empty, f"one college id on two picks: {dup.tolist()}"
    own = out.dropna(subset=["cid"]).set_index("cid")
    s = college_seasons(espn_lines(own.index), con)
    out = out.join(college_features(s[s.season < s.cid.map(own.season)]), on="cid")
    out["no_line"] = out.tkl_best.isna().astype(int)
    bio = bpm.player_bio(ps, ros, rec)
    rr = ros.dropna(subset=["athlete_id"]).merge(own.season.rename("dy"), left_on="athlete_id", right_index=True)
    last = rr[rr.season < rr.dy].sort_values("season").drop_duplicates("athlete_id", keep="last").set_index("athlete_id")
    c = pd.read_parquet(CACHE / "combine.parquet").dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id")
    pfr = d.pfr_player_id
    out["comb_pos"], out["forty"] = pfr.map(c.pos), pfr.map(c.forty)
    out["weight"] = pfr.map(c.wt).fillna(out.cid.map(last.weight).astype(float))
    out["ros_pos"], out["nfl_pos"] = out.cid.map(last.position_abbreviation), d.gsis_id.map(p.position)
    dob = pd.to_datetime(d.gsis_id.map(p.birth_date), errors="coerce")
    out["age"] = (pd.to_datetime(d.season.astype(str) + "-04-25") - dob).dt.days / 365.25
    out["stars"] = out.cid.map(bio.stars)
    yrs = out.season - out.cid.map(bio.hs_class).astype(float)
    out["college_years"] = yrs.where(yrs.between(2, 8))
    fbs = ps.dropna(subset=["fbs_class"]).merge(own.season.rename("dy"), left_on="player_id", right_index=True)
    fbs = fbs[fbs.season < fbs.dy].sort_values("season").drop_duplicates("player_id", keep="last").set_index("player_id").fbs_class
    out["power"] = out.cid.map(fbs).isin(["P4", "P5"]).astype(float)
    nz = np.nan_to_num
    out["role"] = [role_of(r.pos, r.draft_pos, r.comb_pos, r.ros_pos, r.nfl_pos, nz(r.weight, nan=250), nz(r.c_tkl), nz(r.c_sack))
                   for r in out.itertuples()]
    n = nfl_seasons().merge(out[["gsis_id", "season"]].dropna().rename(columns={"gsis_id": "player_id", "season": "dy"}), on="player_id")
    w = n[n.season.between(n.dy, n.dy + WINDOW - 1)]
    mature = out.season <= LAST_MATURE
    pts, gms = (out.gsis_id.map(w.groupby("player_id")[k].sum()) for k in ("pts", "games"))
    ppg = w[w.games >= 8].assign(v=lambda x: x.pts / x.games).groupby("player_id").v.max()
    out["y3"] = pts.fillna(0.0).where(mature)
    out["best_ppg"] = out.gsis_id.map(ppg).fillna(0.0).where(mature)
    # To date, for display on classes still open. No fit reads these two.
    out["sofar_pts"], out["sofar_g"] = pts.where(~mature), gms.where(~mature)
    assert not out.duplicated(["season", "pick"]).any() and (n.season == 2026).any()
    out.sort_values(["season", "pick"]).round(4).to_csv(INPUTS, index=False, lineterminator="\n")
    share = lambda c: (c, lambda s: s.notna().mean())
    print(f"{INPUTS.name}: {len(out)} drafted defenders")
    print(out.groupby("season").agg(n=("pick", "size"), linked=share("cid"), line=share("tkl_best"), age=share("age"), yrs=share("college_years"),
                                    stars=share("stars"), weight=share("weight"), forty=share("forty"), c_pd=share("c_pd"),
                                    power=("power", "mean")).round(2).to_string())
    print(pd.crosstab(out.season, out.role).T.to_string())
    db_ = out[out.pos == "DB"]
    named = ("CB",) + SAFETY
    bare = ~(db_.comb_pos.isin(named) | db_.draft_pos.isin(named) | db_.ros_pos.isin(named))
    print(f"DB split from the later NFL listing: {int(bare.sum())} of {len(db_)}")


# ---------------------------------------------------------------- fit

def design(tr: pd.DataFrame, te: pd.DataFrame, model: str):
    """Train and test matrices and the penalty mask. Medians and scales come from training rows only."""
    curve, feats, slope = MODELS[model]
    key = lambda d, by: d.pos if by == "pos" else d.pos + d.role
    A, B, pen = [], [], []

    def add(a, b, p):
        A.append(np.asarray(a, float))
        B.append(np.asarray(b, float))
        pen.append(p)

    for lv in sorted(set(key(tr, curve))):
        a, b = (key(tr, curve) == lv).to_numpy(float), (key(te, curve) == lv).to_numpy(float)
        add(a, b, 0.0)
        add(a * np.log(tr.pick), b * np.log(te.pick), 0.0)
    for lv in sorted(set(key(tr, slope))) if feats else []:
        a, b = (key(tr, slope) == lv).to_numpy(), (key(te, slope) == lv).to_numpy()
        for f in feats:
            x = tr.loc[a, f]
            med = x.median()
            sd = x.fillna(med).std() or 1.0
            add(np.where(a, (tr[f].fillna(med) - med) / sd, 0.0), np.where(b, (te[f].fillna(med) - med) / sd, 0.0), 1.0)
        add(np.where(a, tr.no_line, 0), np.where(b, te.no_line, 0), 1.0)
        if "forty" in feats:
            add(np.where(a, tr.forty.isna(), 0), np.where(b, te.forty.isna(), 0), 1.0)
    return np.column_stack(A), np.column_stack(B), np.array(pen)


def ridge(tr, te, model, alpha) -> np.ndarray:
    A, B, pen = design(tr, te, model)
    return B @ np.linalg.solve(A.T @ A + np.diag(alpha * pen + 1e-8), A.T @ np.sqrt(tr.y3.clip(lower=0)))


def pick_alpha(tr, model) -> float:
    """Leave one training class out. Never sees a test class."""
    if not MODELS[model][1]:
        return 0.0
    err = {a: 0.0 for a in ALPHAS}
    for c in sorted(set(tr.season)):
        a_, b_ = tr[tr.season != c], tr[tr.season == c]
        for a in ALPHAS:
            err[a] += float(((ridge(a_, b_, model, a) - np.sqrt(b_.y3.clip(lower=0))) ** 2).sum())
    return min(err, key=err.get)


def spear(a, b) -> float:
    return float(pd.Series(np.asarray(a)).rank().corr(pd.Series(np.asarray(b)).rank()))


def class_table(h: pd.DataFrame, m: str) -> pd.DataFrame:
    """Per test class: rank correlation, mean squared error, and the three-year points of the model's top three."""
    return pd.DataFrame({c: {"rho": spear(g[m], g.y3), "mse": float(((g[m] - np.sqrt(g.y3.clip(lower=0))) ** 2).mean()),
                             "top3": float(g.nlargest(3, m).y3.mean()), "rho_ppg": spear(g[m], g.best_ppg), "n": len(g)}
                         for c, g in h.groupby("season")}).T


def compare(h, new, old, seed=7, n=4000) -> dict:
    a, b = class_table(h, new), class_table(h, old)
    d = (a.rho - b.rho).to_numpy()
    draw = d[np.random.default_rng(seed).integers(0, len(d), (n, len(d)))].mean(1)
    r = {"rho_new": a.rho.mean(), "rho_old": b.rho.mean(), "gain": d.mean(), "lo90": np.quantile(draw, .05),
         "hi90": np.quantile(draw, .95), "p_gain": (draw > 0).mean(), "won": int((d > 0).sum()), "classes": len(d),
         "late_gain": d[a.index >= 2018].mean(), "mse_new": np.average(a.mse, weights=a.n),
         "mse_old": np.average(b.mse, weights=b.n), "top3_new": a.top3.mean(), "top3_old": b.top3.mean(),
         "ppg_gain": (a.rho_ppg - b.rho_ppg).mean()}
    r = {k: v if isinstance(v, int) else round(float(v), 4) for k, v in r.items()}
    r["rules"] = {"gain_90": r["p_gain"] >= .90, "mse": r["mse_new"] <= r["mse_old"], "late": r["late_gain"] >= 0,
                  "top3": r["top3_new"] >= .97 * r["top3_old"]}
    r["pass"] = all(r["rules"].values())
    return r


def score() -> None:
    d = pd.read_csv(INPUTS)
    d = d[d.season <= LAST_MATURE]
    rows, alphas = [], {}
    for c in TEST:
        tr, te = d[d.season <= c - WINDOW], d[d.season == c].copy()
        assert tr.season.max() + WINDOW - 1 < c and tr.y3.notna().all() and te.y3.notna().all()
        for m in MODELS:
            alphas[f"{c}:{m}"] = a = pick_alpha(tr, m)
            te[m] = ridge(tr, te, m, a)
        # College line without the pick: what a production ranking says alone. Reported, never gated.
        te["C0"] = ridge(tr.assign(pick=1.0), te.assign(pick=1.0), "M2", 30.0)
        rows.append(te)
    h = pd.concat(rows)
    h[["season", "pick", "name", "pos", "role", "y3", "best_ppg", *MODELS, "C0"]].round(5).to_csv(HELDOUT, index=False, lineterminator="\n")
    h = pd.read_csv(HELDOUT)   # every number below recomputes from the committed rows
    sha = lambda f: hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    res = {"model": "yuh-idp-prospect-rank-v1", "run": dt.date.today().isoformat(), "inputs_sha256": sha(INPUTS),
           "heldout_sha256": sha(HELDOUT), "code_sha256": sha(pathlib.Path(__file__)), "alphas": alphas, "positions": {}}
    for p in POS:
        g = h[h.pos == p]
        cur, steps = "M0", []
        for m in LADDER:
            steps.append({"candidate": m, "against": cur, **compare(g, m, cur)})
            if steps[-1]["pass"]:
                cur = m
        roles = {}
        for r in ROLES[p]:
            x = g[g.role == r]
            x = x[x.groupby("season").pick.transform("size") >= 4]
            roles[r] = {"n": len(x), "classes": x.season.nunique(), **{m: round(class_table(x, m).rho.mean(), 4) for m in MODELS}}
        res["positions"][p] = {"n": len(g), "serve": cur, "steps": steps, "vs_pick": {m: compare(g, m, "M0") for m in LADDER},
                               "rho": {m: round(class_table(g, m).rho.mean(), 4) for m in [*MODELS, "C0"]}, "roles": roles}
    h["served"] = [getattr(r, res["positions"][r.pos]["serve"]) for r in h.itertuples()]
    h["raw"] = -h.pick
    res["all_idp_rho"] = {m: round(float(np.mean([spear(g[m], g.y3) for _, g in h.groupby("season")])), 4) for m in ("raw", "M0", "served")}
    RESULT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    for p, r in res["positions"].items():
        print(f"\n{p} n={r['n']} serve={r['serve']} rho={r['rho']}\n  roles={r['roles']}")
        for m, v in r["vs_pick"].items():
            print(f"  {m} vs pick: {v}")
        for v in r["steps"]:
            print(f"  ladder {v['candidate']} vs {v['against']}: p={v['p_gain']} {v['rules']} pass={v['pass']}")
    print("\nall IDP together", res["all_idp_rho"])


# ---------------------------------------------------------------- self-check

def self_check() -> None:
    one = pd.DataFrame([{"def_tackles_solo": 3, "def_tackles_with_assist": 1, "def_tackle_assists": 2, "def_sacks": 1,
                         "def_sack_yards": 7, "def_tackles_for_loss": 1, "def_qb_hits": 1, "def_interceptions": 1,
                         "def_interception_yards": 20, "def_pass_defended": 1}])
    assert abs(yuh_points(one, yuh_scoring())[0] - (4 + 1 + 3 + .7 + 1 + 1 + 5 + 2 + 3)) < 1e-9
    assert role_of("DL", "DL", None, None, None, 310, 0, 0) == "IDL" and role_of("DB", "DB", "FS", "CB", "CB", 200, 0, 0) == "S"
    assert role_of("LB", "LB", None, "LB", "LB", 246, 180, 33) == "RUSH" and role_of("LB", "LB", "ILB", "LB", "LB", 242, 516, 2.5) == "OFF"
    rng = np.random.default_rng(1)
    n = 1600
    d = pd.DataFrame({"season": rng.integers(2008, 2024, n), "pick": rng.integers(1, 250, n), "pos": rng.choice(POS, n), "no_line": 0})
    d["role"] = [ROLES[p][k] for p, k in zip(d.pos, rng.integers(0, 2, n))]
    for f in PROD + BODY:
        d[f] = rng.normal(size=n)
    d["y3"] = (14 - 2 * np.log(d.pick) + 1.5 * d.tkl_best + rng.normal(size=n)).clip(lower=0) ** 2
    tr, te = d[d.season <= 2015], d[d.season == 2018].copy()
    for m in MODELS:
        te[m] = ridge(tr, te, m, pick_alpha(tr, m))
    assert all(spear(g.M0, -g.pick) > .999 for _, g in te.groupby("pos")), "M0 is pick order inside a position"
    assert spear(te.M2, te.y3) > spear(te.M1, te.y3) + .05, "a planted college signal is found"
    t2 = te.copy()
    t2.loc[t2.index[0], PROD] = 99.0
    assert np.allclose(ridge(tr, te, "M3", 30.0)[1:], ridge(tr, t2, "M3", 30.0)[1:]), "no test row moves another"
    print("self-check ok")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    {"inputs": write_inputs, "score": score, "self-check": self_check}[sys.argv[1]]()
