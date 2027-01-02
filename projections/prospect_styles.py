"""Play-style profiles from pre-draft college use, production and size.

Each position gets a small Gaussian mixture on its own style inputs. A player carries a probability for every
group, so a hybrid shows as a mix. Nothing here reads a draft pick, an NFL stat or an outcome. Every mean,
scale and group is learned from the rows passed to fit(), so a backtest fits them inside each training fold.
"""
from __future__ import annotations

import json
from pathlib import Path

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

    def describe(self) -> list[dict]:
        """Each named group and up to three inputs that set it apart, against the average drafted player. An input
        under a quarter of a standard deviation from average is not a trait."""
        top = lambda row: row.reindex(row.abs().sort_values(ascending=False).index)[:3]
        return [{"n": n, "d": ", ".join(WORDS[c][int(v > 0)] for c, v in top(row).items() if abs(v) >= 0.25)}
                for n, (_, row) in zip(self.names_, self.centers().iterrows())]

    def limited(self, tot: pd.DataFrame) -> np.ndarray:
        col, need = MIN_PLAYS[self.pos]
        return (tot[col].fillna(0).to_numpy(float) < need) | tot[SIZE[self.pos]].isna().any(axis=1).to_numpy()


def median_distance(M: np.ndarray) -> float:
    """Median distance between two players, the scale that puts two different distances on equal terms."""
    return float(np.median(np.linalg.norm(M[:, None] - M[None], axis=2)[np.triu_indices(len(M), 1)]))


# ------------------------------------------------------------------ served groups (frozen so a data refresh cannot rename them)

FROZEN = Path(__file__).with_name("prospect-styles.json")
# First matching rule names a group from its center, in standard deviations against drafted players.
NAMES = {
    "QB": [("Run-first", lambda c: c.run_share > 1), ("Pocket", lambda c: c.run_share < -0.4), ("Mixed run-pass", lambda c: True)],
    "RB": [("Receiving or fullback", lambda c: c.rec_share_touches > 1.5), ("Explosive", lambda c: c.explosive_rate > 0.5), ("Fewer big plays", lambda c: True)],
    "WR": [("Gadget", lambda c: c.carry_share_touches > 1.5), ("Big", lambda c: c.weight > 0.3),
           ("Small, longer gains", lambda c: c.yds_per_rec > 0.3), ("Small, shorter gains", lambda c: True)],
    "TE": [("Receiving", lambda c: c.team_yds_share > 0.3), ("Big-bodied", lambda c: True)],
}

WORDS = {"run_share": ("fewer runs", "more runs"), "rush_ypg": ("fewer rush yards", "more rush yards"),
         "yds_per_comp": ("shorter completions", "longer completions"), "comp_pct": ("lower completion rate", "higher completion rate"),
         "pass_att_pg": ("fewer passes", "more passes"), "weight": ("lighter", "heavier"), "height": ("shorter", "taller"),
         "carries_pg": ("fewer carries", "more carries"), "rec_share_touches": ("fewer catches per touch", "more catches per touch"),
         "yds_per_carry": ("fewer yards per carry", "more yards per carry"), "explosive_rate": ("fewer big plays", "more big plays"),
         "yds_per_rec": ("fewer yards per catch", "more yards per catch"),
         "team_yds_share": ("smaller share of team receiving", "bigger share of team receiving"),
         "td_per_rec": ("fewer TDs per catch", "more TDs per catch"), "carry_share_touches": ("fewer carries per touch", "more carries per touch")}


def freeze(models: dict) -> dict:
    """Serve these fitted groups until someone deliberately freezes new ones."""
    out = {}
    for pos, m in models.items():
        names = [next(n for n, rule in NAMES[pos] if rule(c)) for c in m.centers().itertuples()]
        if len(set(names)) != len(names):
            raise ValueError(f"{pos}: two style groups earned the same name {names}")
        g, o = m.gm_, m.order_
        out[pos] = {"names": names, "inputs": inputs(pos), "mean": m.mean_, "lo": m.lo_.tolist(), "hi": m.hi_.tolist(),
                    "mu": m.mu_.tolist(), "sd": m.sd_.tolist(), "weights": g.weights_[o].tolist(),
                    "centers": g.means_[o].tolist(), "variances": g.covariances_[o].tolist(), "bic": m.bic_}
    return out


def load_frozen() -> dict:
    """{pos: StyleModel} rebuilt from the frozen file, each with .names_."""
    out = {}
    for pos, d in json.loads(FROZEN.read_text(encoding="utf-8")).items():
        m = StyleModel(pos)
        if d["inputs"] != inputs(pos):
            raise ValueError(f"{pos}: prospect-styles.json was frozen on other inputs; freeze again")
        m.names_, m.mean_ = d["names"], d["mean"]
        m.lo_, m.hi_, m.mu_, m.sd_ = (np.array(d[k]) for k in ("lo", "hi", "mu", "sd"))
        g = GaussianMixture(len(m.names_), covariance_type="diag")
        g.weights_, g.means_, g.covariances_ = (np.array(d[k]) for k in ("weights", "centers", "variances"))
        g.precisions_cholesky_ = 1 / np.sqrt(g.covariances_)
        m.gm_, m.order_, m.k_ = g, np.arange(len(m.names_)), len(m.names_)
        out[pos] = m
    return out


def main():
    """python prospect_styles.py --freeze  fits the served groups on every drafted player with a college link."""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true", required=True)
    ap.parse_args()
    import build_prospect_model as bpm
    ps, bio, _, t, _ = bpm.prepare(say=lambda *a: None)
    fits = {}
    for pos in RATES:
        rows = t[(t.pos == pos) & t.player_id.notna()].reset_index(drop=True)
        fits[pos] = StyleModel(pos).fit(career_totals(rows, ps, bio, bpm._CON))
    FROZEN.write_text(json.dumps(freeze(fits), indent=1), encoding="utf-8")
    for pos, m in load_frozen().items():
        print(pos, m.describe())


if __name__ == "__main__":
    main()
