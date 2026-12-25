"""Build site/data/leagues.js + players.js + sleeper-market.js from cached + live API."""
import json, pathlib, re, urllib.request, sys, unicodedata

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

ROOT = pathlib.Path(__file__).parent.parent.parent  # Fantasy Football/
SITE_DATA = ROOT / "site" / "data"
LEAGUES_DIR = ROOT / "Leagues"
USER_ID = "726629031964975104"
USERNAME = "tdub1329"
SEASON = "2026"

def fetch_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 DynastyDomain/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def current_nfl_week():
    """Sleeper's own idea of the live week and its season. The What to Look For board
    needs the week to ask who each roster is playing; guessing it from the calendar
    drifts every bye and every Thursday flip."""
    try:
        state = fetch_json("https://api.sleeper.app/v1/state/nfl")
        return int(state.get("week") or state.get("display_week") or 1), str(state.get("season") or SEASON)
    except Exception as e:
        print(f"  nfl state fetch failed ({e}), defaulting to week 1")
        return 1, SEASON

def sleeper_matchups(league_id, week):
    """Return (opponents_by_roster, starters_by_roster, points_by_roster, totals_by_roster) for this week.
    points_by_roster is Sleeper's live players_points, scored under the league's rules,
    so the title sim can lock in what has already been played mid-week.
    Sleeper's /rosters endpoint can lag behind /matchups/{week} for active starters,
    so callers should prefer starters_by_roster when present. Empty when the league
    has no matchups posted yet (offseason, or a week Sleeper has not built)."""
    try:
        rows = fetch_json(f"https://api.sleeper.app/v1/league/{league_id}/matchups/{week}")
    except Exception as e:
        print(f"  matchups fetch failed for {league_id}: {e}")
        return {}, {}, {}, {}
    by_matchup = {}
    starters, points, totals = {}, {}, {}
    for row in rows or []:
        rid = row.get("roster_id")
        if rid is None:
            continue
        if row.get("starters"):
            starters[rid] = list(row["starters"])
        if row.get("players_points"):
            points[rid] = {str(k): v for k, v in row["players_points"].items() if isinstance(v, (int, float))}
        if isinstance(row.get("points"), (int, float)):
            totals[rid] = float(row["points"])
        mid = row.get("matchup_id")
        if mid is not None:
            by_matchup.setdefault(mid, []).append(rid)
    opponents = {}
    for sides in by_matchup.values():
        # A matchup is a pair. Anything else (a bye, a 3-way consolation bracket)
        # has no single opponent, so those rosters stay unmapped rather than
        # picking one arbitrarily.
        if len(sides) == 2:
            opponents[sides[0]], opponents[sides[1]] = sides[1], sides[0]
    return opponents, starters, points, totals

def sleeper_playoff_data(league_id, start_week, current_week, cur_totals):
    """Fetch Sleeper winners_bracket, losers_bracket, and playoff week matchup totals."""
    def opt(path):
        try:
            return fetch_json(f"https://api.sleeper.app/v1/league/{league_id}{path}")
        except Exception as e:
            print(f"  {path} fetch failed for {league_id}: {e}")
            return None
    wb = opt("/winners_bracket")
    lb = opt("/losers_bracket")
    po = {}
    for w in range(start_week, current_week + 1):
        if w == current_week:
            if cur_totals:
                po[str(w)] = {str(rid): pts for rid, pts in cur_totals.items()}
            continue
        _, _, _, tots = sleeper_matchups(league_id, w)
        if tots:
            po[str(w)] = {str(rid): pts for rid, pts in tots.items()}
    return wb, lb, po

NFL_WEEK, NFL_SEASON = current_nfl_week()

def nfl_games(week):
    """Each NFL team's game state this week from ESPN's public scoreboard, raw:
    {team: [state, period, clock_seconds, completed]}. app.js `gameLeft` turns it into
    the fraction of the game still to play. Sleeper abbreviations (ESPN says WSH).
    Empty on failure: every game then reads as not started, which is the old model."""
    try:
        d = fetch_json("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
                       f"?seasontype=2&week={week}&dates={NFL_SEASON}")
    except Exception as e:
        print(f"  scoreboard fetch failed ({e}); live week reads as unplayed")
        return {}
    out = {}
    for e in d.get("events") or []:
        st = e.get("status") or {}
        row = [(st.get("type") or {}).get("state"), st.get("period") or 0,
               st.get("clock") or 0, bool((st.get("type") or {}).get("completed"))]
        for c in (e.get("competitions") or [{}])[0].get("competitors") or []:
            ab = (c.get("team") or {}).get("abbreviation")
            if ab:
                out[{"WSH": "WAS"}.get(ab, ab)] = row
    return out

