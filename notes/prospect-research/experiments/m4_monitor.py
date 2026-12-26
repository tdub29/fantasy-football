"""Monitor for the served prospect chances (registry m4-prospect-score).

Reads the frozen chances and drafted cards plus outcomes from the prospect DB. For each position
it reports calibration of the displayed chances and these separate draft-slot diagnostics:
  inputs       served picks (drafted classes after the fit) against the fit-era picks in the same file:
               n, quartiles, round-1 share, and picks outside the table (above 262)
  calibration  per newly closed class (drafted after the fit, outcome window now closed): n, hits, mean
               forecast, observed rate; pooled: calibration slope of logit(forecast) and the 95% interval
               of the summed forecast
  m7_vs_k0     on the players served an M7 chance, per position and pooled: log loss of the frozen K0 table
               at his pick minus log loss of his M7 chance, per player (positive = M7 better). Report only:
               it never changes the kill rule, the exit code or a served number
Kill rule (model card, charter rule 5): on the pooled newly closed classes of a position, with at least
10 hits, observed hits outside the 95% interval of the summed forecast, or a calibration slope whose
95% class-bootstrap interval lies entirely outside 0.75-1.25, flags that position for ops to review.
Only Trevor withholds a score.
A point slope outside the band alone does not: at n=30 it trips on about half of calibrated classes.
Exit 1 when a served position trips it, or 2 when a mature displayed player cannot be scored.

    python notes/prospect-research/experiments/m4_monitor.py            # report as JSON
    python notes/prospect-research/experiments/m4_monitor.py --self-check
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[3]
# Two tests share the false-kill budget, so each runs at 95%: a calibrated position trips about 10%
# of the time in all (self-check: at most 10% on simulated calibrated classes).
SLOPE, MIN_HITS, Z95, BOOT = (0.75, 1.25), 10, 1.96, 400


def load_js(path: pathlib.Path) -> dict:
    s = path.read_text(encoding="utf-8")
    s = s[s.index("=", s.index("window.")) + 1:].strip()
    return json.loads(s.rstrip(";"))


def chance(table, pk):
    x = min(max(float(pk), 1.0), len(table)) - 1
    i = int(x)
    return table[i] + (x - i) * (table[i + 1] - table[i]) if i + 1 < len(table) else table[i]


def slope(y, p):
    """Unpenalized logistic recalibration slope of logit(p) (Newton, intercept free). None when the
    fit is undefined: a singular information matrix (one outcome, or every forecast the same) or no
    convergence (separation)."""
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    X = np.column_stack([np.ones(len(p)), np.log(p / (1 - p))])
    w = np.array([0.0, 1.0])
    for _ in range(100):
        with np.errstate(over="ignore"):
            q = 1 / (1 + np.exp(-X @ w))
        try:
            dx = np.linalg.solve((X * (q * (1 - q))[:, None]).T @ X, X.T @ (q - y))
        except np.linalg.LinAlgError:
            return None
        w -= dx
        if not np.isfinite(w).all():
            return None
        if np.abs(dx).max() < 1e-10:
            return float(w[1])
    return None


def slope_interval(y, p, g, n=BOOT, seed=7):
    """Resample whole draft classes. With fewer than three, report only the point slope."""
    units = np.unique(g)
    if len(units) < 3:
        return None
    idx = [np.flatnonzero(g == u) for u in units]
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        k = np.concatenate([idx[j] for j in rng.integers(0, len(idx), len(idx))])
        v = slope(y[k], p[k])
        if v is not None:
            vals.append(v)
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))] if len(vals) >= n // 2 else None


def check(y, p, g=None):
    """Kill when, with at least MIN_HITS hits, observed hits fall outside the 95% interval of the summed
    forecast, or the slope's 95% class-bootstrap interval lies entirely outside the SLOPE band."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    g = np.zeros(len(y), int) if g is None else np.asarray(g)
    exp, sd = float(p.sum()), float(np.sqrt((p * (1 - p)).sum()))
    out = {"n": int(len(y)), "hits": int(y.sum()), "forecast_hits": round(exp, 2),
           "interval_95": [round(exp - Z95 * sd, 2), round(exp + Z95 * sd, 2)]}
    trip = not (exp - Z95 * sd <= y.sum() <= exp + Z95 * sd)
    if y.sum() >= MIN_HITS and y.sum() < len(y):
        sl, ci = slope(y, p), slope_interval(y, p, g)
        out["slope"] = None if sl is None else round(sl, 3)
        out["slope_95"] = None if ci is None else [round(v, 3) for v in ci]
        trip |= ci is not None and (ci[1] < SLOPE[0] or ci[0] > SLOPE[1])
    out["kill"] = bool(trip and y.sum() >= MIN_HITS)
    return out


