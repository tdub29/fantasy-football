"""Late-down defensive involvement from named credits or observed lineups."""
from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import re

import pandas as pd
from pyarrow.parquet import ParquetFile


KEYS = ["game_id", "play_id"]
GAME_KEYS = ["team", "game_id", "week"]
CREDITS = {
    "pass_defense_1_player_id": "pass_defended", "pass_defense_2_player_id": "pass_defended",
    "qb_hit_1_player_id": "qb_hit", "qb_hit_2_player_id": "qb_hit",
    "sack_player_id": "sack", "half_sack_1_player_id": "sack", "half_sack_2_player_id": "sack",
    "interception_player_id": "interception",
}
GSIS = re.compile(r"\d{2}-\d{7}")
DB_POSITIONS = {"CB", "DB", "FS", "SS", "S", "SAF", "NB", "LCB", "RCB"}
FRONT_POSITIONS = {"DE", "DT", "DL", "NT", "EDGE", "LB", "ILB", "OLB", "MLB", "WLB", "SLB",
                   "LDE", "RDE", "LDT", "RDT", "LILB", "RILB", "LOLB", "ROLB"}


def defenders(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, str):
        return None
    players = tuple(player.strip() for player in value.split(";"))
    return players if len(set(players)) == len(players) == 11 and all(GSIS.fullmatch(p) for p in players) else None