NFL_GAMES = nfl_games(NFL_WEEK)

# (folder name, sleeper league id, buy-in in dollars). The buy-in is what the
# What to Look For board weights by: a player on the line in The League is worth
# five times one in the Washington league, so a flat per-league sum would rank
# the wrong names to the top.
LEAGUES = [
    ("Password is taco", "1341184676601028608", 100),
    ("Phi Kap Fantasy",  "1389722402430136320", 100),
    ("The League",       "1314860638501076992", 150),
    ("yuH",              "1312276370583220224", 50),
]
ESPN_LEAGUES = [
    {"league_id": "1532688686", "team_id": 9, "season": 2026, "buy_in": 30},
]

ESPN_SLOT_NAMES = {
    0: "QB", 2: "RB", 4: "WR", 6: "TE", 7: "SUPER_FLEX",
    16: "DEF", 17: "K", 20: "BN", 21: "IR", 23: "FLEX",
}
ESPN_PRO_TEAMS = {
    1:"ATL", 2:"BUF", 3:"CHI", 4:"CIN", 5:"CLE", 6:"DAL", 7:"DEN", 8:"DET",
    9:"GB", 10:"TEN", 11:"IND", 12:"KC", 13:"LV", 14:"LAR", 15:"MIA", 16:"MIN",
    17:"NE", 18:"NO", 19:"NYG", 20:"NYJ", 21:"PHI", 22:"ARI", 23:"PIT", 24:"LAC",
    25:"SF", 26:"SEA", 27:"TB", 28:"WAS", 29:"CAR", 30:"JAX", 33:"BAL", 34:"HOU",
}
ESPN_SCORING = {
    3:"pass_yd", 4:"pass_td", 20:"pass_int", 24:"rush_yd", 25:"rush_td",
    42:"rec_yd", 43:"rec_td", 53:"rec", 68:"fum_lost",
    # Kicking, in Sleeper's distance-band vocabulary so the kicker gate can read it.
    80:("fgm_0_19", "fgm_20_29", "fgm_30_39"), 77:"fgm_40_49", 198:"fgm_50_59", 201:"fgm_60p",
    82:("fgmiss_0_19", "fgmiss_20_29", "fgmiss_30_39"), 79:"fgmiss_40_49",
    200:"fgmiss_50_59", 203:"fgmiss_60p", 86:"xpm", 88:"xpmiss",
}
ESPN_POSITIONS = {1:"QB", 2:"RB", 3:"WR", 4:"TE", 5:"K", 16:"DEF"}

with open(ROOT / "players-nfl.json", "r", encoding="utf-8") as f:
    PLAYERS = json.load(f)

def norm_player_name(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    value = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", value, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", value.lower())

PLAYER_IDS_BY_NAME = {}
for pid, player in PLAYERS.items():
    full_name = player.get("full_name") or f"{player.get('first_name') or ''} {player.get('last_name') or ''}".strip()
    key = norm_player_name(full_name)
    if key:
        PLAYER_IDS_BY_NAME.setdefault(key, []).append(pid)

def espn_player_id(player):
    if player.get("defaultPositionId") == 16:
        return ESPN_PRO_TEAMS.get(player.get("proTeamId"))
    candidates = PLAYER_IDS_BY_NAME.get(norm_player_name(player.get("fullName"))) or []
    expected_pos = ESPN_POSITIONS.get(player.get("defaultPositionId"))
    expected_team = ESPN_PRO_TEAMS.get(player.get("proTeamId"))
    for pid in candidates:
        sleeper = PLAYERS[pid]
        positions = set(sleeper.get("fantasy_positions") or []) | {sleeper.get("position")}
        if expected_pos in positions and sleeper.get("team") == expected_team:
            return pid
    for pid in candidates:
        sleeper = PLAYERS[pid]
        if expected_pos in (set(sleeper.get("fantasy_positions") or []) | {sleeper.get("position")}):
            return pid
    return None

