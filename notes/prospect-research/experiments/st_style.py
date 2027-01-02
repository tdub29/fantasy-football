"""ST: do play-style groups improve the served prospect projections (M7), and do they make comps more alike?
Locked in ledger-st.md before any score was read.

    python st_style.py --pos WR        # scores one position, writes ST-<pos>.json and ST-<pos>-oof.csv
    python st_style.py --merge         # joins the four into ST.json, ST-oof.csv and ST-comps.csv
STYLE_CACHE=<file.pkl> reuses one prepare() result between positions; PROSPECT_DB names the store.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import pickle
import sqlite3
import sys

import numpy as np
import pandas as pd

EXP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(EXP))
import m7_diagnose_fix as m7  # noqa: E402
from m6c_offset_ridge import irls_off  # noqa: E402

bpm, pe, m6 = m7.bpm, m7.pe, m7.m6
import prospect_styles as pst  # noqa: E402

SERVED = {"QB": "F2", "RB": "F2", "WR": "F3", "TE": "F1"}
COMP_K = 3


def load():
    bpm.SOURCE = "db"
    cache = os.environ.get("STYLE_CACHE")
    if cache and pathlib.Path(cache).exists():
        r = pickle.load(open(cache, "rb"))
    else:
        r = bpm.prepare(say=lambda *a: None)
        if cache:
            pickle.dump(r, open(cache, "wb"))
    return r, sqlite3.connect(os.environ["PROSPECT_DB"])


def style_cache(pos, tot):
    """One style fit per training mask; the same folds are used by every candidate."""
    memo = {}

    def get(tr):
        key = tr.tobytes()
        if key not in memo:
            memo[key] = pst.StyleModel(pos).fit(tot[tr])
        return memo[key]
    return get


def candidates(tp, y, tot, styles):
    pos = tp.pos.iloc[0]
    served = m7.CANDIDATES[SERVED[pos]][1](tp, y)
    ts = m7.feats_ts(tp, y, False)

    def member(tr, te):
        P = styles(tr).proba(tot)
        mu = P[tr].mean(0)
        return P[tr] - mu, P[te] - mu

    def s1(tr, te):
        (a, b), (c, d) = served(tr, te), member(tr, te)
        return np.hstack([a, c]), np.hstack([b, d])

    def s2(tr, te):
        (a, b), (c, d), (e, f) = s1(tr, te), member(tr, te), ts(tr, te)
        return np.hstack([a, c * e[:, :1]]), np.hstack([b, d * f[:, :1]])

    def s3(tr, te):
        a, b = served(tr, te)
        Z = styles(tr).transform(tot)
        Z = Z - Z[tr].mean(0)
        pc = Z @ np.linalg.svd(Z[tr], full_matrices=False)[2][:2].T
        pc = pc / pc[tr].std(0)
        return np.hstack([a, pc[tr]]), np.hstack([b, pc[te]])
    return {"M7": served, "S1": s1, "S2": s2, "S3": s3}


def predictor(tp, y, win, feats, log):
    """m7.offset_predictor with the leave-one-class-out scheme allowed as well as the forward one."""
    g, lp = tp.draft_year.to_numpy(int), tp.log_pick.to_numpy(float)

    def fit_pred(tr, te, lams):
        k0 = bpm.fit_baseline(lp[tr, None], y[tr], None)
        off = [bpm.logit(k0.predict_proba(lp[m, None])[:, 1]) for m in (tr, te)]
        Xtr, Xte = (np.column_stack([np.ones(len(X)), X]) for X in feats(tr, te))
        return {l: m7.sig(Xte @ irls_off(Xtr, y[tr], off[0], l) + off[1]) for l in lams}

    def predict(scheme, c, te):
        tr = pe.fold_mask(g, scheme, c, win)
        assert not (tr & te).any() and (scheme != "fwd" or g[tr].max(initial=-1) <= c - win)
        if y[tr].sum() < 3:
            return np.full(te.sum(), np.nan)
        tot = dict.fromkeys(m7.LAMBDAS, 0.0)
        for c2 in np.unique(g[tr]):
            itr, ite = tr & (g != c2), tr & (g == c2)
            if y[itr].sum() < 3:
                continue
            for l, p in fit_pred(itr, ite, m7.LAMBDAS).items():
                tot[l] += bpm.ll(y[ite], p) * ite.sum()
        lam = min(m7.LAMBDAS, key=lambda l: (tot[l], -l))
        log.append((scheme, int(c), lam))
        return fit_pred(tr, te, [lam])[lam]
    return predict


def nfl_role(tp, con):
    """What kind of player he was in the NFL, first three seasons. Used only to grade comps."""
    s = pd.read_sql_query("SELECT player_id, season, games, attempts, carries, rushing_yards, receptions, receiving_yards "
                          "FROM nfl_player_season WHERE season_type='REG'", con)
    f = tp[["gsis_id", "draft_year"]].merge(s, left_on="gsis_id", right_on="player_id")
    f = f[(f.season >= f.draft_year) & (f.season <= f.draft_year + 2)]
    a = f.groupby("gsis_id").sum(numeric_only=True).reindex(tp.gsis_id)
    pos = tp.pos.iloc[0]
    touches = a.carries + a.receptions
    v, ok = {"QB": (a.rushing_yards / a.games, a.attempts >= 100), "RB": (a.receptions / touches, touches >= 50),
             "WR": (a.receiving_yards / a.receptions, a.receptions >= 20),
             "TE": (a.receiving_yards / a.receptions, a.receptions >= 20)}[pos]
    return v.where(ok).to_numpy(float)


def comp_sets(tp, tot, styles, tr, te, y):
    """Three comps per test player, today's rule and the style-aware rule, from the same training rows."""
    cols = bpm.FEATS[tp.pos.iloc[0]]
    A = tp[cols + ["log_pick"]].to_numpy(float)
    pipe = bpm.fit_full(A[tr], y[tr], None)
    Z = pipe[:-1].transform(A) * np.abs(pipe[-1].coef_[0])
    S = styles(tr).transform(tot)
    ref = np.flatnonzero(tr)
    mz, ms = pst.median_distance(Z[ref]), pst.median_distance(S[ref])
    out = {}
    for i in np.flatnonzero(te):
        dz, ds = np.linalg.norm(Z[ref] - Z[i], axis=1) / mz, np.linalg.norm(S[ref] - S[i], axis=1) / ms
        out[i] = {"old": ref[np.argsort(dz, kind="stable")[:COMP_K]],
                  "new": ref[np.argsort(np.hypot(dz, ds), kind="stable")[:COMP_K]]}
    return out


