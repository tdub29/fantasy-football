"""Collect dated IDP depth, usage and contract evidence without scoring players."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ROLE_KEYS = ["team", "pos_grp", "pos_slot", "pos_abb"]


def indexed(frame: pd.DataFrame, keys: list[str]) -> dict:
    clean = frame.dropna(subset=keys).drop_duplicates().drop_duplicates(keys, keep=False)
    return clean.set_index(keys).to_dict("index")


def source(path: Path) -> dict | None:
    if not path.exists():
        return None
    return {"file": path.name, "cache_mtime_utc": datetime.fromtimestamp(
        path.stat().st_mtime, timezone.utc).isoformat()}


def team_codes(frame: pd.DataFrame) -> pd.DataFrame:
    for key in ("team", "home_team", "away_team"):
        if key in frame.columns:
            frame[key] = frame[key].replace({"LA": "LAR", "WSH": "WAS"})
    return frame


def read_contracts(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8-sig").strip()
    prefix = "window.CONTRACTS="
    if raw.startswith(prefix):
        raw = raw[len(prefix):].removesuffix(";")
    return json.loads(raw)


def contract_state(row: dict, team: str, season: int) -> dict:
    if not row:
        return {"status": "unknown", "reason": "no_current_contract_record"}
    if row.get("team") != team:
        return {"status": "unknown", "reason": "contract_team_disagrees", "contract_team": row.get("team")}
    thru = row.get("thru")
    if not isinstance(thru, int) or thru < season:
        return {"status": "unknown", "reason": "no_verified_current_term"}
    option = bool(row.get("option"))
    if thru > season:
        status = "signed_beyond_season"
    elif option:
        status = "unresolved_option"
    else:
        status = "scheduled_expiry"
    return {"status": status, "contract_type": row.get("type"), "signed": row.get("signed"),
            "through_season": thru, "scheduled_free_agent_year": None if option else thru + 1,
            "fifth_year_option_unresolved": option}


def pct(value: object) -> float | None:
    return round(100 * float(value), 1) if pd.notna(value) else None


def build(cache: Path, contracts_path: Path, season: int | None, through_week: int | None) -> dict:
    generated = datetime.now(timezone.utc)
    depth_path = cache / f"depth_charts_{season}.parquet"
    snaps_path = cache / f"snap_counts_{season}.parquet"
    roster_path = cache / f"roster_weekly_{season}.parquet"
    injuries_path = cache / f"injuries_{season}.parquet"
    players_path, games_path = cache / "players.parquet", cache / "games.parquet"
    missing = [path.name for path in (depth_path, snaps_path, games_path) if not path.exists()]
    if missing:
        return {"status": "skipped_missing_source", "generated_utc": generated.isoformat(), "season": season,
                "through_week": through_week, "missing_sources": missing, "roles": []}

    games = team_codes(pd.read_parquet(games_path, columns=["game_id", "season", "game_type", "week",
                                                          "gameday", "home_team", "away_team", "home_score", "away_score"]))
    games = games.loc[games["season"].eq(season) & games["game_type"].eq("REG")].copy()
    games["final"] = games[["home_score", "away_score"]].notna().all(axis=1)
    snaps = team_codes(pd.read_parquet(snaps_path, columns=["game_id", "game_type", "week", "team",
                                                          "pfr_player_id", "defense_pct", "defense_snaps"]))
    snaps = snaps.loc[snaps["game_type"].eq("REG")].copy()
    games["snap_teams_covered"] = games["game_id"].map(snaps.groupby("game_id")["team"].nunique()).eq(2)
    closed = games.groupby("week")[["final", "snap_teams_covered"]].all().all(axis=1)
    available_week = int(closed[closed].index.max()) if closed.any() else 0
    if through_week is None:
        through_week = available_week
    elif not 0 <= through_week <= available_week:
        raise ValueError(f"--through-week must be between 0 and {available_week}")

    games = games.loc[games["week"].le(through_week) & games["final"] & games["snap_teams_covered"]]
    team_games = pd.concat([games.assign(team=games[col]) for col in ("home_team", "away_team")])
    fixtures = {team: list(group.sort_values("week").itertuples(index=False))
                for team, group in team_games.groupby("team")}
    snap_map = indexed(snaps.loc[snaps["game_id"].isin(games["game_id"]),
                                  ["team", "game_id", "pfr_player_id", "defense_pct", "defense_snaps"]],
                       ["team", "game_id", "pfr_player_id"])

    roster_columns = ["team", "week", "game_type", "gsis_id", "pfr_id", "sleeper_id", "status"]
    roster = (team_codes(pd.read_parquet(roster_path, columns=roster_columns))
              if roster_path.exists() else pd.DataFrame(columns=roster_columns))
    roster = roster.loc[roster["game_type"].eq("REG") & roster["week"].le(through_week)].copy()
    roster_week = roster.groupby("team")["week"].max().to_dict()
    roster_map = indexed(roster.drop(columns="game_type"), ["team", "week", "gsis_id"])
    player_map = (indexed(pd.read_parquet(players_path, columns=["gsis_id", "pfr_id", "birth_date", "rookie_season"]), ["gsis_id"])
                  if players_path.exists() else {})
    stable_sleeper = indexed(roster[["gsis_id", "sleeper_id"]].dropna(), ["gsis_id"])

    outs = set()
    if injuries_path.exists():
        injury = team_codes(pd.read_parquet(injuries_path, columns=["team", "week", "gsis_id", "report_status"]))
        outs = set(injury.loc[injury["report_status"].eq("Out"), ["team", "week", "gsis_id"]].itertuples(index=False, name=None))

    contracts = read_contracts(contracts_path)
    contract_players = contracts.get("players", {}) if contracts.get("season") == season else {}

    depth = team_codes(pd.read_parquet(depth_path, columns=["dt", "team", "player_name", "gsis_id", "pos_grp",
                                                            "pos_abb", "pos_name", "pos_slot", "pos_rank"]))
    depth = depth.loc[depth["pos_grp"].str.match(r"^Base \d+-\d+ D$", na=False) & depth["pos_slot"].gt(0)
                      & depth["pos_rank"].gt(0)].copy()
    depth["dt"] = pd.to_datetime(depth["dt"], errors="coerce", utc=True)
    depth = depth.loc[depth["dt"].le(generated)].drop_duplicates()
    if depth.empty:
        raise ValueError("No dated base defense depth chart rows in the selected season")
    current = depth.loc[depth["dt"].eq(depth.groupby("team")["dt"].transform("max"))]

    # Use a chart dated before gameday so the recorded game cannot change its own depth evidence.
    history = {}
    for team, group in depth.groupby("team"):
        timestamps = group["dt"].drop_duplicates().sort_values()
        for game in fixtures.get(team, []):
            gameday = pd.Timestamp(game.gameday, tz="America/New_York").tz_convert("UTC")
            prior = timestamps.loc[timestamps.lt(gameday) & timestamps.ge(gameday - pd.Timedelta(days=14))]
            if len(prior):
                stamp = prior.iloc[-1]
                history[(team, game.game_id)] = indexed(group.loc[group["dt"].eq(stamp) & group["pos_rank"].eq(1),
                                                                     ["pos_grp", "pos_slot", "pos_abb", "gsis_id", "dt"]],
                                                        ["pos_grp", "pos_slot", "pos_abb"])

    def describe(line, team: str) -> dict:
        gid = str(line.gsis_id) if pd.notna(line.gsis_id) else None
        last_week = roster_week.get(team)
        status = roster_map.get((team, last_week, gid), {})
        profile = player_map.get(gid, {})
        pfr = status.get("pfr_id")
        if pd.isna(pfr):
            pfr = profile.get("pfr_id")
        sid = stable_sleeper.get(gid, {}).get("sleeper_id")
        birth = pd.to_datetime(profile.get("birth_date"), errors="coerce")
        as_of = generated.date()
        age = None if pd.isna(birth) else as_of.year - birth.year - ((as_of.month, as_of.day) < (birth.month, birth.day))
        rookie = profile.get("rookie_season")
        rookie_year = int(rookie) if pd.notna(rookie) and int(rookie) <= season else None
        recent_games = fixtures.get(team, [])[-3:]
        recent = []
        for game in recent_games:
            snap = snap_map.get((team, game.game_id, pfr), {})
            snaps_total = snap.get("defense_snaps")
            recent.append({"week": int(game.week), "game_id": game.game_id,
                           "defense_snap_pct": pct(snap.get("defense_pct")),
                           "defense_snaps": int(snaps_total) if pd.notna(snaps_total) else None})
        return {"player_id": gid, "sleeper_id": str(sid) if pd.notna(sid) else None,
                "name": line.player_name if pd.notna(line.player_name) else None,
                "age": age, "rookie_season": rookie_year, "depth_rank": int(line.pos_rank),
                "roster_week": int(last_week) if last_week else None,
                "roster_status": status.get("status") if pd.notna(status.get("status")) else None,
                "pfr_id": str(pfr) if pd.notna(pfr) else None,
                "contract": contract_state(contract_players.get(str(sid), {}), team, season),
                "recent_team_games": recent}

    roles = []
    for (team, formation, slot, role), group in current.groupby(ROLE_KEYS, sort=True):
        starters = group.loc[group["pos_rank"].eq(1)]
        incumbent = describe(next(starters.itertuples(index=False)), team) if len(starters) == 1 else None
        incumbent_gid = incumbent["player_id"] if incumbent else None
        options = []
        chart_leads = Counter()
        for game in fixtures.get(team, []):
            previous = history.get((team, game.game_id), {}).get((formation, slot, role), {})
            if pd.notna(previous.get("gsis_id")):
                chart_leads[str(previous["gsis_id"])] += 1

        for line in group.sort_values(["pos_rank", "player_name"]).itertuples(index=False):
            if line.pos_rank == 1 and incumbent is not None:
                continue
            option = describe(line, team)
            option["younger_than_chart_leader"] = (option["age"] < incumbent["age"] if incumbent and
                                                   option["age"] is not None and incumbent["age"] is not None else None)
            option["pregame_charts_listed_first"] = chart_leads.get(option["player_id"], 0)
            used = []
            if incumbent_gid and option["player_id"] and option["player_id"] != incumbent_gid:
                for game in fixtures.get(team, []):
                    key = (team, game.week, incumbent_gid)
                    old = snap_map.get((team, game.game_id, incumbent["pfr_id"]), {})
                    new = snap_map.get((team, game.game_id, option["pfr_id"]), {})
                    if not new.get("defense_snaps", 0) > 0 or old.get("defense_snaps", 0) > 0:
                        continue
                    blocker_status = roster_map.get(key, {}).get("status")
                    if key in outs or blocker_status in {"INA", "RES"}:
                        basis = "injury_report_out" if key in outs else f"weekly_roster_{blocker_status}"
                    elif pd.notna(old.get("defense_snaps")) and old["defense_snaps"] == 0:
                        basis = "recorded_zero_defensive_snaps"
                    else:
                        continue
                    previous = history.get((team, game.game_id), {}).get((formation, slot, role), {})
                    used.append({"week": int(game.week), "game_id": game.game_id, "leader_absence_evidence": basis,
                                 "leader_listed_first_in_pregame_chart": (previous["gsis_id"] == incumbent_gid)
                                 if pd.notna(previous.get("gsis_id")) else None,
                                 "defense_snap_pct": pct(new.get("defense_pct")),
                                 "defense_snaps": int(new["defense_snaps"])})
            option["usage_when_chart_leader_had_no_defensive_snaps"] = used
            options.append(option)

        if incumbent:
            incumbent["pregame_charts_listed_first"] = chart_leads.get(incumbent_gid, 0)
        roles.append({"team": team, "formation": formation, "role": role, "slot": int(slot),
                      "role_name": group.iloc[0]["pos_name"] if pd.notna(group.iloc[0]["pos_name"]) else None,
                      "depth_chart_utc": group.iloc[0]["dt"].tz_convert("UTC").isoformat(),
                      "chart_leader": incumbent, "other_depth_players": options,
                      "pregame_charts_resolved": sum(chart_leads.values()),
                      "conditional_vacancy": bool(incumbent and incumbent["contract"]["status"] == "scheduled_expiry"),
                      "passing_down_inheritance": "unknown"})

    return {
        "status": "collected", "generated_utc": generated.isoformat(), "season": season, "through_week": through_week,
        "source": {"nflverse_espn_depth_chart": source(depth_path), "nflverse_pfr_snaps": source(snaps_path),
                   "nflverse_weekly_roster": source(roster_path), "nflverse_schedule": source(games_path),
                   "nflverse_player_ids": source(players_path),
                   "nflverse_injuries": source(injuries_path) if injuries_path.exists() else None,
                   "over_the_cap_contracts": {"file": contracts_path.name, "generated": contracts.get("generated"),
                                               "source": contracts.get("source"), "season": contracts.get("season")}},
        "notes": ["Depth chart formation and slot apply to the listed base defense only.",
                  "Recorded usage covers all defensive snaps. It cannot establish alignment or an inherited passing-down role.",
                  "A scheduled expiry describes a possible vacancy. Re-signings and changes elsewhere in the depth chart can change the role.",
                  "A missing PFR row does not show an absence. Absence evidence uses an explicit roster or injury state, or recorded zero defensive snaps."],
        "roles": roles,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int)
    parser.add_argument("--through-week", type=int)
    parser.add_argument("--cache-dir", type=Path, default=os.environ.get("NFLVERSE_CACHE", ROOT / "projections/nflverse-cache"))
    parser.add_argument("--contracts", type=Path, default=ROOT / "site/data/contracts.js")
    parser.add_argument("--out", type=Path, default=ROOT / "projections/idp-role-context.json")
    args = parser.parse_args()
    season = args.season or max((int(path.stem.rsplit("_", 1)[1])
                                for path in args.cache_dir.glob("depth_charts_*.parquet")), default=None)
    data = build(args.cache_dir, args.contracts, season, args.through_week)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.out.parent, delete=False) as temp:
        tmp = Path(temp.name)
        try:
            json.dump(data, temp, ensure_ascii=False, allow_nan=False, indent=2)
            temp.write("\n")
            temp.close()
            tmp.replace(args.out)
        finally:
            tmp.unlink(missing_ok=True)
    if data["status"] == "collected":
        print(f"Wrote {len(data['roles'])} base defense roles through Week {data['through_week']} to {args.out}")
    else:
        print(f"Skipped role context for {season}: missing {', '.join(data['missing_sources'])}")


if __name__ == "__main__":
    main()
