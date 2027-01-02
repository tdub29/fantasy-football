"""Grade the build-first comps against the live rule. Locked in ledger-comps.md.
    python cp_grade.py --pos WR    (STYLE_CACHE, PROSPECT_DB and NFLVERSE_CACHE as for st_style.py)"""
import json
import sys
import warnings

import numpy as np
import pandas as pd

import st_style as st
import prospect_comps as pc

warnings.filterwarnings("ignore")
pos = sys.argv[sys.argv.index("--pos") + 1]
(ps, bio, _, t, _), con = st.load()
tp = st.m6.population(t, pos).reset_index(drop=True)
tot = st.pst.career_totals(tp, ps, bio, con)
styles, y, win = st.style_cache(pos, tot), tp.hit.to_numpy(float), st.bpm.TARGET[pos][1]
cmb = pd.read_parquet(st.bpm.CACHE / "combine.parquet").dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id")
tp["height"] = tp.pfr_player_id.map(cmb.ht.map(pc.inches)).fillna(pd.Series(tp.player_id.map(bio.ros_height).to_numpy(float)))
print(pos, len(tp), tp[["height", "weight", "forty", "draft_age"]].describe().loc[["count", "mean", "min", "max"]].round(1).to_string())
role, ppg, g = st.nfl_role(tp, con), tp.best_ppg.fillna(0).to_numpy(float), tp.draft_year.to_numpy(int)
H, W = tp.height.to_numpy(float), tp.weight.to_numpy(float)
res = {}
for mode in ("drafted", "college"):
    rows = []
    for c, tr, te in st.m7.fwd_folds(tp, win):
        cols = st.bpm.FEATS[pos] + (["log_pick"] if mode == "drafted" else [])
        X = tp.copy()
        if mode == "college" and "speed_score" in X:
            X.loc[te, "speed_score"] = np.nan   # built from the 40, which a college player has not run
        A = X[cols].to_numpy(float)
        pipe = (st.bpm.fit_full if mode == "drafted" else st.bpm.fit_talent)(A[tr], y[tr], None)
        Zo = pipe[:-1].transform(A) * np.abs(pipe[-1].coef_[0])
        sm, ref = styles(tr), np.flatnonzero(tr)
        S = sm.transform(tot)
        mz, ms = st.pst.median_distance(Zo[ref]), st.pst.median_distance(S[ref])
        B = X[st.bpm.FEATS[pos]].to_numpy(float)
        tal = st.bpm.logit(st.bpm.fit_talent(B[tr], y[tr], None).predict_proba(B)[:, 1])
        F = pc.traits(pos, tp, tot, sm, tal, tp.log_pick)
        m = pc.Comps(pos, F.iloc[ref])
        for i in np.flatnonzero(te):
            d = np.linalg.norm(Zo[ref] - Zo[i], axis=1) / mz
            if not (mode == "college" and pos == "TE"):
                d = np.hypot(d, np.linalg.norm(S[ref] - S[i], axis=1) / ms)
            q = F.iloc[i].copy()
            if mode == "college":
                q[["log_pick", "forty"]] = np.nan
            s = {"live": ref[np.argsort(d, kind="stable")[:3]], "new": ref[m.nearest(q, limit=False)]}
            r = {"class": c, "name": tp.pfr_player_name[i]}
            for k, j in s.items():
                r[f"role_{k}"] = abs(role[i] - np.nanmean(role[j])) if np.isfinite(role[i]) and np.isfinite(role[j]).any() else np.nan
                r[f"ppg_{k}"], r[f"ht_{k}"], r[f"wt_{k}"] = abs(ppg[i] - ppg[j].mean()), np.nanmean(abs(H[j] - H[i])), np.nanmean(abs(W[j] - W[i]))
                r[f"pick_{k}"] = np.abs(tp.log_pick[j] - tp.log_pick[i]).mean()
            rows.append(r)
    d = pd.DataFrame(rows)
    b = d[d.role_live.notna() & d.role_new.notna()]
    a = (b.role_live - b.role_new).groupby(b["class"]).agg(["sum", "size"]).to_numpy(float)
    ix = np.random.default_rng(7).integers(0, len(a), (4000, len(a)))
    w = a[ix, 0].sum(1) / a[ix, 1].sum(1)
    res[mode] = {"players": len(d), "role_n": len(b), "role_win": round(float((w > 0).mean()), 3),
                 **{f"{k}_{v}": round(float((b if k == "role" else d)[f"{k}_{v}"].mean()), 3) for k in ("role", "ppg", "ht", "wt", "pick") for v in ("live", "new")}}
    print(mode, res[mode], flush=True)
(st.EXP / f"CP-{pos}.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