def grade_comps(tp, tot, styles, y, win, con):
    g, role = tp.draft_year.to_numpy(int), nfl_role(tp, con)
    ppg = tp.best_ppg.fillna(0).to_numpy(float)
    rows = []
    for c, tr, te in m7.fwd_folds(tp, win):
        P = styles(tr).proba(tot)
        for i, s in comp_sets(tp, tot, styles, tr, te, y).items():
            r = {"class": c, "gsis_id": tp.gsis_id[i], "name": tp.pfr_player_name[i], "pick": int(tp.pick[i]),
                 "kept": len(set(s["old"]) & set(s["new"]))}
            for k, idx in s.items():
                rr = role[idx]
                r[f"role_{k}"] = abs(role[i] - np.nanmean(rr)) if np.isfinite(rr).any() and np.isfinite(role[i]) else np.nan
                r[f"ppg_{k}"] = abs(ppg[i] - ppg[idx].mean())
                r[f"same_{k}"] = float((P[idx].argmax(1) == P[i].argmax()).mean())
                r[f"comps_{k}"] = "; ".join(f"{tp.pfr_player_name[j]} {g[j]}" for j in idx)
            rows.append(r)
    d = pd.DataFrame(rows)
    both = d[d.role_old.notna() & d.role_new.notna()]
    gain = (both.role_old - both.role_new).groupby(both["class"]).agg(["sum", "size"]).to_numpy(float)
    idx = np.random.default_rng(7).integers(0, len(gain), (4000, len(gain)))
    b = gain[idx, 0].sum(1) / gain[idx, 1].sum(1)
    return d, {"players": len(d), "role_n": len(both), "role_mae_old": both.role_old.mean(), "role_mae_new": both.role_new.mean(),
               "role_gain_p": float((b > 0).mean()), "role_gain_90": [float(np.percentile(b, 5)), float(np.percentile(b, 95))],
               "ppg_mae_old": d.ppg_old.mean(), "ppg_mae_new": d.ppg_new.mean(),
               "same_group_old": d.same_old.mean(), "same_group_new": d.same_new.mean(), "mean_comps_kept_of_3": d.kept.mean()}


