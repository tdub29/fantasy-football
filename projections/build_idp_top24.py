"""Chance a drafted defender posts a top-24 yuH season in NFL years 1 to 3, from draft pick and role.

  python projections/build_idp_top24.py --check     coverage and self-check; reads no 1999-2007 outcome
  python projections/build_idp_top24.py --confirm   the one scored run on the 1999-2007 classes
Charter: notes/prospect-research/idp-top24-charter.md
"""
import json
import sys

import numpy as np
import pandas as pd

import build_idp_prospects as b

OUT = b.ROOT / "notes" / "prospect-research" / "experiments" / "IDP2.json"
TOP, OLD, SAFETY, LB_RUSH_LB = 24, range(1999, 2008), {"S", "FS", "SS", "SAF"}, 245
NOT_RECORDED = ["def_tackles_for_loss", "def_qb_hits"]   # zero in nflverse for parts of 2003-2007


def role24(pos, draft_pos, comb, weight) -> str:
    """Role from the draft listing, combine listing and weight only, so old and new classes get one rule."""
    if pos == "DL":
        for p in (comb, draft_pos):
            if p in ("DT", "NT"):
                return "IDL"
            if p in ("DE", "EDGE", "OLB"):
                return "EDGE"
        return "IDL" if weight >= 280 else "EDGE"
    if pos == "LB":
        return "RUSH" if comb in ("DE", "EDGE", "DL") or draft_pos == "EDGE" or weight >= LB_RUSH_LB else "OFF"
    for p in (comb, draft_pos):
        if p == "CB":
            return "CB"
        if p in SAFETY:
            return "S"
    return "DB"


def add_role(d: pd.DataFrame) -> pd.DataFrame:
    return d.assign(role=[role24(r.pos, r.draft_pos, r.comb_pos, r.weight) for r in d.itertuples()])


def season_points(first, last, drop=()) -> pd.DataFrame:
    """Season yuH points. A stat nflverse did not record that year (league total under 100, or named in drop) is
    estimated from the player's sacks, tackles and passes defended, with 2008-2024 least-squares weights."""
    o = pd.read_csv(b.ROOT / "historical" / "idp_stats" / "_all_season.csv", low_memory=False)
    o = o[o.season_type == "REG"].reset_index(drop=True)
    num = lambda c: pd.to_numeric(o[c], errors="coerce").fillna(0.0)
    X = np.column_stack([num(c) for c in ("def_sacks", "def_tackles_solo", "def_tackle_assists", "def_pass_defended")])
    era = o.season.between(2008, 2024).to_numpy()
    for c in NOT_RECORDED:
        y = num(c)
        gone = (y.groupby(o.season).transform("sum") < 100) | (c in drop)   # 2006 tackles for loss total 1
        w = np.linalg.lstsq(X[era], y[era], rcond=None)[0]
        o[c] = y.where(~gone, np.clip(X @ w, 0, None))
    o = o[o.season.between(first, last)]
    o = pd.DataFrame({"player_id": o.player_id, "season": o.season, "pts": b.yuh_points(o, b.yuh_scoring())})
    return o.dropna(subset=["player_id"]).groupby(["player_id", "season"], as_index=False).pts.sum()


def label(d: pd.DataFrame, n: pd.DataFrame) -> pd.Series:
    """1 for at least one top-24 season by total yuH points in NFL years 1 to 3."""
    n = n.assign(top=n.groupby("season").pts.rank(ascending=False) <= TOP)
    m = n.merge(d[["gsis_id", "season"]].dropna().rename(columns={"gsis_id": "player_id", "season": "dy"}), on="player_id")
    hit = set(m[m.top & m.season.between(m.dy, m.dy + 2)].player_id)
    return d.gsis_id.isin(hit).astype(float)


def train_rows() -> pd.DataFrame:
    d = pd.read_csv(b.INPUTS)
    d = add_role(d[d.season <= b.LAST_MATURE].reset_index(drop=True))
    n = b.nfl_seasons()
    return d.assign(y=label(d, n[n.season <= 2025]))


