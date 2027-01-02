"""Explosive rate and observed speed for college running back cards."""
from __future__ import annotations

import csv
import math
from pathlib import Path

import pandas as pd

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


def card_data(player, speed) -> dict:
    """Explosive-play rate and observed speed for a college back's card."""
    data = {}
    if pd.notna(player["explosive_best"]):
        data["rb_explosive"] = round(float(player["explosive_best"]) * 100, 1)
    if int(player.player_id) in speed:
        data["rb_speed"] = speed[int(player.player_id)]
    return data