def paired(y, k0, m7, g):
    """Gain in log loss per player (K0 minus M7) on the same rows, with the builder's 90% bootstrap over
    players and over whole draft classes (needs three)."""
    sys.path.insert(0, str(ROOT / "projections"))
    from build_prospect_model import class_bootstrap, ll
    y, k0, m7, g = (np.asarray(v, float) for v in (y, k0, m7, g))
    a, b = ll(y, k0), ll(y, m7)
    boot = lambda units: {k: round(v, 5) for k, v in class_bootstrap(y, k0, m7, units).items()}   # noqa: E731
    return {"n": len(y), "hits": int(y.sum()), "logloss_k0": round(a, 5), "logloss_m7": round(b, 5),
            "gain": round(a - b, 5), "by_player": boot(np.arange(len(y))),
            "by_class": boot(g) if len(np.unique(g)) >= 3 else None}


def population():
    """Get eligible draft picks and resolved labels, including picks without college data."""
    import warnings
    warnings.filterwarnings("ignore")
    sys.path.insert(0, str(ROOT / "projections"))
    import build_prospect_model as bpm
    bpm.SOURCE = "db"
    _, _, _, t, _ = bpm.prepare(say=lambda *a: None, include_unlinked=True)
    return t


def served_report(cm, cards, t, gsis_map, espn_map, last_class):
    """Join displayed cards to independent labels. Use the same odds as pmChance on main. Returns the
    per-position report and the M7 against K0 comparison pooled over positions."""
    outcomes = defaultdict(list)
    fields = ["gsis_id", "espn_id", "pos", "draft_year", "pick", "hit", "best_rank"]
    for row in t[fields].itertuples(index=False):
        sid = gsis_map.get(str(row.gsis_id)) or espn_map.get(str(row.espn_id))
        if sid is not None:
            outcomes[sid, row.pos, row.draft_year, row.pick].append((row.hit, row.best_rank))

    m6 = {**(cm.get("m6") or {}).get("players", {}), **(cm.get("m7") or {}).get("players", {})}   # M7 wins, as pmM6
    m7 = (cm.get("m7") or {}).get("players", {})
    result, pairs = {}, {}
    for pos, cut in cm["cuts"].items():
        key = f"{pos}{cut}"
        hi = cm["fit"][key]["classes"][1]
        y, p, classes, missing = [], [], [], []
        pairs[pos] = []   # (hit, K0 at his pick, his M7 chance, class), M7-served rows only
        counts = {"model": 0, "k0": 0}   # model = his frozen M7 (else M6) row
        for sid, card in cards.items():
            if card["p"] != pos or not card.get("pk") or not hi < card["y"] <= last_class[pos]:
                continue
            matches = outcomes.get((sid, pos, card["y"], card["pk"]), [])
            if len(matches) != 1 or np.isnan(matches[0][0]):
                missing.append(sid)
                continue
            m = m6.get(sid)
            score = m[1] if m is not None else chance(cm["p"][key], card["pk"])
            if not np.isfinite(score) or not 0 <= score <= 1:
                missing.append(sid)
                continue
            counts["model" if m is not None else "k0"] += 1
            y.append(bool(matches[0][1] <= cut))
            p.append(score)
            classes.append(card["y"])
            if sid in m7:
                pairs[pos].append((y[-1], chance(cm["p"][key], card["pk"]), score, card["y"]))
        result[pos] = {
            "status": "incomplete" if missing else "scored" if y else "no_closed_class",
            "due": len(y) + len(missing),
            "counts": counts,
            "unscored_ids": sorted(missing),
            "pooled": check(y, p, classes) if y and not missing else None,
            "m7_vs_k0": paired(*zip(*pairs[pos])) if pairs[pos] and not missing else None,
        }
    rows = [r for v in pairs.values() for r in v]
    whole = rows and not any(r["unscored_ids"] for r in result.values())   # no pooled gain on partial labels
    return result, paired(*zip(*rows)) if whole else None


