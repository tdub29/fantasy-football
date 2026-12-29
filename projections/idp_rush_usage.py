"""Defensive usage and documented pass-rush evidence for dynasty IDP research."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


RECENT_WEEKS = 6
DEFENSE_POSITIONS = {
    "CB", "DB", "DE", "DL", "DT", "EDGE", "FS", "ILB", "LB", "MLB", "NT",
    "OLB", "S", "SAF", "SS",
}
GAME_KEYS = ["game_id", "pfr_player_id"]


def _read_regular(path: Path, fields: list[str], through_week: int) -> pd.DataFrame:
    frame = pd.read_parquet(path, columns=[*fields, "game_type", "week"])
    return frame.loc[frame["game_type"].eq("REG") & frame["week"].le(through_week)].copy()


def _usage_evidence(entry: dict, season: int, through_week: int) -> tuple[list[dict], dict | None]:
    exits = []
    for report in entry.get("early_exits", []):
        week = report.get("week")
        if (
            report.get("season") == season
            and isinstance(week, int)
            and 1 <= week <= through_week
            and report.get("source")
        ):
            exits.append(dict(report))

    rush = entry.get("true_rush")
    if isinstance(rush, dict):
        week = rush.get("through_week")
        pressures, attempts = rush.get("pressures"), rush.get("pass_rush_snaps")
        if (
            rush.get("season") == season
            and isinstance(week, int)
            and 1 <= week <= through_week
            and isinstance(pressures, int)
            and isinstance(attempts, int)
            and 0 <= pressures <= attempts
            and attempts > 0
            and rush.get("provider")
            and rush.get("source")
        ):
            return exits, {**rush, "pressures_per_100_pass_rush_snaps": 100.0 * pressures / attempts}
    return exits, None


def build_rush_usage(cache: Path, season: int, through_week: int, documented: dict) -> dict:
    """Join PFR numerator and defensive-snap proxy by player and game.

    Only known PFR pressure rows contribute to the proxy denominator. True
    pass-rush rates require a separate sourced numerator and rush-snap count.
    Snap share describes observed active games after excluding documented
    injury-limited days. It does not guarantee full health.
    """
    people = pd.read_parquet(cache / "players.parquet", columns=["pfr_id", "gsis_id", "position"])
    people = people.dropna(subset=["gsis_id", "pfr_id"]).drop_duplicates()
    people = people[~people["pfr_id"].duplicated(keep=False)].rename(
        columns={"pfr_id": "pfr_player_id", "position": "roster_position"}
    )
    snaps = _read_regular(
        cache / f"snap_counts_{season}.parquet",
        [*GAME_KEYS, "position", "defense_snaps", "defense_pct"],
        through_week,
    )
    snaps = snaps.drop_duplicates().drop_duplicates(GAME_KEYS, keep=False)
    snaps = snaps.merge(people, on="pfr_player_id", how="inner", validate="many_to_one")
    appeared = set(snaps.loc[snaps["defense_snaps"].gt(0), "gsis_id"])
    snaps = snaps.loc[
        snaps["position"].isin(DEFENSE_POSITIONS)
        | snaps["roster_position"].isin(DEFENSE_POSITIONS)
        | snaps["gsis_id"].isin(appeared)
    ]
    pressure_path = cache / f"advstats_week_def_{season}.parquet"
    if pressure_path.is_file():
        pressure = _read_regular(pressure_path, [*GAME_KEYS, "def_pressures"], through_week)
        pressure = pressure.drop_duplicates().drop_duplicates(GAME_KEYS, keep=False)
        snaps = snaps.merge(
            pressure[[*GAME_KEYS, "def_pressures"]], on=GAME_KEYS, how="left", validate="one_to_one"
        )
        pressure_weeks = sorted(int(week) for week in pressure["week"].unique())
    else:
        snaps = snaps.assign(def_pressures=float("nan"))
        pressure_weeks = []

    injury_path = cache / f"injuries_{season}.parquet"
    out_weeks = {}
    injury_weeks = []
    if injury_path.is_file():
        injury = _read_regular(injury_path, ["gsis_id", "report_status"], through_week)
        injury_weeks = sorted(int(week) for week in injury["week"].unique())
        report_status = injury["report_status"].fillna("").str.lower().str.strip()
        out_weeks = injury.loc[report_status.eq("out")].groupby("gsis_id")["week"].agg(
            lambda values: sorted(int(week) for week in set(values))
        ).to_dict()

    entries = documented.get("players", documented)
    game_rows = {player_id: rows for player_id, rows in snaps.groupby("gsis_id", sort=False)}
    empty = snaps.iloc[:0]
    evidence = {}
    for player_id in sorted(set(game_rows) | set(entries)):
        rows = game_rows.get(player_id, empty)
        exits, rush = _usage_evidence(entries.get(player_id, {}), season, through_week)
        exclusions = set(out_weeks.get(player_id, [])) | {report["week"] for report in exits}
        matched = rows.loc[rows["defense_snaps"].gt(0) & rows["def_pressures"].notna()]
        numerator = float(matched["def_pressures"].sum())
        denominator = int(matched["defense_snaps"].sum())
        recent = rows.loc[
            rows["week"].gt(through_week - RECENT_WEEKS)
            & ~rows["week"].isin(exclusions)
            & rows["defense_pct"].notna()
        ]
        evidence[player_id] = {
            "pressures_per_100_defensive_snaps": 100.0 * numerator / denominator if denominator else None,
            "pressures": numerator if denominator else None,
            "matched_defensive_snaps": denominator,
            "matched_games": len(matched),
            "played_games": int(rows["defense_snaps"].gt(0).sum()),
            "pregame_out_weeks": out_weeks.get(player_id, []),
            "early_exit_weeks": sorted({report["week"] for report in exits}),
            "documented_injury_limits": exits,
            "healthy_recent_defensive_share": float(recent["defense_pct"].mean()) if len(recent) else None,
            "healthy_recent_games": len(recent),
            "documented_true_rush": rush,
        }

    return {
        "season": season,
        "through_week": through_week,
        "players": evidence,
        "coverage": {
            "pressure_provider": "PFR via nflverse",
            "pressure_weeks": pressure_weeks,
            "injury_weeks": injury_weeks,
            "injury_provider": "nflverse weekly injury reports",
            "recent_window_weeks": RECENT_WEEKS,
        },
    }
