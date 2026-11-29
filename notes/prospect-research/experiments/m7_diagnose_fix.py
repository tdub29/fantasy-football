"""M7: why draft slot alone (K0) beats M6, by position, and the fixes pre-registered in ledger-m7.md.

  --diagnose  reads M6-oof.csv and, where present, M6c-oof.csv (row-level, forward folds) and refits M6 and M4 per fold:
              log loss by pick band, calibration-in-the-large and slope, M7 slices with n (band x era),
              per-feature coefficient sign stability across folds, missing shares and fold medians.
              Writes M7-diagnosis.json.
  --score     scores the locked candidates (ledger-m7.md) on the same rows and forward folds as M6-oof.csv,
              lambda by inner leave-one-class-out on each fold's training classes only. Writes M7.json and
              M7-oof.csv (every model on identical rows) and asserts the CSV log losses equal the JSON.

    python notes/prospect-research/experiments/m7_diagnose_fix.py --diagnose
    python notes/prospect-research/experiments/m7_diagnose_fix.py --score
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import warnings

import numpy as np
import pandas as pd

EXP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(EXP))
import m4_cut_model as m4  # noqa: E402
import m6_feature_families as m6  # noqa: E402

bpm, pe, pdb = m6.bpm, m6.pe, m6.pdb
ERAS = (("2013-2019", 2013, 2019), ("2020+", 2020, 9999))
LAMBDAS = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0)   # M6c's grid
LATE = 65   # round 3 on: the pick band where the profile is meant to matter more (locked in ledger-m7.md)
sig = lambda v: 1 / (1 + np.exp(-v))   # noqa: E731


def prepare():
    warnings.filterwarnings("ignore")
    bpm.SOURCE = "db"
    _, _, _, t, _ = bpm.prepare(say=lambda *a: None)
    return m6.landing(t, bpm._CON)


def calib(y, p):
    sl, ic = pe.calib(y, p)
    return {"slope": sl, "intercept": ic, "citl": float(y.mean() - p.mean()), "mean_pred": float(p.mean()),
            "obs": float(y.mean())}


def slices(d, models):
    """Log loss and calibration-in-the-large by pick band, by era, and band x era, with n and events."""
    out = []
    pk, g, y = d.pick.to_numpy(int), d["class"].to_numpy(int), d.y.to_numpy(float)
    bands = [(b, lo, hi) for b, lo, hi in m4.ROUNDS]
    for kind, rows in (("band", [(b, (pk >= lo) & (pk <= hi)) for b, lo, hi in bands]),
                       ("era", [(e, (g >= lo) & (g <= hi)) for e, lo, hi in ERAS]),
                       ("band x era", [(f"{b} {e}", (pk >= lo) & (pk <= hi) & (g >= a) & (g <= z))
                                       for b, lo, hi in bands for e, a, z in ERAS])):
        for name, k in rows:
            if not k.any():
                continue
            out.append({"kind": kind, "slice": name, "n": int(k.sum()), "events": int(y[k].sum()),
                        "obs": float(y[k].mean()),
                        **{m: {"logloss": bpm.ll(y[k], d[f"p_{m}"].to_numpy(float)[k]),
                               "mean_pred": float(d[f"p_{m}"].to_numpy(float)[k].mean())} for m in models}})
    return out


def fwd_folds(tp, win):
    g = tp.draft_year.to_numpy(int)
    for c in pe.test_classes(g, "fwd"):
        tr = pe.fold_mask(g, "fwd", c, win)
        if tp.hit.to_numpy(float)[tr].sum() >= 3:
            yield c, tr, g == c


def diagnose():
    t = prepare()
    o6 = pd.read_csv(EXP / "M6-oof.csv")
    f6c = EXP / "M6c-oof.csv"   # research branch only; main has M6 alone
    o6c = pd.read_csv(f6c) if f6c.exists() else None
    out = {}
    for pos in bpm.POS:
        win, cut = bpm.TARGET[pos][1], bpm.TARGET[pos][0]
        tp = m6.population(t, pos)
        y = tp.hit.to_numpy(float)
        d = o6[o6.pos == pos]
        models = ["K0", "M4", "M6"]
        r = {"n": len(d), "events": int(d.y.sum()),
             "calibration": {m: calib(d.y.to_numpy(float), d[f"p_{m}"].to_numpy(float)) for m in models},
             "slices": slices(d, models)}
        if o6c is not None:   # M6c on its own scored rows, with K0 on the same rows
            dc = o6c[o6c.pos == pos]
            r["m6c_rows"] = {"n": len(dc), "calibration": {m: calib(dc.y.to_numpy(float), dc[f"p_{m}"].to_numpy(float))
                                                           for m in ("K0", "M6c")}, "slices": slices(dc, ["K0", "M6c"])}
        # coefficient sign stability: M6 talent coefficients (standardized inputs) per forward fold
        fam = m6.families(tp, pos)
        cols = [c for v in fam.values() for c in v]
        X = tp[cols + ["log_pick"]].to_numpy(float)
        coef, med, ts_coef = {c: [] for c in cols}, {c: [] for c in cols}, []
        Xt, lp, g = tp[bpm.FEATS[pos]].to_numpy(float), tp.log_pick.to_numpy(float), tp.draft_year.to_numpy(int)
        for c, tr, te in fwd_folds(tp, win):
            mdl = bpm.make_lr(pe.C, len(cols), capital=True).fit(X[tr], y[tr])
            for j, col in enumerate(cols):
                coef[col].append(float(mdl[-1].coef_[0][j]))
                med[col].append(float(np.nanmedian(X[tr, j])))
            s_tr, _ = m4.ts_local(Xt, y, g, tr, te)
            ts_coef.append(float(m4.irls(np.column_stack([np.ones(tr.sum()), lp[tr], s_tr / 100]), y[tr])[2]))
        fam_of = {c: f for f, v in fam.items() for c in v}
        r["m6_coef"] = {c: {"family": fam_of[c], "folds": len(v), "share_positive": float(np.mean(np.array(v) > 0)),
                            "mean": float(np.mean(v)), "min": float(np.min(v)), "max": float(np.max(v)),
                            "missing_share": float(tp[c].isna().mean()),
                            "missing_by_era": {e: float(tp.loc[tp.draft_year.between(a, z), c].isna().mean())
                                               for e, a, z in (("2008-2012", 2008, 2012),) + ERAS},
                            "fold_median_range": [float(np.min(med[c])), float(np.max(med[c]))]}
                        for c, v in coef.items()}
        r["m4_ts_coef"] = {"folds": len(ts_coef), "share_positive": float(np.mean(np.array(ts_coef) > 0)),
                           "mean": float(np.mean(ts_coef)), "min": float(np.min(ts_coef)), "max": float(np.max(ts_coef))}
        r["feature_sets"] = {"M4_talent_score_inputs": bpm.FEATS[pos], "M6_families": fam,
                             "M4_missing_share": {c: float(tp[c].isna().mean()) for c in bpm.FEATS[pos]},
                             "M4_params": "intercept + log pick + one talent percentile, IRLS lambda 1 (talent model C 0.1)",
                             "M6_params": f"intercept + 3 capital spline terms + {len(cols)} standardized features, C 0.1"}
        out[f"{pos}{cut}"] = r
        cb = r["calibration"]
        print(f"{pos}{cut} n={r['n']} slope K0 {cb['K0']['slope']:.2f} M4 {cb['M4']['slope']:.2f} M6 {cb['M6']['slope']:.2f} | "
              + " ".join(f"{s['slice']}:n{s['n']} K0 {s['K0']['logloss']:.3f} M4 {s['M4']['logloss']:.3f} M6 {s['M6']['logloss']:.3f}"
                         for s in r["slices"] if s["kind"] == "band")
              + f" | ts+ {r['m4_ts_coef']['share_positive']:.0%} | "
              + ", ".join(f"{c} {v['share_positive']:.0%}/{v['missing_share']:.0%}m" for c, v in r["m6_coef"].items()))
    rec = {"id": "M7-diagnosis", "created_at_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
           "git_head": pe.git_head(), "inputs": ["M6-oof.csv"] + (["M6c-oof.csv"] if o6c is not None else []),
           "script_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest(),
           "results": out}
    (EXP / "M7-diagnosis.json").write_text(json.dumps(rec, indent=1, default=float), encoding="utf-8")


# ----------------------------------------------------------------------------- candidates (ledger-m7.md)

def feats_ts(tp, y, band):
    """M4's talent score (fold-local percentile of the builder's talent model), z-scored on the training
    rows; band adds ts_z x 1(pick >= LATE)."""
    Xt, g = tp[bpm.FEATS[tp.pos.iloc[0]]].to_numpy(float), tp.draft_year.to_numpy(int)
    late = (tp.pick.to_numpy(int) >= LATE).astype(float)

    def f(tr, te):
        s_tr, s_te = m4.ts_local(Xt, y, g, tr, te)
        mu, sd = s_tr.mean(), s_tr.std() or 1.0
        z_tr, z_te = (s_tr - mu) / sd, (s_te - mu) / sd
        if not band:
            return z_tr[:, None], z_te[:, None]
        return np.column_stack([z_tr, z_tr * late[tr]]), np.column_stack([z_te, z_te * late[te]])
    return f


def feats_raw(tp, cols):
    """The talent model's own inputs, z-scored on the training rows, missing -> 0 plus one indicator per input."""
    A = tp[cols].to_numpy(float)

    def f(tr, te):
        mu, sd = np.nanmean(A[tr], 0), np.nanstd(A[tr], 0)
        mu, sd = np.where(np.isfinite(mu), mu, 0.0), np.where(np.isfinite(sd) & (sd > 0), sd, 1.0)
        def z(m):
            Z = (A[m] - mu) / sd
            return np.column_stack([np.nan_to_num(Z, nan=0.0), np.isnan(Z).astype(float)])
        return z(tr), z(te)
    return f