def exit_status(report):
    served = [position["served"] for position in report["positions"].values()]
    if any(row["status"] == "incomplete" for row in served):
        return 2
    return int(any(row["pooled"] is not None and row["pooled"]["kill"] for row in served))


def run(t=None):
    if str(ROOT / "projections") not in sys.path:
        sys.path.insert(0, str(ROOT / "projections"))
    import build_prospect_model as bpm

    cm = load_js(ROOT / "site" / "data" / "prospect-cut-model.js")
    cards = load_js(ROOT / "site" / "data" / "prospect-model.js")["nfl"]
    t = population() if t is None else t
    served_checks, m7_vs_k0 = served_report(cm, cards, t, *bpm.sleeper_maps(), bpm.LAST_CLASS)
    t = t[t.player_id.notna() & t.gsis_id.notna()]
    report = {"frozen_at_utc": cm["frozen_at_utc"], "frozen_sha256": cm["sha256"],
              "m6_frozen_at_utc": (cm.get("m6") or {}).get("frozen_at_utc"),
              "m7_frozen_at_utc": (cm.get("m7") or {}).get("frozen_at_utc"),
              "population": "served cards; separate K0 diagnostics for the linked research cohort",
              "m7_vs_k0": m7_vs_k0, "positions": {}}
    q = lambda a: [float(v) for v in np.percentile(a, [25, 50, 75])] if len(a) else None   # noqa: E731
    r1 = lambda a: round(float(np.mean(np.asarray(a) <= 32)), 3) if len(a) else None   # noqa: E731
    for pos, cut in cm["cuts"].items():
        table = cm["p"][f"{pos}{cut}"]
        lo, hi = cm["fit"][f"{pos}{cut}"]["classes"]
        tp = t[t.pos == pos]
        fit_pk = tp.pick[tp.draft_year.between(lo, hi)].to_numpy(float)
        new = tp[tp.draft_year > hi]
        served = new.pick.to_numpy(float)
        closed = new[new.hit.notna()]
        y = (np.nan_to_num(closed.best_rank.to_numpy(float), nan=999) <= cut).astype(float)
        pr = np.array([chance(table, pk) for pk in closed.pick], float)
        g = closed.draft_year.to_numpy(int)
        report["positions"][pos] = {
            "cut": cut, "fit_classes": [lo, hi], "served": served_checks[pos],
            "inputs": {"fit_era": {"n": len(fit_pk), "pick_q25_q50_q75": q(fit_pk), "r1_share": r1(fit_pk)},
                       "served": {"n": len(served), "pick_q25_q50_q75": q(served), "r1_share": r1(served),
                                  "outside_table": int((served > len(table)).sum())}},
            "per_class": {str(c): {"n": int((g == c).sum()), "hits": int(y[g == c].sum()),
                                   "mean_forecast": round(float(pr[g == c].mean()), 3),
                                   "observed": round(float(y[g == c].mean()), 3)} for c in sorted(set(g.tolist()))},
            "pooled": check(y, pr, g) if len(closed) else "no newly closed class yet"}
    return report


def population_check():
    """The monitor's population holds the scored one: per position, every hit-line row in M4-oof.csv is a
    closed fit-era row here, and every frozen chance reproduces from the table at the same picks."""
    import pandas as pd
    cm = load_js(ROOT / "site" / "data" / "prospect-cut-model.js")
    oof = pd.read_csv(pathlib.Path(__file__).with_name("M4-oof.csv"))
    t = population()
    linked = t[t.player_id.notna() & t.gsis_id.notna()]
    for pos, cut in cm["cuts"].items():
        lo, hi = cm["fit"][f"{pos}{cut}"]["classes"]
        mine = linked[(linked.pos == pos) & linked.draft_year.between(lo, hi) & linked.hit.notna()]
        ref = oof[(oof.pos == pos) & (oof.cut == cut)]
        assert ref.gsis_id.nunique() == len(ref) == cm["fit"][f"{pos}{cut}"]["n"] and mine.gsis_id.is_unique, (pos, len(ref))
        lost = ref[~ref.gsis_id.isin(mine.gsis_id)]
        assert lost.empty, f"{pos}: scored players missing here: {sorted(lost.name)}"
        # A college link found after the freeze adds a player the frozen fit never saw: reported, not a failure.
        added = sorted(mine.gsis_id[~mine.gsis_id.isin(ref.gsis_id)])
        print(f"{pos}{cut}: all {len(ref)} M4-oof.csv rows present" + (f"; linked since the freeze: {added}" if added else ""))
    return t


