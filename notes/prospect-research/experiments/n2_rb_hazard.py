"""N2 (critique row 10): year-by-year RB top-24 chance, trained on every season final by the draft. Spec: ledger-n.md."""
from n_common import *  # noqa: F403

W = 3
tp = population("RB")
m = player_seasons(tp, seasons(), "RB", W)
label(tp, m, 24)
g, lp = tp.draft_year.to_numpy(int), tp.log_pick.to_numpy(float)
y = tp.hit.to_numpy(float)
first = m[m["rank"] <= 24].groupby("i").k.min().reindex(range(len(tp))).fillna(99).to_numpy()   # year of first hit
pp = np.array([(i, k) for i in range(len(tp)) for k in range(1, W + 1) if k <= first[i]])
pi, pk = pp[:, 0], pp[:, 1]
ev = (first[pi] == pk).astype(float)
used = {}


def ds(i, k):
    return np.column_stack([k == 2, k == 3, lp[i]]).astype(float)


def predict(scheme, c, te):
    if scheme == "fwd":   # NFL season class + k - 1 must be over before class c is drafted
        tr = g[pi] + pk - 1 <= c - 1
        assert (g[pi][tr] < c).all()
        op = tr & (g[pi] > c - W)
        used[int(c)] = {"rows": tr.sum(), "rows_from_open_classes": op.sum(), "hits_from_open_classes": ev[op].sum()}
    else:
        tr = (g[pi] != c) & (g[pi] <= pe.DEV_END)
    f = bpm.make_lr(bpm.C_FIXED, 2, capital=True).fit(ds(pi[tr], pk[tr]), ev[tr])
    i = np.flatnonzero(te)
    return 1 - np.prod([1 - f.predict_proba(ds(i, np.full(len(i), k)))[:, 1] for k in range(1, W + 1)], axis=0)


H1 = {s: pe.oof(tp, predict, s) for s in ("fwd", "loco")}
K0, M7p = tp.fwd_K0.to_numpy(float), tp.fwd_M7.to_numpy(float)
H1f = np.where(np.isnan(M7p), np.nan, H1["fwd"])
H2 = 1 / (1 + np.exp(-(bpm.logit(H1f) + bpm.logit(M7p) - bpm.logit(K0))))
loco = pe.score(tp, tp.loco_K0.to_numpy(float), H1["loco"], "loco")
res = {"training_rows_by_fold": used}
for name, p in (("H1", H1f), ("H2", H2)):
    for b, pb in (("K0", K0), ("M7", M7p)):
        f = pe.score(tp, pb, p, "fwd")
        rules, _ = pe.decide(f, loco)
        k = ~np.isnan(p)
        res[f"{name}_vs_{b}"] = {"rules": rules, "all_rules": all(rules.values()), "fwd": f,
                                 "worst_leave_one_class_out": loo(g[k], nll(y[k], pb[k]) - nll(y[k], p[k]))}
res["loco_H1_vs_K0"] = loco
res["PASS"] = res["H1_vs_K0"]["all_rules"] and res["H1_vs_M7"]["all_rules"]
cols = ["pos", "class", "name", "gsis_id", "pick", "hit", "fwd_K0", "fwd_M7", "loco_K0"]
finish("N2", res, tp[cols].assign(fwd_H1=H1f, fwd_H2=H2, loco_H1=H1["loco"]))
