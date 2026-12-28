"""RD1: projected rookie draft order by format, and the slot history behind it. Spec: ledger-rd.md.
Reads nflverse parquet from N_DATA, saved MFL JSON from N_MFL and a saved KTC player pool from N_KTC; never fetches.
Writes RD1.json, RD1-rows.csv and site/data/rookie-slots.js; --check scores without writing."""
import os
import sys

import numpy as np
import pandas as pd

from n_common import DATA, EXP, ROOT, bpm, json, pathlib, pe, seasons, sha

POS, FMT = ("QB", "RB", "WR", "TE"), {"1qb": "one", "sf": "sf"}
KTC_CLASSES, TOP, HIT_LAST = (2023, 2024, 2025, 2026), 24, 2022


def js(name):
    t = (ROOT / "site" / "data" / name).read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(t, t.index("{", t.index("=")))[0]


def draftees():
    d = pd.read_parquet(DATA / "draft_picks.parquet")
    d = d[(d.season >= 2014) & d.position.isin(POS)].sort_values(["season", "pick"]).reset_index(drop=True)
    t = pd.DataFrame({"sid": d.index, "gsis_id": d.gsis_id.fillna("none"), "name": d.pfr_player_name, "pos": d.position,
                      "draft_year": d.season.astype(int), "pick": d.pick.astype(int)})
    out = bpm.attach_outcomes(t, seasons())
    assert (out.sid == np.arange(len(out))).all()
    return out[["name", "pos", "draft_year", "pick", "gsis_id", "hit"]]


def june(t):
    """First KTC reading from June 1 to July 1 of the draft year, per format."""
    h = js("ktc-history.js")
    by = {(bpm.name_key(p["name"]), p["pos"]): p for p in h["players"].values()}
    for f, k in FMT.items():
        col = []
        for r in t.itertuples():
            p, v = by.get((bpm.name_key(r.name), r.pos)), np.nan
            if r.draft_year in KTC_CLASSES and p and k in p:
                lo, hi = f"{r.draft_year % 100}0601", f"{r.draft_year % 100}0701"
                v = next((x for g, x in zip(h["grids"][p[k][0]], p[k][1]) if lo <= g <= hi and x > 0), np.nan)
            col.append(v)
        t[f] = col
    return t


def design(d):
    return np.column_stack([(d.pos == p).astype(float) for p in POS] + [(d.pos == p) * np.log(d.pick) for p in POS])


def fit(d, f):
    """Position intercepts and slopes; class effects sum to zero, so the intercepts sit at the average class."""
    d = d[d[f].notna()]
    c = pd.get_dummies(d.draft_year).to_numpy(float)
    c = c[:, 1:] - c[:, :1]
    return np.linalg.lstsq(np.hstack([design(d), c]), np.log(d[f].to_numpy(float)), rcond=None)[0][:8]


def slots(v, pick):
    """1-based slot by descending value, ties to the earlier pick."""
    o = np.lexsort((np.asarray(pick), -np.asarray(v, float)))
    s = np.empty(len(o), int)
    s[o] = np.arange(1, len(o) + 1)
    return s


def slot_score(t):
    """The page's draft-slot score (pmScore in app.js, slot reference) at each player's real pick."""
    p, ref = js("prospect-cut-model.js")["p"], {}

    def ch(pos, pk):
        c = p[f"{pos}{bpm.TARGET[pos][0]}"]
        return c[min(int(pk), len(c)) - 1]
    for r in js("prospect-model.js")["nfl"].values():
        if r.get("pk"):
            ref.setdefault(r["p"], []).append(ch(r["p"], r["pk"]))
    ref = {k: np.sort(v) for k, v in ref.items()}
    return np.array([int(100 * np.searchsorted(ref[a], ch(a, b)) / len(ref[a]) + 0.5) for a, b in zip(t.pos, t.pick)])


def err(proj, act):
    return float(np.abs(proj - act)[act <= TOP].mean())