def paired_check():
    """A calibrated M7 that forecasts worse than K0 passes the kill rule, so the paired block must show it."""
    import pandas as pd
    rng = np.random.default_rng(5)
    table = np.linspace(0.9, 0.02, 262)
    n, pk = 1500, rng.integers(1, 263, 1500)
    p = table[pk - 1]
    hit = rng.random(n) < p
    late = p < np.median(p)
    blunt = np.where(late, p[late].mean(), p[~late].mean())   # right on average, blind within each half
    ids, year = [str(i) for i in range(n)], 2024 + np.arange(n) % 5
    cards = {i: {"p": "RB", "pk": int(k), "y": int(c)} for i, k, c in zip(ids, pk, year)}
    t = pd.DataFrame({"gsis_id": ids, "espn_id": ids, "pos": "RB", "draft_year": year, "pick": pk,
                      "hit": hit.astype(float), "best_rank": np.where(hit, 1, 99)})
    cm = {"cuts": {"RB": 24}, "fit": {"RB24": {"classes": [2008, 2023]}}, "p": {"RB24": table.tolist()}}
    own = {i: i for i in ids}

    def go(m7, labels=t):   # the last 100 players have no M7 row and must stay out of the comparison
        rows = {i: ["RB", float(v)] for i, v in list(zip(ids, m7))[:-100]}
        return served_report({**cm, "m7": {"players": rows}}, cards, labels, own, {}, {"RB": 2028})
    res, pooled = go(blunt)
    r = res["RB"]
    assert not r["pooled"]["kill"] and exit_status({"positions": {"RB": {"served": r}}}) == 0, r
    assert r["counts"] == {"model": 1400, "k0": 100} and pooled["n"] == 1400 and pooled == r["m7_vs_k0"], r
    assert pooled["gain"] < 0 and pooled["by_class"]["hi"] < 0 and pooled["by_player"]["hi"] < 0, pooled
    assert go(p)[1]["gain"] == 0, "K0 against itself must show no gain"
    assert go(np.where(hit, (p + 1) / 2, p / 2))[1]["gain"] > 0, "a better M7 must show a positive gain"
    assert paired(hit[:9], p[:9], blunt[:9], np.repeat([2024, 2025, 2025], 3))["by_class"] is None
    part, none = go(blunt, t.iloc[1:])
    assert none is None and part["RB"]["m7_vs_k0"] is None and part["RB"]["unscored_ids"] == ["0"]
    print(f"calibrated but worse M7: no kill, gain {pooled['gain']:+.4f} {pooled['by_class']}")


def self_check():
    rng = np.random.default_rng(3)
    p = rng.uniform(0.02, 0.9, 4000)
    y = (rng.random(4000) < p).astype(float)
    g = np.repeat(np.arange(10), 400)
    ok = check(y, p, g)
    assert not ok["kill"] and 0.9 < ok["slope"] < 1.1, ok
    sharp = 1 / (1 + np.exp(-2 * np.log(p / (1 - p))))   # overconfident forecast
    assert check(y, sharp, g)["kill"], "overconfident forecast did not trip the kill rule"
    assert slope(np.zeros(5), np.full(5, 0.3)) is None and slope(np.array([0, 1, 0, 1.]), np.full(4, 0.4)) is None
    # False kills on calibrated nulls shaped like one or two newly closed classes: must stay <= 10%.
    for n_cls, size in ((1, 30), (2, 40), (5, 60)):
        kills = 0
        for t in range(200):
            q = rng.uniform(0.03, 0.8, n_cls * size)
            kills += check((rng.random(len(q)) < q).astype(float), q, np.repeat(np.arange(n_cls), size))["kill"]
        assert kills / 200 <= 0.10, f"false-kill rate {kills / 200:.0%} at {n_cls} x {size}"
        print(f"null {n_cls} class(es) x {size}: false-kill rate {kills / 200:.1%}")
    assert chance([0.5, 0.3, 0.1], 1.5) == 0.4 and chance([0.5, 0.3], 300) == 0.3
    paired_check()
    print("self-check ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-check", action="store_true")
    if ap.parse_args().self_check:
        self_check()
        run(population_check())
        print("population check ok")
        sys.exit(0)
    rep = run()
    print(json.dumps(rep, indent=1))
    sys.exit(exit_status(rep))