def build_espn_league(config):
    league_id, season = config["league_id"], config["season"]
    url = (f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/{season}"
           f"/segments/0/leagues/{league_id}?view=mSettings&view=mTeam&view=mRoster&view=mStandings&view=mMatchup")
    raw = fetch_json(url, timeout=40)

    settings = raw.get("settings") or {}
    roster_settings = settings.get("rosterSettings") or {}
    slot_counts = {int(key): int(value) for key, value in (roster_settings.get("lineupSlotCounts") or {}).items()}
    roster_positions = []
    for slot_id, label in ESPN_SLOT_NAMES.items():
        roster_positions.extend([label] * slot_counts.get(slot_id, 0))

    members = {member.get("id"): member for member in raw.get("members") or []}
    # ESPN posts the whole season's schedule in one array; take only the live
    # matchup period. team_id is the roster_id on this platform, so the map keys
    # line up with the Sleeper side without translation.
    espn_period = ((raw.get("status") or {}).get("currentMatchupPeriod")) or 1
    schedule_settings = settings.get("scheduleSettings") or {}
    regular_periods = int(schedule_settings.get("matchupPeriodCount") or 0)
    espn_opponents, espn_weeks, last_scored = {}, {}, 0
    for game in raw.get("schedule") or []:
        period = game.get("matchupPeriodId")
        home = (game.get("home") or {}).get("teamId")
        away = (game.get("away") or {}).get("teamId")
        if home is None or away is None or not period:
            continue
        # Full regular-season schedule for the season forecast (schedule.js).
        if period <= regular_periods:
            pair = espn_weeks.setdefault(str(period), {})
            pair[str(home)], pair[str(away)] = away, home
            if game.get("winner") in ("HOME", "AWAY", "TIE"):
                last_scored = max(last_scored, period)
        if period == espn_period:
            espn_opponents[home], espn_opponents[away] = away, home
    # ESPN stamps winners overnight. Once every NFL game this week is final, its live
    # totals are the final score, so count the week now instead of waiting a day.
    final_week = {}
    week_over = espn_period < NFL_WEEK or (espn_period == NFL_WEEK and NFL_GAMES
                                           and all(g[3] for g in NFL_GAMES.values()))
    if last_scored < espn_period <= regular_periods and week_over:
        try:
            live = fetch_json(url.split("?")[0] + f"?view=mMatchupScore&scoringPeriodId={espn_period}", timeout=40)
            for game in live.get("schedule") or []:
                if game.get("matchupPeriodId") != espn_period:
                    continue
                h, a = game.get("home") or {}, game.get("away") or {}
                hp, ap = h.get("totalPointsLive"), a.get("totalPointsLive")
                if hp is None or ap is None:
                    raise ValueError("missing live total")
                final_week[h["teamId"]] = (hp, ap)
                final_week[a["teamId"]] = (ap, hp)
            if final_week:
                last_scored = espn_period
                print(f"  ESPN week {espn_period}: all NFL games final, counted from live totals")
        except Exception as e:
            final_week = {}
            print(f"  ESPN week {espn_period} live totals unavailable ({e}); left as ESPN stamped")
    # ESPN's playoff rules in the Sleeper settings vocabulary the forecast reads.
    # Seeding is record then points for; only TOTAL_POINTS_SCORED matches that tiebreak.
    divisions = schedule_settings.get("divisions") or []
    division_count = len(divisions) if len(divisions) > 1 else 0
    playoff_periods = (schedule_settings.get("matchupPeriods") or {}).get(str(regular_periods + 1)) or []
    playoff_week_start = playoff_periods[0] if playoff_periods else regular_periods + 1
    one_week_rounds = (schedule_settings.get("playoffMatchupPeriodLength") == 1
                       and not schedule_settings.get("variablePlayoffMatchupPeriodLength"))
    forecast_unavailable = None
    if schedule_settings.get("playoffSeedingRule") != "TOTAL_POINTS_SCORED":
        forecast_unavailable = "ESPN playoff tiebreaker is not supported by this forecast."
    elif schedule_settings.get("matchupPeriodLength") != 1:
        forecast_unavailable = "Multi-week matchups are not supported by this forecast."
    out_rosters, unmatched = [], []
    for team in sorted(raw.get("teams") or [], key=lambda item: item.get("id", 0)):
        member_id = team.get("primaryOwner") or ((team.get("owners") or [None])[0])
        owner = members.get(member_id) or {}
        owner_id = f"espn-team-{team.get('id')}"
        players, starters, reserve = [], [], []
        for entry in ((team.get("roster") or {}).get("entries") or []):
            espn_player = ((entry.get("playerPoolEntry") or {}).get("player") or {})
            pid = espn_player_id(espn_player)
            if not pid:
                unmatched.append(espn_player.get("fullName") or str(entry.get("playerId")))
                continue
            players.append(pid)
            slot_id = entry.get("lineupSlotId")
            if slot_id == 21:
                reserve.append(pid)
            elif slot_id != 20:
                starters.append(pid)
        record = dict((team.get("record") or {}).get("overall") or {})
        if team.get("id") in final_week:
            mine, theirs = final_week[team["id"]]
            key = "wins" if mine > theirs else "losses" if mine < theirs else "ties"
            record[key] = record.get(key, 0) + 1
            record["pointsFor"] = record.get("pointsFor", 0) + mine
            record["pointsAgainst"] = record.get("pointsAgainst", 0) + theirs
        out_rosters.append({
            "roster_id": team.get("id"), "owner_id": owner_id,
            "owner_name": owner.get("displayName") or owner.get("firstName") or "ESPN owner",
            "team_name": team.get("name") or team.get("abbrev") or f"Team {team.get('id')}",
            "is_me": team.get("id") == config["team_id"],
            "opponent_roster_id": espn_opponents.get(team.get("id")),
            "starters": starters, "players": players, "taxi": [], "reserve": reserve,
            "wins": record.get("wins", 0), "losses": record.get("losses", 0),
            "ties": record.get("ties", 0), "fpts": record.get("pointsFor", 0),
            "fpts_against": record.get("pointsAgainst", 0),
            "division": (team.get("divisionId") or 0) + 1 if division_count else None,
        })

    scoring = {}
    for item in ((settings.get("scoringSettings") or {}).get("scoringItems") or []):
        key = ESPN_SCORING.get(item.get("statId"))
        if key and item.get("points") is not None:
            for k in (key if isinstance(key, tuple) else (key,)):
                scoring[k] = item["points"]
    acquisition = settings.get("acquisitionSettings") or {}
    status = raw.get("status") or {}
    users = [{
        "user_id": team["owner_id"], "display_name": team["owner_name"],
        "team_name": team["team_name"],
    } for team in out_rosters]
    print(f"  ESPN {settings.get('name')}: {len(out_rosters)} teams, "
          f"{sum(len(team['players']) for team in out_rosters)} players, {len(unmatched)} unmatched")
    if unmatched:
        print("    unmatched:", ", ".join(sorted(set(unmatched))))
    return {
        "id": league_id, "name": settings.get("name") or f"ESPN {league_id}",
        "short_name": settings.get("name") or "ESPN", "season": str(season),
        "buy_in": config.get("buy_in"), "week": espn_period,
        "status": "in_season" if status.get("isActive") else "pre_draft",
        "total_rosters": len(out_rosters), "roster_positions": roster_positions,
        "scoring": scoring, "is_superflex": slot_counts.get(7, 0) > 0, "is_idp": False,
        # ESPN carries no Sleeper settings block, so the redraft flag is set here
        # explicitly rather than derived. Both ESPN leagues Trevor runs are redraft.
        "type": 0, "is_dynasty": False, "platform": "espn", "my_team_id": config["team_id"],
        "external_url": f"https://fantasy.espn.com/football/league?leagueId={league_id}&seasonId={season}",
        "playoff_teams": schedule_settings.get("playoffTeamCount"),
        "playoff_week_start": playoff_week_start, "divisions": division_count,
        "playoff_seed_type": 1 if schedule_settings.get("playoffReseed") else 0,
        "playoff_round_type": 0 if one_week_rounds else 1,
        "start_week": 1, "league_average_match": 0, "last_scored_leg": last_scored,
        "forecast_unavailable": forecast_unavailable,
        # build_fantasy_schedule.py copies this into schedule.js; ESPN is not on Sleeper's API.
        "fantasy_schedule": {"playoffStart": playoff_week_start, "medianScoring": False, "weeks": espn_weeks},
        "trade_deadline": None, "taxi_slots": 0, "reserve_slots": slot_counts.get(21, 0),
        "waiver_type": acquisition.get("acquisitionType"),
        "waiver_budget": acquisition.get("acquisitionBudget"),
        "rosters": out_rosters, "users": users, "drafts": [], "traded_picks": [],
        "import_unmatched": unmatched,
    }

