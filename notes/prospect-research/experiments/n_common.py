"""Shared loading and scoring for the N experiments (ledger-n.md). Rows are M4-oof.csv's population A players, so K0 and
M7 are compared on identical rows. Reads nflverse parquet copies from N_DATA (default projections/nflverse-cache); never
fetches. --smoke hands every player another player's outcomes, so code can be tested without seeing a result."""
import hashlib
import json
import os
import pathlib
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
EXP = pathlib.Path(__file__).resolve().parent
ROOT = EXP.parents[2]
sys.path.insert(0, str(ROOT / "projections"))
import build_prospect_model as bpm  # noqa: E402
import prospect_experiments as pe  # noqa: E402

DATA = pathlib.Path(os.environ.get("N_DATA") or ROOT / "projections" / "nflverse-cache")
SMOKE = "--smoke" in sys.argv
M7 = {"QB": "F2", "RB": "F2", "WR": "F3", "TE": "F1"}   # served variant per position (ledger-m7.md)


def seasons():
    """Every 8+ game player-season 2008-2025: PPR ppg, position listed that season (spos), interceptions."""
    yrs = range(2008, 2026)
    st = pd.concat([pd.read_parquet(DATA / f"stats_player_reg_{y}.parquet") for y in yrs], ignore_index=True)
    ro = pd.concat([pd.read_parquet(DATA / f"roster_{y}.parquet", columns=["gsis_id", "season", "position"]) for y in yrs])
    sp = ro.dropna().drop_duplicates(["gsis_id", "season"]).set_index(["gsis_id", "season"])["position"]
    s = bpm.nfl_outcomes(st, sp)
    s["ints"] = st.loc[s.index, "passing_interceptions"].fillna(0)
    assert not s.duplicated(["player_id", "season"]).any()
    return s


def population(pos):
    """M4-oof.csv rows at the served hit line, with M7-oof.csv's forward predictions where scored."""
    a = pd.read_csv(EXP / "M4-oof.csv")
    a = a[(a.pos == pos) & (a.cut == bpm.TARGET[pos][0])]
    tp = a.drop(columns=["fwd_M4", "fwd_PICK", "loco_M4", "loco_PICK"]).reset_index(drop=True)
    m = pd.read_csv(EXP / "M7-oof.csv")
    m = m[m.pos == pos].set_index("gsis_id")
    tp["fwd_M7"] = tp.gsis_id.map(m[f"p_{M7[pos]}"])
    k = tp.fwd_M7.notna()
    assert k.sum() == len(m) and (tp.y[k].to_numpy() == m.y.reindex(tp.gsis_id[k]).to_numpy()).all()
    tp["draft_year"], tp["log_pick"] = tp["class"], np.log(tp.pick.astype(float))
    return tp


def player_seasons(tp, s, pos, years):
    """(player row i, year k, season, ppg, games, rank against that season's players listed at pos)."""
    gid = tp.gsis_id.sample(frac=1, random_state=1).to_numpy() if SMOKE else tp.gsis_id.to_numpy()
    m = pd.DataFrame({"i": np.arange(len(tp)), "player_id": gid, "dy": tp.draft_year}).merge(s, on="player_id")
    m["k"] = m.season - m.dy + 1
    m = m[m.k.between(1, years)].copy()
    pools = {y: np.sort(g.ppg.to_numpy()) for y, g in s[s.spos == pos].groupby("season")}
    m["rank"] = [1 + len(pools[y]) - np.searchsorted(pools[y], v, side="right") for y, v in zip(m.season, m.ppg)]
    return m


def label(tp, m, cut):
    """Any top-`cut` season in window, and best ppg; asserted against M4-oof.csv at its own cut."""
    g = m.groupby("i")
    tp["hit"] = (g["rank"].min().reindex(range(len(tp))) <= cut).astype(float).to_numpy()
    tp["best_ppg"] = g.ppg.max().reindex(range(len(tp))).fillna(0).to_numpy()
    if not SMOKE and cut == bpm.TARGET[tp.pos.iloc[0]][0]:
        bad = tp[tp.hit != tp.y]
        assert bad.empty, f"labels differ from M4-oof.csv: {bad[['name', 'class']].values.tolist()}"
    return tp


def loo(g, gain):
    """Mean gain per player with each draft class left out: the lowest value and the class removed."""
    r = {int(c): float(gain[g != c].mean()) for c in np.unique(g)}
    c = min(r, key=r.get)
    return {"without_class": c, "gain": r[c]}


def nll(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def sha(p, text=False):
    b = p.read_bytes()
    return hashlib.sha256(b.replace(b"\r\n", b"\n") if text else b).hexdigest()


def finish(rid, res, rows):
    if SMOKE:
        print(rid, "smoke run ok (outcomes shuffled, nothing written)")
        return
    rec = {"id": rid, "ledger": "ledger-n.md", "status": "exploratory: classes seen many times", "git_head": pe.git_head(),
           "script_sha256": {f: sha(EXP / f, True) for f in (pathlib.Path(sys.argv[0]).name, "n_common.py")},
           "inputs_sha256": {p.name: sha(p) for q in ("stats_player_reg_*", "roster_20*") for p in sorted(DATA.glob(q))},
           "results": res}
    rows.to_csv(EXP / f"{rid}-oof.csv", index=False, float_format="%.17g", lineterminator="\n")
    (EXP / f"{rid}.json").write_text(json.dumps(rec, indent=1, default=float), encoding="utf-8")
    print(json.dumps(res, indent=1, default=float))