def old_rows() -> pd.DataFrame:
    d = pd.read_parquet(b.CACHE / "draft_picks.parquet")
    d = d[d.season.isin(OLD) & d.category.isin(b.POS)].reset_index(drop=True)
    c = pd.read_parquet(b.CACHE / "combine.parquet").dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id")
    return add_role(pd.DataFrame({"season": d.season, "pick": d.pick, "name": d.pfr_player_name, "gsis_id": d.gsis_id,
                                  "pos": d.category, "draft_pos": d.position, "comb_pos": d.pfr_player_id.map(c.pos),
                                  "weight": d.pfr_player_id.map(c.wt)}))


def newton(X, y, pen) -> np.ndarray:
    obj = lambda w: np.logaddexp(0, X @ w).sum() - y @ (X @ w) + 0.5 * (pen * w * w).sum()
    w = np.zeros(X.shape[1])
    for _ in range(100):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y) + pen * w
        if abs(g).max() < 1e-7:
            return w
        s, t = np.linalg.solve((X.T * (p * (1 - p))) @ X + np.diag(pen), g), 1.0
        while obj(w - t * s) > obj(w) and t > 1e-6:
            t /= 2
        w = w - t * s
    raise RuntimeError(f"no convergence, gradient {abs(g).max()}")


def fit(d: pd.DataFrame, by="role"):
    """Logistic on log pick, one slope, N(0, 1) shift per group. Nothing is tuned."""
    levels = sorted(d[by].unique()) if by else []
    x = lambda q: np.column_stack([np.ones(len(q)), np.log(q.pick.astype(float)) - 4,
                                   *[(q[by] == k).astype(float) for k in levels]])
    w = newton(x(d), d.y.to_numpy(float), np.r_[0.0, 0.0, np.ones(len(levels))])
    return lambda q: 1 / (1 + np.exp(-x(q) @ w))


def served(tr: pd.DataFrame, te: pd.DataFrame) -> pd.Series:
    """The live order: draft-pick curve per position on sqrt(three-year points)."""
    o = pd.Series(0.0, index=te.index)
    for k, g in te.groupby("pos"):
        q = tr[tr.pos == k]
        o[g.index] = np.polyval(np.polyfit(np.log(q.pick), np.sqrt(q.y3), 1), np.log(g.pick))
    return o


def auc(s, y) -> float:
    r, y = pd.Series(np.asarray(s)).rank(), np.asarray(y) > 0
    n = y.sum()
    return float((r[y].sum() - n * (n + 1) / 2) / (n * (~y).sum())) if 0 < n < len(y) else np.nan


def evaluate(te: pd.DataFrame, draws=4000) -> dict:
    """te has season, role, y and p_role, p_pos, p_pick, p_live. Classes are the resampling unit."""
    K, G = ("role", "pos", "pick", "live"), [g for _, g in te.groupby("season")]
    ix = np.random.default_rng(7).integers(0, len(G), (draws, len(G)))
    A = {k: np.array([auc(g["p_" + k], g.y) for g in G]) for k in K}
    T = {k: np.array([g.nlargest(10, "p_" + k).y.sum() for g in G]) for k in K}
    L = {k: np.array([-(g.y * np.log(g["p_" + k]) + (1 - g.y) * np.log1p(-g["p_" + k])).sum() for g in G]) for k in K[:3]}
    share = lambda v: round(float((np.nanmean(v[ix], axis=1) > 0).mean()), 4)
    z = np.log(te.p_role / (1 - te.p_role)).to_numpy()
    slope = float(newton(np.c_[np.ones(len(te)), z], te.y.to_numpy(float), np.zeros(2))[1])
    gate = {"auc_share_over_live": share(A["role"] - A["live"]), "logloss_share_over_pick": share(L["pick"] - L["role"]),
            "top10_gain_over_live": round(float((T["role"] - T["live"]).mean()), 3), "calibration_slope": round(slope, 3)}
    a, l, t, s = gate.values()
    return {"pass": bool(a >= .9 and l >= .9 and t >= 0 and .75 <= s <= 1.25), "gate": gate,
            "n": len(te), "hits": int(te.y.sum()), "classes": len(G),
            "auc": {k: round(float(np.nanmean(v)), 4) for k, v in A.items()},
            "top10_hits": {k: round(float(v.mean()), 3) for k, v in T.items()},
            "top10_share_over_live": share(T["role"] - T["live"]),
            "logloss": {k: round(float(v.sum() / len(te)), 5) for k, v in L.items()},
            "expected_over_observed": round(float(te.p_role.sum() / te.y.sum()), 3),
            "by_role": {k: {"n": len(g), "hits": int(g.y.sum()), "expected": round(float(g.p_role.sum()), 1)} for k, g in te.groupby("role")},
            "by_class": {int(g.season.iloc[0]): {"hits": int(g.y.sum()), **{k: round(float(A[k][i]), 3) for k in K},
                                                 "top10_role": int(T["role"][i]), "top10_live": int(T["live"][i])} for i, g in enumerate(G)}}


