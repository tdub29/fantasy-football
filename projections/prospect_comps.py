"""Nearest past draftees by build, speed, role, production and draft slot. Changes no chance or score.

Every trait is in standard deviations of the drafted players at the position and carries a fixed weight inside its
group. Build, role and merit (talent, age, slot) each count a third, whichever traits a player is missing.
Weights were set by what a scout would call a mismatch and locked before grading (ledger-comps.md); none is fit
to an outcome.
"""
import numpy as np
import pandas as pd

import prospect_styles as pst

BUILD = {"QB": {"height": 1.0, "weight": 1.0, "forty": 0.6}, "RB": {"height": 0.7, "weight": 1.3, "forty": 1.0},
         "WR": {"height": 1.0, "weight": 1.3, "forty": 1.0}, "TE": {"height": 0.8, "weight": 1.2, "forty": 1.0}}
ROLE = {"QB": {"run_share": 1.0, "rush_ypg": 1.0, "yds_per_comp": 0.6, "comp_pct": 0.6, "pass_att_pg": 0.5},
        "RB": {"carries_pg": 0.6, "rec_share_touches": 1.0, "yds_per_carry": 0.5, "explosive_rate": 0.8},
        "WR": {"yds_per_rec": 1.0, "team_yds_share": 0.7, "td_per_rec": 0.4, "carry_share_touches": 0.7},
        "TE": {"yds_per_rec": 0.8, "team_yds_share": 1.0, "td_per_rec": 0.4}}
MERIT = {"talent": 1.2, "age": 0.5, "log_pick": 1.5}
MISSING = 1.0        # squared gap charged when a trait is unknown on either side; two random players average 2
SHOW = 3


def inches(ht) -> float:
    """Combine heights read '6-2'."""
    f, _, i = str(ht).partition("-")
    return 12.0 * int(f) + float(i) if f.isdigit() and i else np.nan


def traits(pos, subj: pd.DataFrame, tot: pd.DataFrame, style, talent, log_pick) -> pd.DataFrame:
    """One row per player. subj needs height (inches), weight, forty and draft_age; talent is a log-odds."""
    f = pd.DataFrame(style.values(tot), columns=pst.inputs(pos), index=range(len(subj)))[list(ROLE[pos])]
    for c in ("height", "weight", "forty"):
        f[c] = subj[c].to_numpy(float)
    return f.assign(age=subj.draft_age.to_numpy(float), talent=np.asarray(talent, float), log_pick=np.asarray(log_pick, float))


class Comps:
    def __init__(self, pos, ref: pd.DataFrame):
        groups = (BUILD[pos], ROLE[pos], MERIT)
        self.cols = [c for g in groups for c in g]
        self.weight = np.array([w for g in groups for w in g.values()])
        self.group = np.repeat(range(3), [len(g) for g in groups])
        V = ref[self.cols].to_numpy(float)
        self.mu, sd = np.nanmean(V, 0), np.nanstd(V, 0)
        self.sd = np.where(sd > 0, sd, 1.0)
        self.Z = (V - self.mu) / self.sd
        D = np.array([self.distance(z) for z in self.Z])
        np.fill_diagonal(D, np.inf)
        self.cutoff = float(np.quantile(np.sort(D, 1)[:, SHOW - 1], 0.90))

    def distance(self, z) -> np.ndarray:
        """Weighted mean squared gap. A trait the player himself lacks is left out for everyone."""
        have = np.isfinite(z)
        gap = np.square(self.Z[:, have] - z[have])
        w, g = self.weight[have], self.group[have]
        w = w / np.bincount(g, w, 3)[g]
        return np.where(np.isfinite(gap), gap, MISSING) @ w / w.sum()

    def nearest(self, row, skip=None, limit=True) -> list[int]:
        """Reference rows, nearest first. With limit, rows past the cutoff (looser than nine in ten draftees'
        third comp) are dropped, so an unusual player shows fewer comps or none."""
        d = self.distance((row[self.cols].to_numpy(float) - self.mu) / self.sd)
        if skip is not None:
            d[skip] = np.inf
        o = np.argsort(d, kind="stable")[:SHOW]
        return [int(i) for i in o if np.isfinite(d[i]) and (not limit or d[i] <= self.cutoff)]


def self_check():
    assert inches("6-2") == 74 and np.isnan(inches(None))
    rng = np.random.default_rng(0)
    cols = [*BUILD["QB"], *ROLE["QB"], *MERIT]
    ref = pd.DataFrame(rng.normal(size=(60, len(cols))), columns=cols)
    ref.loc[3, "forty"] = np.nan
    m = Comps("QB", ref)
    assert m.nearest(ref.iloc[5])[0] == 5 and 5 not in m.nearest(ref.iloc[5], skip=5)
    far = ref.iloc[5].copy()
    far["height"] = 9.0
    assert m.nearest(far) == [] and len(m.nearest(far, limit=False)) == 3
    print("self-check ok")


if __name__ == "__main__":
    self_check()