# ---- Sleeper Market: rostership + trending adds/drops ----
print("Fetching Sleeper rostership and trending data...")
try:
    research = fetch_json(f"https://api.sleeper.com/players/nfl/research/regular/{SEASON}")
    print(f"  research: {len(research)} player rostership rows")
except Exception as e:
    research = {}; print("  research failed:", e)
try:
    trending_add  = fetch_json("https://api.sleeper.app/v1/players/nfl/trending/add?lookback_hours=168&limit=60")
    trending_drop = fetch_json("https://api.sleeper.app/v1/players/nfl/trending/drop?lookback_hours=168&limit=60")
    print(f"  trending: +{len(trending_add)} adds, -{len(trending_drop)} drops (7-day window)")
except Exception as e:
    trending_add, trending_drop = [], []; print("  trending failed:", e)

# ---- Build slim player dict: only NFL-active or recently-active offensive/IDP positions
KEEP_POS = {"QB","RB","WR","TE","K","DEF","LB","DB","DL","CB","S","DT","DE","NT","FB"}
slim_players = {}
for pid, p in PLAYERS.items():
    pos = p.get("position")
    if pos not in KEEP_POS: continue
    status = p.get("status")
    team = p.get("team")
    fname = p.get("first_name") or ""
    lname = p.get("last_name") or ""
    full = p.get("full_name") or f"{fname} {lname}".strip()
    if not full: continue
    r = research.get(pid) or {}
    slim_players[pid] = {
        "id": pid,
        "name": full,
        "first": fname,
        "last": lname,
        "pos": pos,
        "team": team or "FA",
        "age": p.get("age"),
        "birth_date": p.get("birth_date"),
        "exp": p.get("years_exp"),
        "status": status,
        # Injury fields. The site benches Out/Doubtful/IR/PUP when it builds a
        # starting lineup, so dropping these (as this file used to) meant a
        # sidelined player silently kept counting as a starter.
        "injury_status": p.get("injury_status"),
        "injury_body_part": p.get("injury_body_part"),
        "injury_start_date": p.get("injury_start_date"),
        "injury_notes": p.get("injury_notes"),
        "practice": p.get("practice_participation"),
        "college": p.get("college"),
        "depth": p.get("depth_chart_order"),
        "owned":   r.get("owned"),
        "started": r.get("started"),
    }
    # Only multi-slot players (Travis Hunter: DB and WR) need this; the site maps
    # single sub-positions (DE, CB) to their slot itself. KTC ranks Hunter as a
    # WR, and without it his row never matched his DB Sleeper id and read FA.
    fp = p.get("fantasy_positions") or []
    if len(fp) > 1:
        slim_players[pid]["fantasy_positions"] = fp