def run(pos):
    (ps, bio, _, t, _), con = load()
    win = bpm.TARGET[pos][1]
    tp = m6.population(t, pos)
    y, g = tp.hit.to_numpy(float), tp.draft_year.to_numpy(int)
    tot = pst.career_totals(tp, ps, bio, con)
    styles = style_cache(pos, tot)
    ref = pd.read_csv(EXP / "M7-oof.csv")
    ref = ref[ref.pos == pos].set_index("gsis_id").reindex(tp.gsis_id)
    k = ref.y.notna().to_numpy()
    assert (ref.y.to_numpy()[k] == y[k]).all(), "labels differ from M7-oof.csv"
    logs, p, loco = {}, {}, {}
    for cid, f in candidates(tp, y, tot, styles).items():
        logs[cid] = []
        pr = predictor(tp, y, win, f, logs[cid])
        p[cid] = np.where(k, pe.oof(tp, pr, "fwd"), np.nan)
        loco[cid] = pe.oof(tp, pr, "loco")
        print(pos, cid, "scored", flush=True)
    repro = float(np.nanmax(np.abs(p["M7"][k] - ref[f"p_{SERVED[pos]}"].to_numpy(float)[k])))
    k0 = np.where(k, ref.p_K0.to_numpy(float), np.nan)
    res = {"n": int(k.sum()), "hits": int(y[k].sum()), "served": SERVED[pos], "m7_max_abs_diff_from_M7_oof": repro,
           "groups_by_fold": {int(c): styles(tr).k_ for c, tr, _ in m7.fwd_folds(tp, win)}, "lambda": logs, "candidates": {}}
    for cid in ("S1", "S2", "S3"):
        s, l = pe.score(tp, p["M7"], p[cid], "fwd"), pe.score(tp, loco["M7"], loco[cid], "loco")
        r20 = s["regime_2020"]
        gates = {"gain_in_90pct_of_resamples": s["boot"]["p"] >= 0.90, "slope": 0.75 <= s["cand"]["slope"] <= 1.25,
                 "no_worse_2020_on": r20["cand"] <= r20["base"], "no_worse_loco": l["gain"] >= 0}
        res["candidates"][cid] = {"fwd": s, "loco": {"gain": l["gain"], "boot": l["boot"], "n": l["n"]},
                                  "vs_K0": pe.score(tp, k0, p[cid], "fwd")["boot"], "gates": gates, "pass": all(gates.values())}
    comps, res["comps"] = grade_comps(tp, tot, styles, y, win, con)
    comps.to_csv(EXP / f"ST-{pos}-comps.csv", index=False, float_format="%.6g", lineterminator="\n")
    d = pd.DataFrame({"pos": pos, "class": g, "gsis_id": tp.gsis_id, "name": tp.pfr_player_name, "pick": tp.pick.astype(int), "y": y,
                      "p_K0": k0, **{f"p_{c}": v for c, v in p.items()}})[k]
    d.to_csv(EXP / f"ST-{pos}-oof.csv", index=False, float_format="%.17g", lineterminator="\n")
    (EXP / f"ST-{pos}.json").write_text(json.dumps(res, indent=1, default=lambda v: v.item()), encoding="utf-8")
    show(pos, res)


def show(pos, r):
    print(f"{pos} n={r['n']} hits={r['hits']} served {r['served']} repro {r['m7_max_abs_diff_from_M7_oof']:.1e} groups {r['groups_by_fold']}")
    for c, v in r["candidates"].items():
        f = v["fwd"]
        print(f"  {c}: log loss {f['base']['logloss']:.4f} to {f['cand']['logloss']:.4f} gain {f['gain']:+.4f} "
              f"[{f['boot']['lo']:+.4f}, {f['boot']['hi']:+.4f}] win {f['boot']['p']:.0%} slope {f['cand']['slope']:.2f} "
              f"2020+ {f['regime_2020']['base']:.4f} to {f['regime_2020']['cand']:.4f} loco {v['loco']['gain']:+.4f} pass {v['pass']}")
    print("  comps", {a: (round(b, 3) if isinstance(b, float) else b) for a, b in r["comps"].items()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", choices=list(SERVED))
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    if a.pos:
        run(a.pos)
    if a.merge:
        out = {q: json.loads((EXP / f"ST-{q}.json").read_text(encoding="utf-8")) for q in SERVED}
        (EXP / "ST.json").write_text(json.dumps({"id": "ST", "ledger": "ledger-st.md", "git_head": pe.git_head(), "results": out},
                                                indent=1), encoding="utf-8")
        for kind in ("oof", "comps"):
            pd.concat([pd.read_csv(EXP / f"ST-{q}-{kind}.csv").assign(pos=q) for q in SERVED]).to_csv(
                EXP / f"ST-{kind}.csv", index=False, lineterminator="\n")
        for q, r in out.items():
            show(q, r)