def offset_predictor(tp, y, win, feats, log):
    """K0 log-odds as a fixed offset (K0 refit on the training rows) plus a ridge adjustment on feats;
    lambda from LAMBDAS by inner leave-one-class-out over the fold's training classes only."""
    from m6c_offset_ridge import irls_off   # research branch (agent/m6c line)
    g, lp = tp.draft_year.to_numpy(int), tp.log_pick.to_numpy(float)

    def fit_pred(tr, te, lam=None, cache=None):
        k0 = bpm.fit_baseline(lp[tr, None], y[tr], None)
        off = [bpm.logit(k0.predict_proba(lp[m, None])[:, 1]) for m in (tr, te)]
        Xtr, Xte = feats(tr, te)
        one = lambda X: np.column_stack([np.ones(len(X)), X])   # noqa: E731
        return {l: sig(one(Xte) @ irls_off(one(Xtr), y[tr], off[0], l) + off[1]) for l in ([lam] if lam else LAMBDAS)}

    def predict(scheme, c, te):
        tr = pe.fold_mask(g, scheme, c, win)
        assert g[tr].max(initial=-1) <= c - win, "fold trains on an open outcome window"
        if y[tr].sum() < 3:
            return np.full(te.sum(), np.nan)
        tot = {l: 0.0 for l in LAMBDAS}
        for c2 in np.unique(g[tr]):
            itr, ite = tr & (g != c2), tr & (g == c2)
            if y[itr].sum() < 3:
                continue
            for l, p in fit_pred(itr, ite).items():
                tot[l] += bpm.ll(y[ite], p) * ite.sum()
        lam = min(LAMBDAS, key=lambda l: (tot[l], -l))   # ties go to the stronger penalty
        log.append((int(c), lam))
        return fit_pred(tr, te, lam)[lam]
    return predict


