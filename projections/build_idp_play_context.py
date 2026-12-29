"""Collect penalty-erased defensive plays and coverage calls from nflverse PBP."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import pyarrow.parquet as pq

from build_fumbles import DEFAULT_CACHE, ensure_file, norm_name, norm_team
from build_nflverse_suite import season_now


COLLECTION_START = 2023
OUTPUT = Path(__file__).with_name("idp-play-context.json")
PBP_COLUMNS = (
    "game_id", "play_id", "week", "season_type", "desc", "posteam", "defteam",
    "play_type", "penalty", "penalty_team", "penalty_player_id",
    "penalty_player_name", "receiver_player_id", "receiver_player_name",
    "receiver", "receiver_id",
)
ROSTER_COLUMNS = (
    "team", "jersey_number", "full_name", "first_name", "last_name",
    "football_name", "gsis_id",
)
OPTIONAL_COLUMNS = {"receiver", "receiver_id", "football_name"}
COVERAGE_TYPES = {
    "defensive pass interference": "defensive_pass_interference",
    "defensive holding": "defensive_holding",
    "illegal contact": "illegal_contact",
}
PLAYER = r"\d{1,2}-[A-Za-z](?:[\w.'’-]|(?<=St\.) (?=[A-Z]))*"
PLAYER_RE = re.compile(PLAYER)
DROPBACK = re.compile(
    rf"(?<![\w-]){PLAYER} (?P<action>pass(?: incomplete)?|sacked)\b",
    re.IGNORECASE,
)
TARGET = re.compile(rf"\b(?:to|intended for) ({PLAYER})", re.IGNORECASE)
PBU = re.compile(rf"\(\s*({PLAYER})\s*\)")
SACK = re.compile(rf"\(\s*(?:sack split by )?({PLAYER}(?:\s+and\s+{PLAYER})?)\s*\)", re.I)
HIT = re.compile(rf"\[\s*({PLAYER}(?:(?:\s*;\s*|\s+and\s+){PLAYER})*)\s*\]", re.I)
PENALTY = re.compile(r"\bPENALTY\s+", re.I)
CHARGED = re.compile(rf"on ([A-Z]{{2,3}})(?:-({PLAYER}))?,\s*([^,;.]+)", re.I)
NO_PLAY = re.compile(r"\bNo Play\b", re.I)
REVERSED = re.compile(r"\b(?:was REVERSED|ruling (?:is|was) overturned)\b", re.I)
SENTENCE_BREAK = re.compile(r"(?<!St)\. ")


def selected_table(path: Path, columns):
    names = set(pq.read_schema(path).names)
    missing = set(columns) - names - OPTIONAL_COLUMNS
    if missing:
        raise ValueError(f"{path.name} is missing required columns: {', '.join(sorted(missing))}")
    return pq.read_table(path, columns=[column for column in columns if column in names])


def player_name_key(name):
    return norm_name(name).replace(" ", "")


def roster_index(rows):
    players = defaultdict(set)
    for row in rows:
        if row["jersey_number"] is None or not row["gsis_id"] or not row["team"]:
            continue
        name_forms = {row["full_name"], row.get("football_name")}
        if row["first_name"] and row["last_name"]:
            for size in range(1, min(len(row["first_name"]), 3) + 1):
                name_forms.add(f"{row['first_name'][:size]}.{row['last_name']}")
        for name in name_forms.copy():
            if name and " " in name:
                name_forms.add(f"{name[0]}.{name.split(' ', 1)[1]}")
        for name in name_forms:
            if name:
                key = (norm_team(row["team"]), int(row["jersey_number"]), player_name_key(name))
                players[key].add(row["gsis_id"])
    return players


def identify(token, team, roster, structured=None):
    if not token:
        return {"player": None, "gsis_id": None, "attribution": "not_named"}
    number, name = token.rstrip(".").split("-", 1)
    if structured and structured[0] and player_name_key(structured[1]) == player_name_key(name):
        return {"player": name, "gsis_id": structured[0], "attribution": structured[2]}
    candidates = roster.get((team, int(number), player_name_key(name)), ())
    if len(candidates) == 1:
        return {"player": name, "gsis_id": next(iter(candidates)), "attribution": "roster"}
    return {"player": name, "gsis_id": None, "attribution": "unresolved"}


def penalty_status(text):
    if re.search(r"\boffset(?:ting|s)?\b", text, re.I):
        return "offsetting"
    if re.search(r"\bdeclined\b", text, re.I):
        return "declined"
    if re.search(r"\benforced\b", text, re.I):
        return "accepted"
    return "unspecified"


def collect_play(row, roster):
    desc = row["desc"]
    if not desc or not row["penalty"] or REVERSED.search(desc):
        return None
    offense, defense = norm_team(row["posteam"]), norm_team(row["defteam"])
    if not offense or not defense or offense == defense:
        return None
    pre_flag, *flags = PENALTY.split(desc)
    if not flags:
        return None
    action = DROPBACK.search(pre_flag)
    # shortcut: live action must match an explicit pass or sack; upgrade with attributed tracking.
    action_text = SENTENCE_BREAK.split(pre_flag[action.end():], maxsplit=1)[0] if action else ""
    nullified = row["play_type"] == "no_play" and any(NO_PLAY.search(flag) for flag in flags)
    statuses = sorted({penalty_status(flag) for flag in flags})
    offender = None
    if norm_team(row["penalty_team"]) == defense:
        offender = (row["penalty_player_id"], row["penalty_player_name"], "nflverse_penalty")
    events = []
    if nullified and action:
        action_type = action["action"].lower()
        if action_type == "pass incomplete" and (breakup := PBU.search(action_text)):
            events.append({
                "type": "nullified_breakup",
                "defender": identify(breakup[1], defense, roster, offender),
            })
        pressures = {token: {"evidence": "qb_hit", "sack_share": None}
                     for group in HIT.findall(action_text) for token in PLAYER_RE.findall(group)}
        if action_type == "sacked" and (sack := SACK.search(action_text)):
            sack_players = PLAYER_RE.findall(sack[1])
            for token in sack_players:
                pressures[token] = {"evidence": "sack", "sack_share": 1 / len(sack_players)}
        events.extend(
            {"type": "nullified_pressure", "defender": identify(token, defense, roster, offender), **detail}
            for token, detail in pressures.items()
        )

    for flag in flags:
        charged = CHARGED.match(flag)
        if not charged or norm_team(charged[1]) != defense:
            continue
        penalty = charged[3].strip().lower()
        if penalty not in COVERAGE_TYPES or (penalty == "defensive holding" and not action):
            continue
        target_match = TARGET.search(action_text) if action and action["action"].lower().startswith("pass") else None
        target = target_match[1] if target_match else None
        if row["receiver_player_id"]:
            target_id = (row["receiver_player_id"], row["receiver_player_name"], "nflverse_play")
        else:
            target_id = (row.get("receiver_id"), row.get("receiver"), "nflverse_description")
        events.append({
            "type": COVERAGE_TYPES[penalty],
            "defender": identify(charged[2], defense, roster, offender),
            "pass_target": identify(target, offense, roster, target_id),
            "penalty_status": penalty_status(flag),
        })
    if not events:
        return None
    return {
        "game_id": row["game_id"],
        "play_id": int(row["play_id"]),
        "week": int(row["week"]),
        "season_type": row["season_type"],
        "offense": offense,
        "defense": defense,
        "nullified": nullified,
        "penalty_statuses": statuses,
        "description": desc,
        "events": events,
    }


def collect_season(year, cache, offline):
    past = year < season_now()
    pbp_path = ensure_file(cache, "pbp", f"play_by_play_{year}.parquet", past, offline)
    roster_path = ensure_file(cache, "rosters", f"roster_{year}.parquet", past, offline)
    pbp = selected_table(pbp_path, PBP_COLUMNS)
    roster = roster_index(selected_table(roster_path, ROSTER_COLUMNS).to_pylist())
    games = defaultdict(set)
    coverage = Counter()
    plays = []
    for row in pbp.to_pylist():
        if row["week"] is not None:
            games[row["week"]].add(row["game_id"])
        play = collect_play(row, roster)
        if play is None:
            continue
        plays.append(play)
        for event in play["events"]:
            coverage[(event["type"], "events")] += 1
            if event["defender"]["gsis_id"]:
                coverage[(event["type"], "defender_ids")] += 1
            if event.get("pass_target", {}).get("gsis_id"):
                coverage[(event["type"], "pass_target_ids")] += 1
    kinds = ("nullified_breakup", "nullified_pressure", *COVERAGE_TYPES.values())
    return {
        "season": year,
        "source_files": {
            path.name: datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            for path in (pbp_path, roster_path)
        },
        "games_by_week": {int(week): len(ids) for week, ids in sorted(games.items())},
        "coverage_by_type": {
            kind: {metric: coverage[kind, metric] for metric in
                   ("events", "defender_ids", "pass_target_ids") if metric != "pass_target_ids"
                   or kind in COVERAGE_TYPES.values()}
            for kind in kinds
        },
        "plays": plays,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    current = season_now()
    parser.add_argument("--years", type=int, nargs="+")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    years = sorted(set(args.years or range(COLLECTION_START, current + 1)))
    missing = []
    if args.offline and args.years is None:
        missing = [
            year for year in years
            if not (args.cache / f"play_by_play_{year}.parquet").is_file()
            or not (args.cache / f"roster_{year}.parquet").is_file()
        ]
        if current in missing:
            raise SystemExit(f"No current-season play-by-play and roster cache for {current}")
    seasons = [collect_season(year, args.cache, args.offline) for year in years if year not in missing]
    payload = {
        "schema_version": 1,
        "source": "nflverse play_by_play and rosters",
        "unavailable_seasons": missing,
        "pressure_scope": "Explicitly named erased sacks and QB hits. Hurries are unobserved.",
        "pass_target_scope": "Intended receiver on the play. Holding and illegal contact can involve another receiver.",
        "seasons": seasons,
    }
    handle = NamedTemporaryFile("w", encoding="utf-8", dir=args.output.parent, delete=False)
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            handle.write("\n")
        temp_path.replace(args.output)
    finally:
        temp_path.unlink(missing_ok=True)
    for season in seasons:
        print(f"  {season['season']}: {len(season['plays'])} plays with penalty or erased IDP evidence")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