def mfl(t):
    f = pathlib.Path(os.environ["N_MFL"])
    e = pd.read_parquet(DATA / "players.parquet", columns=["gsis_id", "espn_id"]).dropna()
    espn = dict(zip(e.espn_id.astype(str).str.replace(r"\.0$", "", regex=True), e.gsis_id))
    out = pd.Series(np.nan, t.index)
    for y in range(2020, 2027):
        a = json.loads((f / f"adpJUNE_{y}.json").read_text("utf-8"))["adp"]["player"]
        a, k = {p["id"]: float(p["averagePick"]) for p in a}, {}
        for p in json.loads((f / f"players_{y}.json").read_text("utf-8"))["players"]["player"]:
            if p["id"] in a and p.get("draft_year") == str(y) and p["position"] in POS:
                last, first = p["name"].split(", ", 1)
                for key in {espn.get(p.get("espn_id")), (bpm.name_key(f"{first} {last}"), p["position"])} - {None}:
                    k[key] = a[p["id"]]
        for r in t[t.draft_year == y].itertuples():
            out[r.Index] = k.get(r.gsis_id, k.get((bpm.name_key(r.name), r.pos), np.nan))
    return out


assert list(slots([3, 9, 9], [1, 5, 2])) == [3, 2, 1]
T = june(draftees())
T["score"], T["adp"] = slot_score(T), mfl(T)
res = {"id": "RD1", "coverage": {y: {"drafted": int((T.draft_year == y).sum()),
                                     **{f: int(T[T.draft_year == y][f].notna().sum()) for f in FMT}} for y in KTC_CLASSES},
       "loco": {}, "mfl": {}, "slots": {}, "real_order_shift": {}, "tep": {}}

# Gate: leave one class out against the real June order.
for f in FMT:
    k, rows = T[T[f].notna()], {}
    for y in KTC_CLASSES:
        b, c = fit(k[k.draft_year != y], f), k[k.draft_year == y]
        act, proj = slots(c[f], c.pick), slots(design(c) @ b, c.pick)
        T.loc[c.index, f"loco_{f}"], T.loc[c.index, f"act_{f}"] = proj, act
        rows[y] = {"n": len(c), "RD1": err(proj, act), "B0": err(slots(-c.pick, c.pick), act),
                   "B1": err(slots(c.score, c.pick), act)}
    mean = {m: float(np.mean([r[m] for r in rows.values()])) for m in ("RD1", "B0", "B1")}
    wins = sum(r["RD1"] < r["B0"] for r in rows.values())
    res["loco"][f] = {"by_class": rows, "mean": mean, "classes_beating_B0": wins,
                      "pass": mean["RD1"] < mean["B0"] and mean["RD1"] < mean["B1"] and wins >= 3}
res["pass"] = all(r["pass"] for r in res["loco"].values())
B = {f: fit(T, f) for f in FMT}

# KTC's current half-point TE premium: log(premium value / value) as a line in log value.
pool = json.loads(pathlib.Path(os.environ["N_KTC"]).read_text("utf-8"))
for f, k in (("1qb", "oneQBValues"), ("sf", "superflexValues")):
    v, w = np.array([(p[k]["value"], p[k]["tep"]["value"]) for p in pool
                     if p["position"] == "TE" and 500 < p[k]["value"] < 9000], float).T
    s, a = np.polyfit(np.log(v), np.log(w / v), 1)
    res["tep"][f] = {"a": float(a), "b": float(s), "n": len(v), "max_abs_miss": float(np.abs(np.log(w / v) - a - s * np.log(v)).max())}


def value(d, f):
    base = f.replace("_tep", "")
    lv = design(d) @ B[base]
    q = res["tep"][base]
    return np.exp(lv + (d.pos == "TE") * f.endswith("_tep") * (q["a"] + q["b"] * lv))