def defensive_backs(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    fields = re.findall(r"(\d+)\s+([A-Z]+)", value)
    if sum(int(count) for count, _ in fields) != 11 or any(
        pos not in DB_POSITIONS | FRONT_POSITIONS for _, pos in fields
    ):
        return None
    return str(sum(int(count) for count, pos in fields if pos in DB_POSITIONS))


def participation(cache: Path, season: int) -> tuple[pd.DataFrame | None, Path | None]:
    parquet = cache / f"pbp_participation_{season}.parquet"
    archive_dir = Path(os.environ.get("FF_PARTICIPATION_DIR") or cache.parent.parent / "historical/pbp_participation")
    csv = archive_dir / f"{season}.csv"
    columns = ["nflverse_game_id", "play_id", "defense_players", "defense_personnel"]
    if parquet.is_file():
        available = set(ParquetFile(parquet).schema_arrow.names)
        return pd.read_parquet(parquet, columns=[name for name in columns if name in available]), parquet
    if csv.is_file():
        return pd.read_csv(csv, usecols=lambda name: name in columns, low_memory=False), csv
    return None, None


def build_pass_usage(cache: Path, season: int, through_week: int) -> dict:
    """Collect defensive 3rd/4th down dropback credits and any measured snap splits."""
    cache = Path(cache)
    path = cache / f"play_by_play_{season}.parquet"
    result = {"season": season, "through_week": through_week, "players": {}, "team_games": {},
              "coverage": {"play_by_play": None, "participation": None, "participation_status": "unknown",
                           "player_alignment": "unknown"}}
    coverage = result["coverage"]
    if not path.is_file():
        coverage["status"] = "play_by_play_unavailable"
        return result

    plays = pd.read_parquet(path, columns=[*KEYS, "defteam", "week", "season_type", "play_type",
                                           "down", "qb_dropback", *CREDITS])
    plays = plays.loc[plays["season_type"].eq("REG") & plays["week"].le(through_week)
                      & plays["play_type"].isin(["run", "pass"]) & plays["down"].between(1, 4)].copy()
    plays = plays.dropna(subset=[*KEYS, "defteam"]).rename(columns={"defteam": "team"})
    plays["team"] = plays["team"].replace({"LA": "LAR", "WSH": "WAS"})
    plays = plays.drop_duplicates()
    if plays.duplicated(KEYS).any():
        raise ValueError("Conflicting play-by-play rows at game/play grain")
    plays["late_down"] = plays["down"].isin([3, 4]) & plays["qb_dropback"].eq(1)
    late = plays.loc[plays["late_down"]]
    named = late.melt(id_vars=[*GAME_KEYS, "play_id"], value_vars=list(CREDITS),
                      var_name="credit", value_name="player_id").dropna(subset=["player_id"])
    named["player_id"] = named["player_id"].str.strip()
    named = named.loc[named["player_id"].str.fullmatch(GSIS, na=False)].copy()
    named["credit"] = named["credit"].map(CREDITS)
    named = named.drop_duplicates()

    coverage.update({"status": "collected", "play_by_play": str(path),
                     "standing_scrimmage_plays": len(plays), "late_down_dropbacks": len(late),
                     "late_down_dropbacks_with_named_credit": len(named.drop_duplicates(KEYS)),
                     "named_credits_scope": "Observed involvement only. Other plays do not establish absence."})

    games = {}
    named_counts = named.drop_duplicates(KEYS).groupby(GAME_KEYS).size().to_dict()
    for key, group in plays.groupby(GAME_KEYS, sort=True):
        team, game_id, week = key
        games[key] = {"team": team, "game_id": game_id, "week": int(week), "standing_scrimmage_plays": len(group),
                      "late_down_dropbacks": int(group["late_down"].sum()),
                      "late_down_dropbacks_with_named_credit": int(named_counts.get(key, 0)),
                      "charted_lineup_plays": None, "charted_late_down_dropbacks": None,
                      "charted_defensive_back_count_plays": None}

    players = defaultdict(dict)

    def player_game(player_id: str, key: tuple) -> dict:
        team, game_id, week = key
        return players[player_id].setdefault(key, {
            "team": team, "game_id": game_id, "week": int(week), "late_down_named_plays": 0,
            "late_down_named_play_ids": [], "late_down_credit_counts": {},
            "late_down_observed_snaps": None, "late_down_observed_snap_share_pct": None,
            "observed_snaps_by_defensive_back_count": None,
        })

    for (pid, team, game_id, week), group in named.groupby(["player_id", *GAME_KEYS], sort=True):
        play_ids = sorted(int(i) for i in group["play_id"].unique())
        player_game(pid, (team, game_id, week)).update({
            "late_down_named_plays": len(play_ids), "late_down_named_play_ids": play_ids,
            "late_down_credit_counts": {kind: int(n) for kind, n in group.groupby("credit")["play_id"].nunique().items()},
        })

    archive, archive_path = participation(cache, season)
    coverage["participation"] = str(archive_path) if archive_path else None
    required = {"nflverse_game_id", "play_id", "defense_players"}
    if archive is not None and required.issubset(archive.columns):
        archive = archive.rename(columns={"nflverse_game_id": "game_id"}).dropna(subset=KEYS)
        archive = archive.drop_duplicates().drop_duplicates(KEYS, keep=False)
        archive["lineup"] = archive["defense_players"].map(defenders)
        personnel = archive.get("defense_personnel", pd.Series(index=archive.index, dtype="object"))
        archive["db_count"] = personnel.map(defensive_backs)
        charted = plays[[*KEYS, "team", "week", "late_down"]].merge(
            archive.loc[archive["lineup"].notna(), [*KEYS, "lineup", "db_count"]],
            on=KEYS, how="inner", validate="one_to_one",
        )
        coverage.update({"participation_status": "observed" if len(charted) else "no_valid_matched_lineups",
                         "charted_lineup_plays": len(charted),
                         "charted_late_down_dropbacks": int(charted["late_down"].sum()),
                         "charted_defensive_back_count_plays": int(charted["db_count"].notna().sum()),
                         "participation_scope": "Shares use uniquely matched standing plays with 11 distinct defender IDs."
                                                " Defensive back counts are team personnel labels, not individual alignment."})
        for key, group in charted.groupby(GAME_KEYS, sort=True):
            packages = {bucket: int(n) for bucket, n in group["db_count"].value_counts().items()}
            games[key].update({"charted_lineup_plays": len(group),
                               "charted_late_down_dropbacks": int(group["late_down"].sum()),
                               "charted_defensive_back_count_plays": packages})
        observed = charted.explode("lineup")
        for (pid, team, game_id, week), group in observed.groupby(["lineup", *GAME_KEYS], sort=True):
            key = (team, game_id, week)
            tracked = int(group["late_down"].sum())
            denominator = games[key]["charted_late_down_dropbacks"]
            packages = games[key]["charted_defensive_back_count_plays"]
            counts = group["db_count"].value_counts().to_dict()
            player_game(pid, key).update({
                "late_down_observed_snaps": tracked,
                "late_down_observed_snap_share_pct": round(100 * tracked / denominator, 1) if denominator else None,
                "observed_snaps_by_defensive_back_count": {
                    bucket: {"snaps": int(counts.get(bucket, 0)), "team_snaps": n,
                             "share_pct": round(100 * counts.get(bucket, 0) / n, 1)}
                    for bucket, n in packages.items()
                } if packages else None,
            })
    elif archive is not None:
        coverage["participation_status"] = "defender_lineup_columns_unavailable"

    team_games = defaultdict(list)
    for (team, _, _), entry in games.items():
        team_games[team].append(entry)
    result["team_games"] = {team: sorted(entries, key=lambda e: (e["week"], e["game_id"]))
                            for team, entries in team_games.items()}
    result["players"] = {pid: {"games": sorted(entries.values(), key=lambda e: (e["week"], e["game_id"]))}
                         for pid, entries in players.items()}
    return result
