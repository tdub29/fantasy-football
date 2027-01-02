"""Play-style profiles from pre-draft college use, production and size.

Each position gets a small Gaussian mixture on its own style inputs. A player carries a probability for every
group, so a hybrid shows as a mix. Nothing here reads a draft pick, an NFL stat or an outcome. Every mean,
scale and group is learned from the rows passed to fit(), so a backtest fits them inside each training fold.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture

# name: (numerator, denominator, prior weight in denominator units). A rate on few plays is pulled toward the
# training mean by the prior weight, so a thin career lands between groups instead of inside a wrong one.
RATES = {
    "QB": {"run_share": ("rush_att", "plays_qb", 100), "rush_ypg": ("rush_yds", "games", 4),
           "yds_per_comp": ("pass_yds", "pass_comp", 60), "comp_pct": ("pass_comp", "pass_att", 100),
           "pass_att_pg": ("pass_att", "games", 4)},
    "RB": {"carries_pg": ("rush_att", "games", 4), "rec_share_touches": ("rec", "touches", 40),
           "yds_per_carry": ("rush_yds", "rush_att", 60),
           "explosive_rate": ("explosive", "opps", 60)},
    "WR": {"yds_per_rec": ("rec_yds", "rec", 20), "team_yds_share": ("rec_yds", "t_rec_yds", 1500),
           "td_per_rec": ("rec_td", "rec", 30), "carry_share_touches": ("rush_att", "touches", 30)},
    "TE": {"yds_per_rec": ("rec_yds", "rec", 20), "team_yds_share": ("rec_yds", "t_rec_yds", 1500),
           "td_per_rec": ("rec_td", "rec", 30)},
}
SIZE = {"QB": ["weight"], "RB": ["weight"], "WR": ["weight", "height"], "TE": ["weight", "height"]}
# Plays below which a profile is marked limited: passes for a QB, touches for a back, catches for a receiver.
MIN_PLAYS = {"QB": ("pass_att", 250), "RB": ("touches", 100), "WR": ("rec", 40), "TE": ("rec", 25)}
GROUPS = (2, 3, 4)       # candidate group counts; BIC on the training rows picks one
MIN_MASS = 0.05          # a group holding under 5% of the training players is not kept
HYBRID = 0.70            # top group below this probability reads as a hybrid


def inputs(pos: str) -> list[str]:
    return list(RATES[pos]) + SIZE[pos]


def career_totals(subj: pd.DataFrame, ps: pd.DataFrame, bio: pd.DataFrame, con) -> pd.DataFrame:
    """College career counts through each player's cutoff season, one row per sid, plus size."""
    num = ["games", "rush_att", "rush_yds", "rush_td", "rec", "rec_yds", "rec_td", "pass_att", "pass_comp",
           "pass_yds", "t_rec_yds"]
    f = subj[["sid", "player_id", "cutoff"]].merge(ps[["player_id", "season"] + num], on="player_id")
    f = f[f.season <= f.cutoff]
    u = pd.read_sql_query("SELECT season, player_id, opportunities AS opps, explosive_plays AS explosive "
                          "FROM cfb_usage WHERE player_id IS NOT NULL", con)
    u["player_id"] = pd.to_numeric(u.player_id, errors="coerce").astype("Int64")
    u = u.groupby(["season", "player_id"], as_index=False)[["opps", "explosive"]].sum()
    f = f.merge(u, on=["season", "player_id"], how="left")
    out = f.groupby("sid")[num + ["opps", "explosive"]].sum().reindex(subj.sid)
    out["touches"] = out.rush_att + out.rec
    out["plays_qb"] = out.rush_att + out.pass_att
    out["weight"] = subj.set_index("sid").weight
    out["height"] = subj.player_id.map(bio.ros_height).to_numpy(float)
    return out


class StyleModel:
    """Fold-local style groups for one position."""

    def __init__(self, pos: str, seed: int = 7):
        self.pos, self.seed = pos, seed

    def fit(self, tot: pd.DataFrame):
        self.mean_ = {}
        for c, (a, b, _) in RATES[self.pos].items():
            self.mean_[c] = float(tot[a].sum() / max(tot[b].sum(), 1e-9))
        for c in SIZE[self.pos]:
            self.mean_[c] = float(np.nanmean(tot[c].to_numpy(float)))
        V = self.values(tot)
        self.lo_, self.hi_ = np.percentile(V, [2, 98], axis=0)
        W = np.clip(V, self.lo_, self.hi_)
        self.mu_, sd = W.mean(0), W.std(0)
        self.sd_ = np.where(sd > 0, sd, 1.0)
        Z = self.transform(tot)
        fits = {k: GaussianMixture(k, covariance_type="diag", reg_covar=0.15, n_init=3,
                                   random_state=self.seed).fit(Z) for k in (1,) + GROUPS}
        self.bic_ = {k: float(m.bic(Z)) for k, m in fits.items()}
        ok = [k for k in GROUPS if fits[k].predict_proba(Z).mean(0).min() >= MIN_MASS] or [GROUPS[0]]
        self.k_ = min(ok, key=lambda k: self.bic_[k])
        self.gm_ = fits[self.k_]
        # Stable order for reading: by the position's first input, not by the random start.
        self.order_ = np.argsort(self.gm_.means_[:, 0])
        return self

    def values(self, tot: pd.DataFrame) -> np.ndarray:
        cols = []
        for c, (a, b, k) in RATES[self.pos].items():
            n, d = tot[a].fillna(0).to_numpy(float), tot[b].fillna(0).to_numpy(float)
            cols.append((n + k * self.mean_[c]) / (d + k))
        for c in SIZE[self.pos]:
            cols.append(tot[c].fillna(self.mean_[c]).to_numpy(float))
        return np.column_stack(cols)

    def transform(self, tot: pd.DataFrame) -> np.ndarray:
        """Standardized style inputs; clipped so one extreme career cannot own a group."""
        return (np.clip(self.values(tot), self.lo_, self.hi_) - self.mu_) / self.sd_

    def proba(self, tot: pd.DataFrame) -> np.ndarray:
        return self.gm_.predict_proba(self.transform(tot))[:, self.order_]

    def centers(self) -> pd.DataFrame:
        """Group means in standard-deviation units against the training players."""
        return pd.DataFrame(self.gm_.means_[self.order_], columns=inputs(self.pos))

    def limited(self, tot: pd.DataFrame) -> np.ndarray:
        col, need = MIN_PLAYS[self.pos]
        return (tot[col].fillna(0).to_numpy(float) < need) | tot[SIZE[self.pos]].isna().any(axis=1).to_numpy()


def median_distance(M: np.ndarray) -> float:
    """Median distance between two players, the scale that puts two different distances on equal terms."""
    return float(np.median(np.linalg.norm(M[:, None] - M[None], axis=2)[np.triu_indices(len(M), 1)]))