# ---- Sleeper market data file: risers/fallers ----
def name_for(pid):
    p = slim_players.get(pid) or PLAYERS.get(pid) or {}
    return p.get("name") or p.get("full_name") or f"[{pid}]"

risers  = [{"player_id": x["player_id"], "count": x["count"], "name": name_for(x["player_id"])} for x in trending_add[:30]]
fallers = [{"player_id": x["player_id"], "count": x["count"], "name": name_for(x["player_id"])} for x in trending_drop[:30]]
import datetime
market = {
    "fetched": datetime.date.today().isoformat(),
    "season": SEASON,
    "risers": risers,
    "fallers": fallers,
}
(SITE_DATA / "sleeper-market.js").write_text(
    "window.SLEEPER_MARKET = " + json.dumps(market, indent=2) + ";\n",
    encoding="utf-8"
)

print(f"slim players: {len(slim_players)}")

# ---- Per-league output
leagues_out = []
for name, lid, buy_in in LEAGUES:
    folder = LEAGUES_DIR / name
    league   = json.loads((folder / "league.json").read_text())
    users    = json.loads((folder / "users.json").read_text())
    rosters  = json.loads((folder / "rosters.json").read_text())
    drafts   = json.loads((folder / "drafts.json").read_text())
    picks    = json.loads((folder / "traded_picks.json").read_text())

    user_by_id = {u["user_id"]: u for u in users}
    opponents, week_starters, week_points, week_totals = sleeper_matchups(lid, NFL_WEEK)

    out_rosters = []
    for r in sorted(rosters, key=lambda x: x.get("roster_id", 0)):
        owner = user_by_id.get(r.get("owner_id") or "", {})
        team_name = (owner.get("metadata", {}) or {}).get("team_name") or owner.get("display_name", f"Roster {r['roster_id']}")
        s = r.get("settings", {}) or {}
        out_rosters.append({
            "roster_id": r["roster_id"],
            "owner_id": r.get("owner_id"),
            "owner_name": owner.get("display_name", ","),
            "team_name": team_name,
            "is_me": r.get("owner_id") == USER_ID,
            "opponent_roster_id": opponents.get(r["roster_id"]),
            "starters": week_starters.get(r["roster_id"]) or r.get("starters") or [],
            "players":  r.get("players")  or [],
            "taxi":     r.get("taxi")     or [],
            "reserve":  r.get("reserve")  or [],
            "wins":   s.get("wins", 0),
            "losses": s.get("losses", 0),
            "ties":   s.get("ties", 0),
            "fpts":   s.get("fpts", 0) + (s.get("fpts_decimal", 0)/100.0),
            "fpts_against": s.get("fpts_against", 0) + (s.get("fpts_against_decimal", 0)/100.0),
            # Max PF (Sleeper "potential points"): The League's rookie draft orders by it.
            "ppts": None if s.get("ppts") is None else s["ppts"] + (s.get("ppts_decimal", 0)/100.0),
            # FAAB spent to date. Sleeper reports what was USED, not what is left,
            # so the league budget has to come along too or the number is unreadable.
            # Dropped until 2026-09-17, which is why the waiver panel could show the
            # market but not your own money.
            "waiver_budget_used": s.get("waiver_budget_used", 0),
            "waiver_position": s.get("waiver_position"),
            # Preserve actual division membership; custom seeding is gated in forecasts.
            "division": s.get("division"),
        })

    # Merge in-progress draft picks into rosters. Sleeper only stamps the roster
    # `players` list when the draft completes; while it's still `drafting`,
    # picks live in /draft/:id/picks but the rosters look stale. Fold them in.
    # IMPORTANT: use a different variable name (draft_picks, not picks) to avoid
    # shadowing the traded_picks list that gets serialized below.
    in_progress = [d for d in drafts if d.get("status") == "drafting"]
    if in_progress:
        for d in in_progress:
            try:
                draft_picks = fetch_json(f"https://api.sleeper.app/v1/draft/{d['draft_id']}/picks")
                print(f"  in-progress draft {d['draft_id']}: {len(draft_picks)} picks merged")
                roster_by_id = {r["roster_id"]: r for r in out_rosters}
                for dp in draft_picks:
                    rid = dp.get("roster_id")
                    pid = dp.get("player_id")
                    if not rid or not pid: continue
                    target = roster_by_id.get(rid)
                    if not target: continue
                    if pid not in target["players"]:
                        target["players"].append(pid)
            except Exception as e:
                print(f"  draft fetch failed: {e}")

    settings = league.get("settings", {})
    pws = settings.get("playoff_week_start") or 15
    wb, lb, po_matchups = (None, None, {})
    if league.get("status") in ("post_season", "complete") or NFL_WEEK >= pws:
        wb, lb, po_matchups = sleeper_playoff_data(lid, pws, NFL_WEEK, week_totals)
    league_out = {
        "id": lid,
        "name": league.get("name", name),
        "short_name": name,
        "buy_in": buy_in,
        "week": NFL_WEEK,
        "season": league.get("season"),
        "status": league.get("status"),
        "total_rosters": league.get("total_rosters"),
        "roster_positions": league.get("roster_positions", []),
        "scoring": league.get("scoring_settings", {}),
        "is_superflex": "SUPER_FLEX" in (league.get("roster_positions") or []),
        "is_idp": any(p.startswith("IDP") or p in ("LB","DB","DL") for p in (league.get("roster_positions") or [])),
        "type": settings.get("type"),
        # Sleeper settings.type: 2 = dynasty, 1 = keeper, 0 = redraft. The site
        # gates every pick / future-value / age-curve surface on this flag, so a
        # missing type reads as dynasty rather than silently stripping the UI.
        "is_dynasty": settings.get("type") != 0,
        "playoff_teams": settings.get("playoff_teams"),
        # The title simulator's bracket and the rest-of-season sum both end at the
        # title game: playoff_week_start plus one week per round.
        "playoff_week_start": settings.get("playoff_week_start"),
        # Forecast coverage gates read actual completed weeks and league rules.
        "last_scored_leg": settings.get("last_scored_leg"),
        "divisions": settings.get("divisions") or 0,
        "playoff_seed_type": settings.get("playoff_seed_type"),
        "playoff_round_type": settings.get("playoff_round_type"),
        "start_week": settings.get("start_week"),
        "league_average_match": settings.get("league_average_match"),
        "trade_deadline": settings.get("trade_deadline"),
        # Taxi/IR slot counts and the waiver rule gate two dynasty questions the
        # roster arrays alone cannot answer: what a young-asset stash actually
        # costs, and what a free-agent claim costs. waiver_type 2 means FAAB.
        "taxi_slots": settings.get("taxi_slots"),
        "reserve_slots": settings.get("reserve_slots"),
        "waiver_type": settings.get("waiver_type"),
        "waiver_budget": settings.get("waiver_budget"),
        "rosters": out_rosters,
        # The week in progress: who started, what each player has scored so far, and
        # each NFL game's clock. championshipRun blends these into the current week,
        # so a mid-week run and a between-weeks run are the same run.
        # No scores (a failed matchups read) means no live week: clocks alone would lock
        # every kicked-off player at zero.
        "live_week": {"week": NFL_WEEK, "games": NFL_GAMES,
                      "rosters": {str(rid): {"starters": week_starters.get(rid) or [], "pts": week_points.get(rid) or {}, "points": week_totals.get(rid)}
                                  for rid in {r["roster_id"] for r in out_rosters}}} if week_points else None,
        "winners_bracket": wb,
        "losers_bracket": lb,
        "playoff_matchups": po_matchups or None,
        # Past weeks fetched in this run are final; the current week is not.
        "playoff_final_weeks": sorted(int(w) for w in (po_matchups or {}) if int(w) < NFL_WEEK),
        "users": [{"user_id": u["user_id"], "display_name": u.get("display_name"), "team_name": (u.get("metadata") or {}).get("team_name"), "avatar": u.get("avatar")} for u in users],
        "drafts": [{"draft_id": d["draft_id"], "type": d.get("type"), "status": d.get("status"), "season": d.get("season"), "start_time": d.get("start_time"), "draft_order": d.get("draft_order", {}), "settings": d.get("settings", {})} for d in drafts],
        "traded_picks": picks,
    }
    leagues_out.append(league_out)

