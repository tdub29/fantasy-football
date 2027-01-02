"""Comparable pre-draft observations for college running backs."""
from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np
import pandas as pd

from prospect_styles import median_distance


TRAITS = ("ryptpa_final", "scrim_ypg", "weight", "stars", "explosive_best")
SPEED_KINDS = {"game_mph", "track_100m_s", "hs_game_mph", "hs_track_100m_s"}


def load_speed_observations(path: Path) -> dict:
    observations = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            cid, kind = int(row["cid"]), row["kind"]
            value = float(row["value"])
            if (kind not in SPEED_KINDS or not math.isfinite(value) or value <= 0
                    or not row["url"].startswith("https://")):
                raise ValueError(f"Invalid speed observation for {cid}: {kind}")
            if any(item["kind"] == kind for item in observations.get(cid, ())):
                raise ValueError(f"Duplicate speed observation for {cid}: {kind}")
            observations.setdefault(cid, []).append({
                "kind": kind, "value": value, "reported": row["reported"],
                "context": row["description"], "url": row["url"],
            })
    return observations


class CollegeRBComps:
    """Distance on actual shared college attributes, independent of NFL outcomes."""

    def __init__(self, training, model_cols, coefficients, styles):
        self.training = training.reset_index(drop=True)
        self.values = self.training[list(TRAITS)].to_numpy(float)
        self.years = self.training.draft_year.to_numpy(int)
        self.scales = np.nanstd(self.values, axis=0)
        self.scales = np.where(np.isfinite(self.scales) & (self.scales > 0), self.scales, 1.0)
        source_weights = dict(zip(model_cols, np.abs(coefficients)))
        retained = [source_weights[column] for column in TRAITS[:-1]]
        self.weights = np.square([*retained, np.median(retained)])

        nearest = [
            self.distances(values)[self.years != year].min(initial=np.inf)
            for values, year in zip(self.values, self.years)
        ]
        observed = np.asarray(nearest)
        observed = observed[np.isfinite(observed)]
        self.cutoff = float(np.quantile(observed, 0.9)) if observed.size else 0.0
        pairs = np.array([self.distances(values) for values in self.values])[np.triu_indices(len(self.values), 1)]
        self.scale = float(np.median(pairs[np.isfinite(pairs)]))
        self.styles, self.style_scale = styles, median_distance(styles)

    def distances(self, candidate):
        present = np.isfinite(self.values) & np.isfinite(candidate)
        eligible = (present.sum(axis=1) >= 3) & present[:, 1] & present[:, 2]
        scaled = np.where(present, (self.values - candidate) / self.scales, 0.0)
        evidence = (present * self.weights).sum(axis=1)
        distance = np.full(len(self.training), np.inf)
        active = eligible & (evidence > 0)
        distance[active] = np.sqrt((np.square(scaled[active]) * self.weights).sum(axis=1)
                                   / evidence[active])
        return distance

    def neighbors(self, candidate, style):
        """Backs inside the profile cutoff, ordered by profile distance and play-style distance in equal halves."""
        distance = self.distances(candidate)
        order = np.hypot(distance / self.scale, np.linalg.norm(self.styles - style, axis=1) / self.style_scale)
        close = np.flatnonzero(distance <= self.cutoff)
        return close[np.argsort(order[close], kind="stable")[:3]].tolist()

    def card_data(self, player, speed, style):
        candidate = np.asarray([np.nan if pd.isna(player[col]) else player[col] for col in TRAITS], dtype=float)
        neighbors = self.neighbors(candidate, style)
        data = {
            "rb_comp": True,
            "cp": [
                [r.pfr_player_name, int(r.draft_year), int(r.pick),
                 round(float(r.best_ppg), 1) if pd.notna(r.best_rank) else None, int(r.hit)]
                for r in self.training.iloc[neighbors].itertuples()
            ],
        }
        if np.isfinite(candidate[-1]):
            data["rb_explosive"] = round(float(candidate[-1]) * 100, 1)
        if int(player.player_id) in speed:
            data["rb_speed"] = speed[int(player.player_id)]
        return data
