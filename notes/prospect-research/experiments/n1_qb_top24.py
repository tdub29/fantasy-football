"""N1 (critique row 9): pick-only chance that a drafted QB has a top-24 season in years 1-4. Spec: ledger-n.md."""
from n_common import *  # noqa: F403

tp = population("QB")
m = player_seasons(tp, seasons(), "QB", 4)
label(tp, m, 12)
label(tp, m, 24)
y, g = tp.hit.to_numpy(float), tp.draft_year.to_numpy(int)
X = tp[["log_pick"]].to_numpy(float)
P = {}
for sch in ("fwd", "loco"):
    P[sch, "N1"] = pe.oof(tp, pe.simple_predictor(tp, X, lambda a, b: bpm.fit_baseline(a, b, None), 4), sch)
    P[sch, "BASE"] = pe.oof(tp, lambda s, c, te: np.full(te.sum(), y[pe.fold_mask(g, s, c, 4)].mean()), sch)
    P[sch, "K0_12"] = tp[f"{sch}_K0"].to_numpy(float)
res = {}
for b in ("BASE", "K0_12"):
    f, l = (pe.score(tp, P[s, b], P[s, "N1"], s) for s in ("fwd", "loco"))
    rules, v = pe.decide(f, l)
    res[f"vs_{b}"] = {"rules": rules, "verdict": v, "fwd": f, "loco": l}
k = ~np.isnan(P["fwd", "N1"])
gain = nll(y[k], P["fwd", "BASE"][k]) - nll(y[k], P["fwd", "N1"][k])
r1 = tp.pick.to_numpy()[k] <= 32
res["worst_leave_one_class_out_vs_BASE"] = loo(g[k], gain)
for name, q in (("round 1", r1), ("later", ~r1)):
    yy, pp = y[k][q], P["fwd", "N1"][k][q]
    res[name] = {"n": len(yy), "hits": yy.sum(), "mean_pred": pp.mean(), "obs": yy.mean(), "logloss": bpm.ll(yy, pp)}
res["PASS"] = all(res[f"vs_{b}"]["verdict"].startswith("pass") for b in ("BASE", "K0_12"))
out = tp[["pos", "class", "name", "gsis_id", "pick", "hit"]].assign(**{f"{s}_{n}": v for (s, n), v in P.items()})
finish("N1", res, out)