CANDIDATES = {
    "F1": ("K0 offset + ridge on M4's talent score", lambda tp, y: feats_ts(tp, y, False)),
    "F2": ("F1 + talent score x round 3 on", lambda tp, y: feats_ts(tp, y, True)),
    "F3": ("K0 offset + ridge on the talent model's own inputs, missing indicators", lambda tp, y: feats_raw(tp, bpm.FEATS[tp.pos.iloc[0]])),
}


def score():
    t = prepare()
    o6 = pd.read_csv(EXP / "M6-oof.csv")
    res, frames, configs = {}, [], []
    for pos in bpm.POS:
        win, cut = bpm.TARGET[pos][1], bpm.TARGET[pos][0]
        tp = m6.population(t, pos)
        y = tp.hit.to_numpy(float)
        ref = o6[o6.pos == pos].set_index("gsis_id").reindex(tp.gsis_id)
        k = ref.y.notna().to_numpy()   # exactly M6-oof.csv's scored rows
        assert (ref.y.to_numpy()[k] == y[k]).all(), f"{pos}: labels differ from M6-oof.csv"
        p = {m: ref[f"p_{m}"].to_numpy(float) for m in ("K0", "M4", "M6", "BASE")}
        lams = {}
        for cid, (desc, mk) in CANDIDATES.items():
            lams[cid] = []
            p[cid] = pe.oof(tp, offset_predictor(tp, y, win, mk(tp, y), lams[cid]), "fwd")
            configs.append(f"{pos}{cut} {cid} ({desc}) lambda grid {list(LAMBDAS)} inner LOCO")
        for cid in CANDIDATES:
            assert not np.isnan(p[cid][k]).any(), f"{pos} {cid}: missing a prediction on a scored row"
        m = lambda a: np.where(k, a, np.nan)   # noqa: E731
        pk = {kk: m(v) for kk, v in p.items()}
        ll = {kk: bpm.ll(y[k], v[k]) for kk, v in pk.items()}
        r = {"n": int(k.sum()), "events": int(y[k].sum()), "logloss": ll, "lambda_by_fold": lams, "candidates": {}}
        for cid in CANDIDATES:
            s = pe.score(tp, pk["K0"], pk[cid], "fwd")
            sl = s["cand"]["slope"]
            r["candidates"][cid] = {"vs_K0": s, "vs_M6_boot": pe.score(tp, pk["M6"], pk[cid], "fwd")["boot"],
                                    "vs_M4_boot": pe.score(tp, pk["M4"], pk[cid], "fwd")["boot"],
                                    "promote": bool(ll[cid] < ll["K0"] and 0.75 <= sl <= 1.25)}
        f = m6.oof_frame(tp, ref.reset_index(), cut, k, pk)
        r["slices"] = slices(f, ["K0", "M4", "M6", *CANDIDATES])
        frames.append(f)
        res[f"{pos}{cut}"] = r
        print(f"{pos}{cut} n={r['n']} " + " ".join(f"{kk} {v:.4f}" for kk, v in ll.items() if kk != "BASE") + " | "
              + " ".join(f"{c}: slope {v['vs_K0']['cand']['slope']:.2f} beatsK0 {v['vs_K0']['boot']['p']:.0%} "
                         f"promote {v['promote']}" for c, v in r["candidates"].items())
              + " | lambdas " + str({c: sorted({l for _, l in v}) for c, v in lams.items()}))
    rec = {"id": "M7", "created_at_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
           "git_head": pe.git_head(), "charter": pe.CHARTER, "ledger": "ledger-m7.md",
           "sources_sha256": hashlib.sha256(json.dumps(pdb.source_shas(bpm._CON), sort_keys=True).encode()).hexdigest(),
           "script_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest(),
           "spec": {"offset": "K0 logit refit per fold", "lambdas": LAMBDAS, "late_pick": LATE,
                    "candidates": {c: d for c, (d, _) in CANDIDATES.items()},
                    "promotion_rule": "mean forward log loss < K0 AND calibration slope in 0.75-1.25, per position"},
           "configurations": configs, "results": res}
    (EXP / "M7.json").write_text(json.dumps(rec, indent=1, default=float), encoding="utf-8")
    m6.write_oof("M7", frames, rec, lambda r: r["logloss"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--diagnose", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()
    if a.diagnose:
        diagnose()
    if a.score:
        score()
