"""Current comps against simple references, on every player they can grade. No rule is chosen here.
    python cp_refs.py --pos WR       (env as for cp_grade.py; writes CP-rows-WR.csv)
    python cp_refs.py --table        (reads the four files)
References: the training classes' position average, three random earlier draftees, and the three nearest on pick."""
import json
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
T90 = {8: 1.895, 9: 1.860, 10: 1.833, 11: 1.812}   # two-sided 90% t by number of classes
REFS = ("avg", "rand", "pick", "old")


def rows_for(pos):
    import st_style as st
    import prospect_comps as pc
    (ps, bio, _, t, _), con = st.load()
    tp = st.m6.population(t, pos).reset_index(drop=True)
    tot = st.pst.career_totals(tp, ps, bio, con)
    styles, y, win = st.style_cache(pos, tot), tp.hit.to_numpy(float), st.bpm.TARGET[pos][1]
    cmb = pd.read_parquet(st.bpm.CACHE / "combine.parquet").dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id")
    tp["height"] = tp.pfr_player_id.map(cmb.ht.map(pc.inches)).fillna(pd.Series(tp.player_id.map(bio.ros_height).to_numpy(float)))
    role, ppg = st.nfl_role(tp, con), tp.best_ppg.fillna(0).to_numpy(float)
    rng, out = np.random.default_rng(7), []
    for mode in ("drafted", "college"):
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
                near = np.abs(tp.log_pick.to_numpy(float)[ref] - tp.log_pick[i])
                sets = {"new": ref[m.nearest(q, limit=False)][None], "old": ref[np.argsort(d, kind="stable")[:3]][None],
                        "pick": ref[np.argsort(near, kind="stable")[:3]][None], "avg": ref[None],
                        "rand": np.array([rng.choice(ref, 3, replace=False) for _ in range(200)])}
                r = {"mode": mode, "class": c, "name": tp.pfr_player_name[i]}
                for k, J in sets.items():
                    r[f"role_{k}"] = np.nanmean(np.abs(role[i] - np.nanmean(role[J], axis=1)))
                    r[f"ppg_{k}"] = np.abs(ppg[i] - ppg[J].mean(1)).mean()
                out.append(r)
    pd.DataFrame(out).round(5).to_csv(f"CP-rows-{pos}.csv", index=False, lineterminator="\n")
    print(pos, len(out))


def table():
    res = {}
    for pos in ("QB", "RB", "WR", "TE"):
        h = pd.read_csv(f"CP-rows-{pos}.csv")
        for mode, g in h.groupby("mode"):
            r = {"players": len(g)}
            for what in ("role", "ppg"):
                b = g[g[f"{what}_new"].notna()]
                r[what] = {"n": len(b), "new": round(b[f"{what}_new"].mean(), 4)}
                for k in REFS:
                    e = b[b[f"{what}_{k}"].notna()]
                    v = (e[f"{what}_{k}"] - e[f"{what}_new"])
                    a = v.groupby(e["class"]).agg(["sum", "size"]).to_numpy(float)
                    # ratio-of-sums estimate with a class-level delta-method error
                    G, mean = len(a), a[:, 0].sum() / a[:, 1].sum()
                    se = np.sqrt(G / (G - 1) * ((a[:, 0] - mean * a[:, 1]) ** 2).sum()) / a[:, 1].sum()
                    r[what][k] = {"n": len(e), "error": round(e[f"{what}_{k}"].mean(), 4), "gain": round(mean, 4),
                                  "lo": round(mean - T90[G] * se, 4), "hi": round(mean + T90[G] * se, 4)}
            b = g[g.role_old.notna()]
            v = (b.role_avg - b.role_old).groupby(b["class"]).agg(["sum", "size"]).to_numpy(float)
            G, mean = len(v), v[:, 0].sum() / v[:, 1].sum()
            se = np.sqrt(G / (G - 1) * ((v[:, 0] - mean * v[:, 1]) ** 2).sum()) / v[:, 1].sum()
            r["old_role_vs_avg"] = {"n": len(b), "gain": round(mean, 4), "lo": round(mean - T90[G] * se, 4), "hi": round(mean + T90[G] * se, 4)}
            res[f"{mode} {pos}"] = r
    with open("CP-refs.json", "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(res, indent=1) + "\n")
    for k, r in res.items():
        for what in ("role", "ppg"):
            print(f"{k:11} {what:4} n={r[what]['n']:3} new={r[what]['new']:.3f} " +
                  "  ".join(f"{q}: {r[what][q]['error']:.3f} gain {r[what][q]['gain']:+.3f} [{r[what][q]['lo']:+.3f},{r[what][q]['hi']:+.3f}]" for q in REFS))


if __name__ == "__main__":
    table() if "--table" in sys.argv else rows_for(sys.argv[sys.argv.index("--pos") + 1])
