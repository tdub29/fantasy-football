"""M6c: M6b's families as a ridge adjustment on top of the K0 log-odds, scored under charter v2.

Spec locked in ledger-m6.md (M6c section) before scoring. One run, no iteration.
  logit P(hit) = K0 logit (fixed offset, K0 refit on the fold's training rows) + b0 + sum_f w_f . z_f
  z_f: a family's features standardized on the fold's training rows, missing set to 0 (no adjustment),
       plus one 0/1 indicator per family (1 when any of its features is missing). athl_comp percentiles
       come from the fold's training rows only (m6b.athl_comp).
  Ridge lambda (intercept free) from {0.3, 1, 3, 10, 30, 100} by inner leave-one-class-out log loss on the
  forward fold's training classes only; each inner fit refits K0 and the scaling on its own rows.
Families and hit lines as M6b. Scored against K0, M4 (M4-oof.csv), M6 and M6b (refit) on identical rows,
with ablation (drop one family and its indicator; lambda re-chosen the same way).

    python notes/prospect-research/experiments/m6c_offset_ridge.py            # writes M6c.json and M6c-oof.csv
    python notes/prospect-research/experiments/m6c_offset_ridge.py --freeze-only   # served table from M6c.json, no rescoring
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import warnings

import numpy as np
import pandas as pd

EXP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(EXP))
import m6_feature_families as m6  # noqa: E402
import m6b_landing_athleticism as m6b  # noqa: E402

bpm, pe, pdb = m6.bpm, m6.pe, m6.pdb
LAMBDAS = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0)


def irls_off(X, y, off, lam):
    w = np.zeros(X.shape[1])
    pen = np.full(X.shape[1], lam)
    pen[0] = 0.0
    for _ in range(100):
        q = 1 / (1 + np.exp(-(X @ w + off)))
        dx = np.linalg.solve((X * (q * (1 - q))[:, None]).T @ X + np.diag(pen), X.T @ (q - y) + pen * w)
        w -= dx
        if np.abs(dx).max() < 1e-8:
            break
    return w


def design(tr_rows, rows, fam):
    """Standardized family features (missing -> 0) plus one missing indicator per family."""
    cols = [np.ones(len(rows))]
    for f, cs in fam.items():
        if f == "athleticism":
            A_tr, A = m6b.athl_comp(tr_rows, tr_rows)[:, None], m6b.athl_comp(tr_rows, rows)[:, None]
        else:
            A_tr, A = tr_rows[cs].to_numpy(float), rows[cs].to_numpy(float)
        mu, sd = np.nanmean(A_tr, 0), np.nanstd(A_tr, 0)
        sd = np.where(np.isfinite(sd) & (sd > 0), sd, 1.0)
        mu = np.where(np.isfinite(mu), mu, 0.0)
        Z = (A - mu) / sd
        miss = np.isnan(Z).any(1).astype(float)
        cols += [np.nan_to_num(Z, nan=0.0), miss[:, None]]
    return np.column_stack(cols)


def k0_logit(tr_rows, ytr, rows):
    m = bpm.fit_baseline(tr_rows[["log_pick"]].to_numpy(float), ytr, None)
    return bpm.logit(m.predict_proba(rows[["log_pick"]].to_numpy(float))[:, 1])


def fit_predict(tr_rows, ytr, te_rows, fam, lam):
    w = irls_off(design(tr_rows, tr_rows, fam), ytr, k0_logit(tr_rows, ytr, tr_rows), lam)
    return 1 / (1 + np.exp(-(design(tr_rows, te_rows, fam) @ w + k0_logit(tr_rows, ytr, te_rows))))


def choose_lambda(rows, y, fam):
    g = rows.draft_year.to_numpy(int)
    best = None
    for lam in LAMBDAS:
        ll, n = 0.0, 0
        for c in np.unique(g):
            tr, te = g != c, g == c
            if y[tr].sum() < 3:
                continue
            p = fit_predict(rows[tr], y[tr], rows[te], fam, lam)
            ll += bpm.ll(y[te], p) * te.sum(); n += te.sum()
        if n and (best is None or ll / n < best[1]):
            best = (lam, ll / n)
    return best[0] if best else 10.0


def predictor(tp, y, fam, win, log):
    g = tp.draft_year.to_numpy(int)

    def predict(scheme, c, te):
        tr = pe.fold_mask(g, scheme, c, win)
        assert g[tr].max(initial=-1) <= c - win, "fold trains on an open outcome window"
        if y[tr].sum() < 3:
            return np.full(te.sum(), np.nan)
        lam = choose_lambda(tp[tr].reset_index(drop=True), y[tr], fam)   # training classes only
        log.append((int(c), lam))
        return fit_predict(tp[tr], y[tr], tp[te], fam, lam)
    return predict


def run(say=print):
    warnings.filterwarnings("ignore")
    bpm.SOURCE = "db"
    _, _, _, t, _ = bpm.prepare(say=lambda *a: None)
    con = bpm._CON
    t = m6b.landing_b(m6b.combine(m6.landing(t, con), con), con)
    oof = pd.read_csv(EXP / "M4-oof.csv")
    res, frames = {}, []
    for pos in bpm.POS:
        win, cut = bpm.TARGET[pos][1], bpm.TARGET[pos][0]
        tp = m6.population(t, pos)
        y = tp.hit.to_numpy(float)
        ref = oof[(oof.pos == pos) & (oof.cut == cut)].set_index("gsis_id").reindex(tp.gsis_id)
        assert (ref.y.to_numpy() == y).all(), f"{pos}: rows differ from M4-oof.csv"
        f6 = m6.families(tp, pos)
        land = ["tm_pass_att_prev", "vac_share", "inc_top", "snap_vac", "snap_inc", "dc_starter_left"]
        fam = {"production": f6["production"], "athleticism": ["athl_comp"], "age": f6["age"], "landing": land}
        assert not {c for v in fam.values() for c in v} & m6.LEAK
        lams = {}
        p = {}
        for name, fm in [("M6c", fam)] + [(f"M6c without {f}", {k: v for k, v in fam.items() if k != f}) for f in fam]:
            lams[name] = []
            p[name] = pe.oof(tp, predictor(tp, y, fm, win, lams[name]), "fwd")
        b6 = {"production": f6["production"], "age": f6["age"], "landing": land}
        p["M6b"] = pe.oof(tp, m6b.predictor(tp, y, [c for v in b6.values() for c in v], win, True), "fwd")
        p["M6"] = pe.oof(tp, m6.predictor(tp, y, [c for v in f6.values() for c in v], win), "fwd")
        k = ~np.isnan(ref.fwd_K0.to_numpy()) & ~np.isnan(ref.fwd_BASE.to_numpy()) & ~np.isnan(ref.fwd_M4.to_numpy())
        for v in p.values():
            k &= ~np.isnan(v)
        m = lambda a: np.where(k, a, np.nan)   # noqa: E731
        K0, BASE, M4 = (m(ref[c].to_numpy()) for c in ("fwd_K0", "fwd_BASE", "fwd_M4"))
        C = m(p["M6c"])
        ll = {"K0": bpm.ll(y[k], K0[k]), "M4": bpm.ll(y[k], M4[k]), "M6": bpm.ll(y[k], m(p["M6"])[k]),
              "M6b": bpm.ll(y[k], m(p["M6b"])[k]), "M6c": bpm.ll(y[k], C[k])}
        r = {"n": int(k.sum()), "events": int(y[k].sum()), "families": fam, "logloss": ll, "lambda_by_fold": lams["M6c"],
             "vs_K0": pe.score(tp, K0, C, "fwd"), "vs_BASE": pe.score(tp, BASE, C, "fwd"),
             "vs_M6": pe.score(tp, m(p["M6"]), C, "fwd"),
             "ablation": {kk: bpm.ll(y[k], m(v)[k]) for kk, v in p.items() if kk.startswith("M6c")}}
        sl = r["vs_K0"]["cand"]["slope"]
        r["serve"] = bool(ll["M6c"] <= ll["M6"] + 0.001 and 0.75 <= sl <= 1.25)   # locked rule
        res[f"{pos}{cut}"] = r
        frames.append(m6.oof_frame(tp, ref, cut, k, {"K0": K0, "BASE": BASE, "M4": M4, "M6": m(p["M6"]),
                                                     "M6b": m(p["M6b"]), "M6c": C}))
        a = r["ablation"]
        say(f"{pos}{cut} n={r['n']} " + " ".join(f"{kk} {v:.4f}" for kk, v in ll.items())
            + f" slope {sl:.2f} beatsK0 {r['vs_K0']['boot']['p']:.0%} beatsM6 {r['vs_M6']['boot']['p']:.0%} "
            f"beatsBASE {r['vs_BASE']['boot']['p']:.0%} serve {r['serve']} | "
            + ", ".join(f"{kk[12:]} {v - a['M6c']:+.4f}" for kk, v in a.items() if kk != "M6c")
            + f" | lambdas {sorted(set(l for _, l in lams['M6c']))}")
    rec = {"id": "M6c", "created_at_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
           "git_head": pe.git_head(), "charter": pe.CHARTER,
           "sources_sha256": hashlib.sha256(json.dumps(pdb.source_shas(con), sort_keys=True).encode()).hexdigest(),
           "script_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest(),
           "spec": {"offset": "K0 logit", "lambdas": LAMBDAS, "missing": "0 + per-family indicator",
                    "serve_rule": "M6c log loss <= M6 + 0.001 and slope in 0.75-1.25, per position"}, "results": res}
    (EXP / "M6c.json").write_text(json.dumps(rec, indent=1, default=float), encoding="utf-8")
    m6.write_oof("M6c", frames, rec, lambda r: r["logloss"])
    return t, rec


def write_freeze(t, rec):
    """Served M6c table for positions that passed the locked rule: final fit on every mature class 2008+
    (lambda by inner leave-one-class-out over all of them), per player chance, an additive Shapley
    breakdown of log-odds contributions (draft slot = his K0 logit minus the training mean K0 logit),
    the typical draftee's chance, and his missing inputs (set to 0 adjustment plus the family flag)."""
    gsis_map, espn_map = bpm.sleeper_maps()
    sig = lambda v: 1 / (1 + np.exp(-v))   # noqa: E731
    out, lam_final = {}, {}
    for key, r in rec["results"].items():
        if not r["serve"]:
            continue
        pos = key[:2]
        fam = r["families"]
        tp = m6.population(t, pos)
        y = tp.hit.to_numpy(float)
        lam = choose_lambda(tp, y, fam)
        lam_final[key] = lam
        w = irls_off(design(tp, tp, fam), y, k0_logit(tp, y, tp), lam)
        k0_mean = float(np.mean(k0_logit(tp, y, tp)))
        serve = t[(t.pos == pos) & t.gsis_id.notna() & (t.draft_year >= bpm.SCORE_FROM)].reset_index(drop=True)
        X = design(tp, serve, fam)
        off = k0_logit(tp, y, serve)
        spans, j = {}, 1
        for f, cs in fam.items():
            spans[f] = list(range(j, j + (1 if f == "athleticism" else len(cs)) + 1))
            j = spans[f][-1] + 1
        base = k0_mean + w[0]
        for i, row in serve.iterrows():
            slp = gsis_map.get(str(row.gsis_id)) or espn_map.get(str(row.espn_id))
            if not slp:
                continue
            contrib = {"capital": float(off[i] - k0_mean), **{f: float(X[i, s] @ w[s]) for f, s in spans.items()}}
            pr = sig(base + sum(contrib.values()))
            sh = m6.shapley(base, contrib)
            assert abs(sum(sh.values()) - 100 * (pr - sig(base))) < 1e-9, "breakdown does not sum"
            miss = [c for f, cs in fam.items() for c in (cs if f != "athleticism" else [])
                    if pd.isna(row[c])]
            if "athleticism" in fam and np.isnan(m6b.athl_comp(tp, serve.iloc[[i]])[0]):
                miss.append("athl_comp")
            out[slp] = [pos, round(float(pr), 4), {f: round(v, 2) for f, v in sh.items()}, miss, round(float(sig(base)), 4)]
    src = m6.FREEZE.read_text(encoding="utf-8")
    head, body = src.split("window.PROSPECT_CUT_MODEL=", 1)
    cm = json.loads(body.strip().rstrip(";"))
    cm.pop("sha256", None)
    cm["m6c"] = {"model": "M6c: K0 log-odds offset plus ridge family adjustment (missing = 0 plus indicator)",
                 "scoring": "notes/prospect-research/experiments/M6c.json", "frozen_at_utc": rec["created_at_utc"],
                 "scoring_script_sha256": rec["script_sha256"],
                 "freeze_script_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest(),
                 "served": sorted(lam_final), "lambda": lam_final,
                 "note": "served where the locked rule passed (log loss <= M6 + 0.001, slope 0.75-1.25)",
                 "players": out}
    cm["sha256"] = hashlib.sha256(json.dumps(cm, separators=(",", ":")).encode()).hexdigest()
    m6.FREEZE.write_text(head + f"window.PROSPECT_CUT_MODEL={json.dumps(cm, separators=(',', ':'))};\n", encoding="utf-8")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze-only", action="store_true")
    if ap.parse_args().freeze_only:   # rebuild the population exactly as run() does, then freeze from M6c.json
        warnings.filterwarnings("ignore")
        bpm.SOURCE = "db"
        _, _, _, t0, _ = bpm.prepare(say=lambda *a: None)
        t0 = m6b.landing_b(m6b.combine(m6.landing(t0, bpm._CON), bpm._CON), bpm._CON)
        write_freeze(t0, json.loads((EXP / "M6c.json").read_text(encoding="utf-8")))
    else:
        run()