for y in range(2020, 2027):
    c = T[(T.draft_year == y) & T.adp.notna()]
    act, one, sf = slots(-c.adp, c.pick), slots(value(c, "1qb"), c.pick), slots(value(c, "sf"), c.pick)
    res["mfl"][y] = {"n": len(c), "RD1": err(slots(-(one + sf), c.pick), act), "RD1_1qb": err(one, act), "RD1_sf": err(sf, act),
                     "B0": err(slots(-c.pick, c.pick), act), "B1": err(slots(c.score, c.pick), act), "class_in_fit": y in KTC_CLASSES}

for f in ("1qb", "sf", "1qb_tep", "sf_tep"):
    T[f"slot_{f}"] = 0
    for _, g in T.groupby("draft_year"):
        T.loc[g.index, f"slot_{f}"] = slots(value(g, f) if res["pass"] else -g.pick, g.pick)
    tab = []
    for s in range(1, 49):
        a, h = T[T[f"slot_{f}"] == s], T[T[f"slot_{f}"].between(s - 1, s + 1) & (T.draft_year <= HIT_LAST)]
        assert h.hit.notna().all() and a.draft_year.is_unique
        tab.append([round(float(a.score.mean()), 1), len(a), int(h.hit.sum()), len(h)])
    res["slots"][f] = tab

for f in FMT:   # the same averages with the real June order in the four classes that have one
    alt = T[f"slot_{f}"].where(~T.draft_year.isin(KTC_CLASSES), T[f"act_{f}"])
    d = np.array([T[alt == s].score.mean() - res["slots"][f][s - 1][0] for s in range(1, 25)])
    res["real_order_shift"][f] = {"mean": float(d.mean()), "max_abs": float(np.abs(d).max())}
res["coef"] = {f: dict(zip([f"a_{p}" for p in POS] + [f"b_{p}" for p in POS], map(float, b))) for f, b in B.items()}
res["git_head"] = pe.git_head()
res["sources_sha256"] = {n: sha(ROOT / "site" / "data" / n, text=True) for n in ("ktc-history.js", "prospect-cut-model.js", "prospect-model.js")}

res["sources_sha256"].update({p.name: sha(p) for p in [DATA / "draft_picks.parquet", DATA / "players.parquet", pathlib.Path(os.environ["N_KTC"]),
                                                       *sorted(pathlib.Path(os.environ["N_MFL"]).glob("*_202[0-6].json"))]})

for k in ("coverage", "loco", "mfl"):
    print(k, *(f"{a}: {b}" for a, b in res[k].items()), sep="\n  ")
print("pass", res["pass"], "\nshift", res["real_order_shift"], "\ntep", res["tep"], "\ncoef", res["coef"])
for f, tab in res["slots"].items():
    print(f, *(f"{s // 12 + 1}.{s % 12 + 1:02d}:{r[0]:.0f},{r[2]}/{r[3]}" for s, r in enumerate(tab[:36])))
if "--check" not in sys.argv:
    (EXP / "RD1.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    T.drop(columns="gsis_id").to_csv(EXP / "RD1-rows.csv", index=False)
    body = {"id": "rd1-rookie-order", "order": "market" if res["pass"] else "pick",
            "coef": {f: {k: round(v, 8) for k, v in c.items()} for f, c in res["coef"].items()},
            "tep": {f: {k: round(c[k], 8) for k in "ab"} for f, c in res["tep"].items()},
            "fit_classes": [2023, 2026], "score_classes": [2014, 2026], "hit_classes": [2014, HIT_LAST],
            "fields": ["mean draft-slot score", "classes", "hits in this slot and its neighbours", "players in those slots"],
            "slots": res["slots"]}
    (ROOT / "site" / "data" / "rookie-slots.js").write_text(
        "// Frozen by notes/prospect-research/experiments/rd1_rookie_order.py (ledger-rd.md). Do not edit.\n"
        f"window.ROOKIE_SLOTS={json.dumps(body, separators=(',', ':'))};\n", encoding="utf-8")
