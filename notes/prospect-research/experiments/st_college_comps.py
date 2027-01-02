"""Grade the comps college cards use, which have no draft pick: same players, folds and measures as st_style.grade_comps.
Added after the independent review of ledger-st.md found only the draft-pick version had been graded."""
import json
import sys

import numpy as np

import st_style as st


def comp_sets(tp, tot, styles, tr, te, y):
    A = tp[st.bpm.FEATS[tp.pos.iloc[0]]].to_numpy(float)
    pipe = st.bpm.fit_talent(A[tr], y[tr], None)
    Z = pipe[:-1].transform(A) * np.abs(pipe[-1].coef_[0])
    S, ref = styles(tr).transform(tot), np.flatnonzero(tr)
    mz, ms = st.pst.median_distance(Z[ref]), st.pst.median_distance(S[ref])
    out = {}
    for i in np.flatnonzero(te):
        dz, ds = np.linalg.norm(Z[ref] - Z[i], axis=1) / mz, np.linalg.norm(S[ref] - S[i], axis=1) / ms
        out[i] = {"old": ref[np.argsort(dz, kind="stable")[:st.COMP_K]], "new": ref[np.argsort(np.hypot(dz, ds), kind="stable")[:st.COMP_K]]}
    return out


st.comp_sets = comp_sets
(ps, bio, _, t, _), con = st.load()
res = {}
for pos in st.SERVED:
    tp = st.m6.population(t, pos)
    tot = st.pst.career_totals(tp, ps, bio, con)
    _, r = st.grade_comps(tp, tot, st.style_cache(pos, tot), tp.hit.to_numpy(float), st.bpm.TARGET[pos][1], con)
    res[pos] = {k: (v if isinstance(v, (int, list)) else float(v)) for k, v in r.items()}
    print(pos, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in res[pos].items()}, flush=True)
(st.EXP / "ST-college-comps.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
