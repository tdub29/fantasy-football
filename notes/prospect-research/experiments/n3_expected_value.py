"""N3 (critique row 8): expected points above replacement in the hit window, per league format. Spec: ledger-n.md."""
from n_common import *  # noqa: F403

DED = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
FORMATS = {"1QB_4FLEX": (4, 0, -2), "SF_4FLEX": (4, 1, -1), "1QB_2FLEX": (2, 0, -1)}   # flex, superflex, points per INT
TEAMS = 10
NAMES = ("EV", "MEAN", "LINE", "ONE_SIZE")


def with_replacement(s, fmt):
    """Per-game points in the format, and the best per-game mark left out of 10 teams' optimal lineups, by season."""
    flex, sf, ip = FORMATS[fmt]
    s = s.assign(pg=s.ppg + (ip + 2) * s.ints / s.games)   # nflverse PPR points already charge -2 per interception
    repl = {}
    for yr, a in s[s.spos.isin(DED)].groupby("season"):
        a = a.sort_values("pg", ascending=False)
        left = a[a.groupby("spos").cumcount() >= a.spos.map(DED) * TEAMS]
        left = left.drop(left[left.spos != "QB"].index[:flex * TEAMS])
        left = left.drop(left.index[:sf * TEAMS])
        repl.update({(yr, p): v for p, v in left.groupby("spos").pg.max().items()})
    return s, repl


def boot(d, g, n=4000, seed=7):
    a = pd.DataFrame({"g": g, "d": d}).groupby("g").d.agg(["sum", "size"]).to_numpy()
    i = np.random.default_rng(seed).integers(0, len(a), (n, len(a)))
    r = a[i, 0].sum(1) / a[i, 1].sum(1)
    return {"p": (r > 0).mean(), "lo": np.percentile(r, 5), "hi": np.percentile(r, 95)}


def line(x, v, at):
    return np.maximum(np.polyval(np.polyfit(x, v, 1), at), 0)


S0, res, rows = seasons(), {}, []
for fmt in FORMATS:
    S, repl = with_replacement(S0, fmt)
    for pos in bpm.POS:
        win = bpm.TARGET[pos][1]
        tp = population(pos)
        m = player_seasons(tp, S, pos, win)
        label(tp, m, bpm.TARGET[pos][0])
        v = np.maximum(m.pg - [repl[yr, pos] for yr in m.season], 0) * m.games
        V = v.groupby(m.i).sum().reindex(range(len(tp))).fillna(0).to_numpy()
        y, g, lp = tp.hit.to_numpy(float), tp.draft_year.to_numpy(int), tp.log_pick.to_numpy(float)
        P = {(s, n): np.full(len(tp), np.nan) for s in ("fwd", "loco") for n in NAMES}
        for sch in ("fwd", "loco"):
            q = tp[f"{sch}_K0"].to_numpy(float)
            for c in pe.test_classes(g, sch):
                tr, te = pe.fold_mask(g, sch, c, win), g == c
                h, miss = tr & (y == 1), tr & (y == 0)
                if h.sum() < 3 or np.isnan(q[te]).any():
                    continue
                size = V[h].mean()
                P[sch, "ONE_SIZE"][te] = q[te] * size + (1 - q[te]) * V[miss].mean()
                if pos == "RB":
                    size = line(lp[h], V[h], lp[te])
                P[sch, "EV"][te] = q[te] * size + (1 - q[te]) * V[miss].mean()
                P[sch, "MEAN"][te] = V[tr].mean()
                P[sch, "LINE"][te] = line(lp[tr], V[tr], lp[te])
        k, kl = ~np.isnan(P["fwd", "EV"]), ~np.isnan(P["loco", "EV"])
        se = {n: (V - P["fwd", n]) ** 2 for n in NAMES}
        base = min(("MEAN", "LINE") + (("ONE_SIZE",) if pos == "RB" else ()), key=lambda n: se[n][k].mean())
        d, r20 = se[base] - se["EV"], k & (g >= pe.REGIME)
        dl = (V - P["loco", base]) ** 2 - (V - P["loco", "EV"]) ** 2
        b, ratio = boot(d[k], g[k]), P["fwd", "EV"][k].sum() / V[k].sum()
        rules = {"1 fwd squared error lower": d[k].mean() > 0, "2 loco squared error lower": dl[kl].mean() > 0,
                 "3 bootstrap >= 90%": b["p"] >= 0.90, "4 2020+ not worse": d[r20].mean() >= 0,
                 "5 predicted total / actual total 0.80-1.25": 0.80 <= ratio <= 1.25}
        res[f"{pos} {fmt}"] = {
            "n": k.sum(), "hits": y[k].sum(), "stronger_baseline": base, "rmse": {n: np.sqrt(e[k].mean()) for n, e in se.items()},
            "boot": b, "boot_vs_MEAN": boot((se["MEAN"] - se["EV"])[k], g[k]), "total_ratio": ratio,
            "total_ratio_2020": P["fwd", "EV"][r20].sum() / V[r20].sum(), "actual_mean": V[k].mean(),
            "mean_value_hit": V[k & (y == 1)].mean(), "mean_value_miss": V[k & (y == 0)].mean(),
            "worst_leave_one_class_out": loo(g[k], d[k]), "rules": {a: bool(x) for a, x in rules.items()},
            "PASS": bool(all(rules.values()))}
        rows.append(tp[["pos", "class", "name", "gsis_id", "pick", "hit", "fwd_K0", "loco_K0"]].assign(
            format=fmt, value=V, **{f"{s}_{n}": x for (s, n), x in P.items()}))
finish("N3", res, pd.concat(rows))