for config in ESPN_LEAGUES:
    leagues_out.append(build_espn_league(config))

(SITE_DATA / "leagues.js").write_text(
    "window.LEAGUES = " + json.dumps(leagues_out, indent=2) + ";\n"
    + f'window.MY_USER_ID = "{USER_ID}";\n'
    + f'window.MY_USERNAME = "{USERNAME}";\n',
    encoding="utf-8"
)
# Null fields are left out: the site reads a missing field and a null the same way,
# and spelling the nulls out was 43% of the file.
(SITE_DATA / "players.js").write_text(
    "window.PLAYERS = " + json.dumps({pid: {k: v for k, v in p.items() if v is not None}
                                      for pid, p in slim_players.items()}, separators=(",",":")) + ";\n",
    encoding="utf-8"
)
print(f"wrote leagues.js ({(SITE_DATA / 'leagues.js').stat().st_size:,} bytes)")

# Sleeper stamps W-L and points-for a day or two after a week ends, so every refresh
# scores the finished weeks it has not stamped yet (ESPN posts its own finals above).
# Fails closed: on any error leagues.js keeps Sleeper's own numbers and the step exits 2.
try:
    import apply_live_week
    apply_live_week.main()
except Exception as e:  # noqa: BLE001
    # leagues.js above is complete with Sleeper's own records; only the catch-up
    # failed. Say so and fail the step, so the refresh reports PARTIAL, not success.
    print(f"PARTIAL: finished-week catch-up failed ({type(e).__name__}: {e}); "
          "leagues.js holds Sleeper's own records", file=sys.stderr)
    sys.exit(2)
print(f"wrote players.js ({(SITE_DATA / 'players.js').stat().st_size:,} bytes)")