def predict_all(tr, te) -> pd.DataFrame:
    return te.assign(p_role=fit(tr)(te), p_pos=fit(tr, "pos")(te), p_pick=fit(tr, None)(te), p_live=served(tr, te))


def confirm() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT.name} exists: the 1999-2007 classes are scored once")
    te = old_rows()
    te["y"] = label(te, season_points(1999, 2009))
    res = evaluate(predict_all(train_rows(), te))
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(res, indent=1))


def check() -> None:
    assert role24("LB", "OLB", None, 250) == "RUSH" and role24("LB", "LB", "ILB", 240) == "OFF"
    assert role24("DB", "DB", None, 200) == "DB" and role24("DL", "DE", "DT", 270) == "IDL" and role24("LB", "LB", None, np.nan) == "OFF"
    assert auc([1, 2, 3, 4], [0, 0, 1, 1]) == 1 and np.isnan(auc([1, 2], [0, 0]))
    d, o = train_rows(), old_rows()
    assert abs(fit(d)(d).sum() - d.y.sum()) < 1e-3
    print("train", len(d), "hits", int(d.y.sum()), "| old", len(o), "ids", round(o.gsis_id.notna().mean(), 3),
          "combine pos", round(o.comb_pos.notna().mean(), 3), "weight", round(o.weight.notna().mean(), 3))
    print(pd.crosstab(o.season, o.role).to_string())
    top = lambda n: set(map(tuple, n[n.groupby("season").pts.rank(ascending=False) <= TOP][["player_id", "season"]].to_numpy()))
    a, c = top(season_points(2008, 2024)), top(season_points(2008, 2024, NOT_RECORDED))
    print("2008-2024 top-24 seasons still top 24 with TFL and QB hits estimated:", round(len(a & c) / len(a), 3))
    h = pd.concat([predict_all(d[d.season <= y - 3], d[d.season == y]) for y in range(2013, 2023)])
    for name, drop in (("true stats", ()), ("TFL and QB hits estimated", NOT_RECORDED)):
        dev = evaluate(h.assign(y=label(h, season_points(2008, 2024, drop))))
        print(f"development, forward folds 2013-2022, {name}:", json.dumps({k: v for k, v in dev.items() if k != "by_class"}))
    grid = pd.DataFrame([(p, r, k) for p, r in (("LB", "OFF"), ("LB", "RUSH"), ("DB", "S"), ("DB", "CB"), ("DL", "EDGE"), ("DL", "IDL"))
                         for k in (5, 20, 50, 100)], columns=["pos", "role", "pick"])
    print(grid.assign(p=fit(d)(grid).round(3)).pivot(index="role", columns="pick", values="p").to_string())


if __name__ == "__main__":
    confirm() if "--confirm" in sys.argv else check()
