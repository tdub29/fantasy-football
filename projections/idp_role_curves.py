"""Role-aware candidates for the combined DL, LB and DB order. Research; nothing here is served.

Contract: notes/prospect-research/idp-prospect-charter.md, addendum 2.

    python projections/idp_role_curves.py freeze       # 2024-2026 predictions, written once
    python projections/idp_role_curves.py score        # held-out rows and the combined-order table
    python projections/idp_role_curves.py self-check

C2   edge rushers listed as LB on the DL pick curve, off-ball LBs on a curve fit without them; DB as M0
M1p  M0's pick curve per position plus a role intercept and slope shrunk toward it, one ridge penalty
     chosen by leaving one training class out
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys

import numpy as np
import pandas as pd

import build_idp_prospects as idp

EXP = idp.ROOT / "notes" / "prospect-research" / "experiments"
FREEZE, HELDOUT, RESULT = EXP / "idp-role-prospective-2024-2026.json", EXP / "idp-role-heldout.csv", EXP / "IDP3.json"
ALPHAS = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0)
NEW = ("C2", "M1p")
EARLY = 100      # the draftable range: yuH rosters about 64 defenders
T10 = 1.8125     # one-sided 95% t quantile, 10 degrees of freedom (11 classes)


def c2(tr: pd.DataFrame, te: pd.DataFrame) -> np.ndarray:
    curve = lambda d: np.where(d.role == "RUSH", "DL", d.pos)
    fit = tr[tr.role != "RUSH"]
    return idp.ridge(fit, te.assign(pos=curve(te)), "M0", 0.0)


def m1p(tr: pd.DataFrame, te: pd.DataFrame, alpha: float) -> np.ndarray:
    mid = np.log(tr.pick).mean()
    def cols(d):
        x, out = np.log(d.pick) - mid, []
        for p in idp.POS:
            on = (d.pos == p).to_numpy(float)
            out += [on, on * x]
        for p in idp.POS:
            for r in idp.ROLES[p]:
                on = ((d.pos == p) & (d.role == r)).to_numpy(float)
                out += [on, on * x]
        return np.column_stack(out)
    A, pen = cols(tr), np.r_[np.zeros(2 * len(idp.POS)), np.ones(4 * len(idp.POS))]
    return cols(te) @ np.linalg.solve(A.T @ A + np.diag(alpha * pen + 1e-8), A.T @ np.sqrt(tr.y3.clip(lower=0)))


def m1p_alpha(tr: pd.DataFrame) -> float:
    err = {a: 0.0 for a in ALPHAS}
    for c in sorted(set(tr.season)):
        a_, b_ = tr[tr.season != c], tr[tr.season == c]
        for a in ALPHAS:
            err[a] += float(((m1p(a_, b_, a) - np.sqrt(b_.y3.clip(lower=0))) ** 2).sum())
    return min(err, key=err.get)


def predict(tr: pd.DataFrame, te: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    a = m1p_alpha(tr)
    return te.assign(C2=c2(tr, te), M1p=m1p(tr, te, a)), a


def freeze() -> None:
    if FREEZE.exists():
        raise SystemExit(f"{FREEZE.name} exists; a freeze is written once")
    d = pd.read_csv(idp.INPUTS)
    te, a = predict(d[d.season <= idp.LAST_MATURE], d[d.season > idp.LAST_MATURE])
    rows = json.loads(te[["season", "pick", "name", "gsis_id", "pos", "role", *NEW]].round(5).to_json(orient="records"))
    body = json.dumps(rows, separators=(",", ":"))
    FREEZE.write_text(json.dumps({"frozen": dt.date.today().isoformat(), "served": "none", "alpha_M1p": a,
                                  "target": "sqrt of yuH points in NFL seasons 1-3", "other_models": "idp-prospective-2024-2026.json",
                                  "rows_sha256": hashlib.sha256(body.encode()).hexdigest(), "rows": rows}, indent=0) + "\n",
                      encoding="utf-8", newline="\n")
    print(f"{FREEZE.name}: {len(rows)} rows, M1p penalty {a}")


def gain(h: pd.DataFrame, new: str, old: str) -> dict:
    f = lambda m: np.array([idp.spear(g[m], g.y3) for _, g in h.groupby("season")])
    d = f(new) - f(old)
    half = T10 * d.std(ddof=1) / len(d) ** .5
    err = lambda m: float(((h[m] - np.sqrt(h.y3)) ** 2).mean())
    return {"rho_new": f(new).mean(), "rho_old": f(old).mean(), "gain": d.mean(), "lo": d.mean() - half, "hi": d.mean() + half,
            "won": int((d > 0).sum()), "late": d[-6:].mean(), "mse_new": err(new), "mse_old": err(old)}


def score() -> None:
    d = pd.read_csv(idp.INPUTS)
    d = d[d.season <= idp.LAST_MATURE]
    rows, alphas = [], {}
    for c in idp.TEST:
        te, alphas[c] = predict(d[d.season <= c - idp.WINDOW], d[d.season == c])
        rows.append(te[["season", "pick", *NEW]])
    old = pd.read_csv(idp.HELDOUT)
    h = old.merge(pd.concat(rows).round(5), on=["season", "pick"], validate="1:1")
    assert len(h) == len(old)
    h[["season", "pick", "name", "pos", "role", "y3", *NEW]].to_csv(HELDOUT, index=False, lineterminator="\n")
    res = {"run": dt.date.today().isoformat(), "alpha_M1p": alphas, "order": {}, "residual": {}}
    for label, g in (("picks 1-100", h[h.pick <= EARLY]), ("picks 1-64", h[h.pick <= 64]), ("all picks", h)):
        res["order"][label] = {f"{m} vs M0": gain(g, m, "M0") for m in ("M1", "M2", "M3", *NEW)}
    top = h[h.pick <= EARLY]
    for (p, r), g in top.groupby(["pos", "role"]):
        per = lambda m: (np.sqrt(g.y3) - g[m]).groupby(g.season).mean()
        res["residual"][r] = {"pos": p, "n": len(g), "mean_y3": g.y3.mean(), **{m: per(m).mean() for m in ("M0", "M1", *NEW)}}
    rnd = lambda o: {k: rnd(v) for k, v in o.items()} if isinstance(o, dict) else round(o, 4) if isinstance(o, float) else o
    RESULT.write_text(json.dumps(rnd(res), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(RESULT.read_text(encoding="utf-8"))


def self_check() -> None:
    d = pd.read_csv(idp.INPUTS)
    tr, te = d[d.season <= 2015], d[d.season == 2018]
    m0 = idp.ridge(tr, te, "M0", 0.0)
    assert np.allclose(m1p(tr, te, 1e9), m0, atol=1e-3), "a full penalty is M0"
    assert np.allclose(m1p(tr, te, 1e-6), idp.ridge(tr, te, "M1", 0.0), atol=.05), "no penalty is M1"
    same = te.pos.to_numpy() != "LB"
    assert np.allclose(c2(tr, te)[same], m0[same]), "C2 moves linebackers only"
    print("self-check ok")


if __name__ == "__main__":
    {"freeze": freeze, "score": score, "self-check": self_check}[sys.argv[1]]()
