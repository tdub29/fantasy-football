"""Served table for the M7 candidates that passed the locked promotion rule (ledger-m7.md), from M7.json without
rescoring. Per position: the passing candidate with the lowest forward log loss, final fit on every mature class
2008+ with lambda by inner leave-one-class-out over all of them (as in scoring). Per player: chance, an additive
Shapley breakdown of log-odds contributions (draft slot = his K0 logit minus the training mean K0 logit; the
profile terms grouped by family), the typical draftee's chance and the inputs he lacks. Asserts the breakdown
sums for every player and that the chances equal m7_diagnose_fix.offset_predictor's on the same fit.

    python notes/prospect-research/experiments/m7_freeze.py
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
import m7_diagnose_fix as m7  # noqa: E402
from m6c_offset_ridge import irls_off  # noqa: E402

m6, bpm, pe = m7.m6, m7.bpm, m7.pe
FAMILY = {"rush_ypg_best": "production", "comp_final": "production", "ryptpa_final": "production",
          "scrim_ypg": "production", "ryptpa_career": "production", "ryptpa_best": "production",
          "weight": "athleticism", "speed_score": "athleticism", "draft_age": "age", "early": "age",
          "stars": "recruiting", "power": "conference"}
SENTINEL = 9999   # draft_year given to serve rows so the forward fold trains on every mature class


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()


def fit_final(U, y, tr, te, feats):
    """Same objective and lambda rule as offset_predictor, returning the parts for the breakdown."""
    g, lp = U.draft_year.to_numpy(int), U.log_pick.to_numpy(float)
    one = lambda X: np.column_stack([np.ones(len(X)), X])   # noqa: E731

    def parts(a, b):
        k0 = bpm.fit_baseline(lp[a, None], y[a], None)
        off_a, off_b = (bpm.logit(k0.predict_proba(lp[m, None])[:, 1]) for m in (a, b))
        Xa, Xb = feats(a, b)
        return off_a, off_b, one(Xa), one(Xb)
    tot = {l: 0.0 for l in m7.LAMBDAS}
    for c2 in np.unique(g[tr]):
        a, b = tr & (g != c2), tr & (g == c2)
        if y[a].sum() < 3:
            continue
        oa, ob, Xa, Xb = parts(a, b)
        for l in m7.LAMBDAS:
            tot[l] += bpm.ll(y[b], m7.sig(Xb @ irls_off(Xa, y[a], oa, l) + ob)) * b.sum()
    lam = min(m7.LAMBDAS, key=lambda l: (tot[l], -l))
    oa, ob, Xa, Xb = parts(tr, te)
    return lam, irls_off(Xa, y[tr], oa, lam), float(oa.mean()), ob, Xb


def main():
    warnings.filterwarnings("ignore")
    rec = json.loads((EXP / "M7.json").read_text(encoding="utf-8"))
    t = m7.prepare()
    gsis_map, espn_map = bpm.sleeper_maps()
    out, served, lam_final, fams = {}, {}, {}, {}
    for key, r in rec["results"].items():
        ok = {c: r["logloss"][c] for c, v in r["candidates"].items() if v["promote"]}
        if not ok:
            continue
        cid, pos = min(ok, key=ok.get), key[:2]
        tp = m6.population(t, pos)
        serve = t[(t.pos == pos) & t.gsis_id.notna() & (t.draft_year >= bpm.SCORE_FROM)].assign(draft_year=SENTINEL)
        U = pd.concat([tp, serve], ignore_index=True)
        y = np.r_[tp.hit.to_numpy(float), np.zeros(len(serve))]
        tr = np.r_[np.ones(len(tp), bool), np.zeros(len(serve), bool)]
        te = ~tr
        feats = m7.CANDIDATES[cid][1](U, y)
        lam, w, k0_mean, off, X = fit_final(U, y, tr, te, feats)
        # cross-check against the scoring code path on the same fit
        log = []
        p_chk = m7.offset_predictor(U, y, 1, feats, log)("fwd", SENTINEL, te)
        inputs = bpm.FEATS[pos]
        if cid == "F3":   # columns: z per input, then one indicator per input
            span = {}
            for j, c in enumerate(inputs):
                span.setdefault(FAMILY[c], []).extend([1 + j, 1 + len(inputs) + j])
        else:             # F1: ts_z; F2: ts_z and ts_z x late
            span = {"profile": list(range(1, X.shape[1]))}
        base = k0_mean + w[0]
        sv = serve.reset_index(drop=True)
        p_all = m7.sig(X @ w + off)
        assert log == [(SENTINEL, lam)] and np.allclose(p_all, p_chk, atol=1e-12), f"{pos}: freeze differs from scoring path"
        for i, row in sv.iterrows():
            slp = gsis_map.get(str(row.gsis_id)) or espn_map.get(str(row.espn_id))
            if not slp:
                continue
            contrib = {"capital": float(off[i] - k0_mean), **{f: float(X[i, s] @ w[s]) for f, s in span.items()}}
            pr = m7.sig(base + sum(contrib.values()))
            assert abs(pr - p_all[i]) < 1e-12
            sh = m6.shapley(base, contrib)
            assert abs(sum(sh.values()) - 100 * (pr - m7.sig(base))) < 1e-9, "breakdown does not sum"
            miss = [c for c in inputs if pd.isna(row[c])]
            out[slp] = [pos, round(float(pr), 4), {f: round(v, 2) for f, v in sh.items()}, miss, round(float(m7.sig(base)), 4)]
        served[pos], lam_final[key], fams[pos] = cid, lam, {"inputs": inputs, "breakdown": ["capital", *span]}
        print(f"{key}: {cid} lambda {lam} players {sum(v[0] == pos for v in out.values())}")
    src = m6.FREEZE.read_text(encoding="utf-8")
    head, body = src.split("window.PROSPECT_CUT_MODEL=", 1)
    cm = json.loads(body.strip().rstrip(";"))
    cm.pop("sha256", None)
    cm["m7"] = {"model": "M7: K0 log-odds offset plus a ridge adjustment for the college profile (ledger-m7.md)",
                "scoring": "notes/prospect-research/experiments/M7.json", "frozen_at_utc": rec["created_at_utc"],
                "scoring_script_sha256": rec["script_sha256"], "freeze_script_sha256": sha(__file__),
                "served": served, "candidates": {c: d for c, (d, _) in m7.CANDIDATES.items()}, "lambda": lam_final,
                "families": fams,
                "note": "served where the locked promotion rule passed (log loss < K0, slope 0.75-1.25); lowest log loss wins",
                "players": out}
    cm["sha256"] = hashlib.sha256(json.dumps(cm, separators=(",", ":")).encode()).hexdigest()
    m6.FREEZE.write_text(head + f"window.PROSPECT_CUT_MODEL={json.dumps(cm, separators=(',', ':'))};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
