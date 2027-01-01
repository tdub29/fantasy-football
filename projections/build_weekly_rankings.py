"""Build the weekly comparison data used by the player rankings table.

Sleeper supplies PPR projections for weeks 1 through 18. The current-week row also
combines price-adjusted BettingPros and Polymarket US player props, PrizePicks
lines, Sleeper fills, FantasyPros ECR,
and Jacob Gibbs' isolated weekly ranking (expert id 1576).

Usage:
    python projections/build_weekly_rankings.py
    python projections/build_weekly_rankings.py --week 4
    python projections/build_weekly_rankings.py --self-check
"""
import argparse
import csv
import datetime
import io
import json
import math
import os
import pathlib
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

import devig
from fetch_season_props import KEY as BETTINGPROS_KEY


HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
OUT = ROOT / "site" / "data" / "weekly-rankings.js"
PLAYERS_PATH = ROOT / "players-nfl.json"
PRIZEPICKS_PATH = HERE / "prizepicks-nfl-weekly-lines.json"
PRIZEPICKS_STATS = {"Pass Yards": "pass_yd", "Rush Yards": "rush_yd",
                   "Receiving Yards": "rec_yd", "Receptions": "rec"}
# K and DEF are here because two leagues START them (Washington and Phi Kap
# both roster a K and a DEF slot), and Sleeper projects both: measured
# 2026-09-16, week 3 carried 34 kickers and 32 defenses with pts_ppr. Leaving
# them out priced 2 of 10 starting slots at zero in those leagues.
# IDP is here for the same reason K and DEF are: yuH starts two IDP_FLEX
# slots, and without these positions in the weekly file the whole IDP half of
# that roster had no rest-of-season value at all. Sleeper projects them
# (week 3 carried LB 110, DB 127, DL 63, DT 60, DE 35, CB 36).
OFF_POS = {"QB", "RB", "WR", "TE", "K", "DEF",
           "LB", "DB", "DL", "CB", "S", "DT", "DE", "NT", "EDGE", "IDL"}
IDP_POS = {"LB", "DB", "DL", "CB", "S", "DT", "DE", "NT", "EDGE", "IDL"}
DEF_STAT_KEYS = ("pts_allow", "yds_allow", "sack", "int", "fum_rec",
                 "ff", "def_td", "st_td", "safe", "blk_kick")
DEFAULT_YUH_IDP_SCORING = {
    "idp_tkl_solo": 1.0, "idp_tkl_ast": 0.5, "idp_tkl": 0.0,
    "idp_tkl_loss": 1.0, "idp_qb_hit": 1.0, "idp_sack": 3.0,
    "idp_sack_yd": 0.1, "idp_pass_def": 3.0, "idp_int": 5.0,
    "idp_int_ret_yd": 0.1, "idp_ff": 3.0, "idp_fum_rec": 3.0,
    "idp_fum_ret_yd": 0.1, "idp_def_td": 6.0, "idp_safe": 3.0,
    "idp_blk_kick": 3.0,
}
WEEKS = range(1, 19)
SCORE_KEYS = ("pass_yd", "pass_td", "pass_int", "rush_yd", "rush_td",
              "rec", "rec_yd", "rec_td", "fum_lost", "pass_2pt", "rush_2pt", "rec_2pt")

BETTINGPROS_API = "https://api.bettingpros.com/v3"
BETTINGPROS_MARKETS = {
    101: "pass_int", 102: "pass_td", 103: "pass_yd", 104: "rec",
    105: "rec_yd", 107: "rush_yd",
}
# Players expected out Rest Of Season (ROS). Sleeper projection API often projects
# phantom points in later weeks for players on IR. Overwrite to None from start_week onward.
OUT_ROS_PLAYERS = {
    "4881": 9,  # Lamar Jackson
}


def load_out_ros_players(current_week):
    out_map = dict(OUT_ROS_PLAYERS)
    if PLAYERS_PATH.exists():
        try:
            players_db = json.loads(PLAYERS_PATH.read_text(encoding="utf-8"))
            for pid, pl in players_db.items():
                if pl.get("injury_status") == "IR":
                    part = (pl.get("injury_body_part") or "").lower()
                    notes = (pl.get("injury_notes") or "").lower()
                    if any(x in part for x in ("acl", "achilles", "fracture")) or "surgery" in notes or "season" in notes:
                        if pid not in out_map:
                            out_map[pid] = current_week
        except Exception as exc:
            print(f"Warning: could not inspect players-nfl.json for IR players: {exc}")
    return out_map
GIBBS_EXPERT_ID = 1576
# The analysts whose own board gets a column, kept separate from the consensus.
# ECR is an average and an average cannot disagree with itself; these can. Add one
# by appending a row here, nothing in the site needs editing: the table renders a
# column per entry off payload["trackedExperts"]. IDs come from the Experts view
# (#experts) or the directory embedded in the FantasyPros rankings page.
# `ros` asks for his rest-of-season board too, which most of them do not publish.
# `scoring` is "PPR" unless the entry says otherwise. "auto" probes each scoring and
# takes whichever board he submitted most recently, because the same expert id serves
# one board per scoring and an analyst only keeps his own format current.
TRACKED_EXPERTS = [
    {"key": "gibbs",  "id": GIBBS_EXPERT_ID, "name": "Jacob Gibbs",  "label": "J. Gibbs", "ros": True,
     "scoring": "auto"},
    {"key": "winks",  "id": 7666,            "name": "Hayden Winks", "label": "Winks"},
    {"key": "harmon", "id": 747,             "name": "Matt Harmon",  "label": "Harmon"},
    {"key": "mader",  "id": 3468,            "name": "Daniel Mader", "label": "Mader"},
]

# FantasyPros serves two tiers behind the same consensus-rankings endpoint, and the
# key decides which. A personal public-tier key comes back limit=10 with
# public_api_limited=true, so RB11 onward simply does not exist for us. The key the
# site ships to every browser is not limited: measured 2026-09-12, week 1 PPR, the
# same URL returned 10 players on the personal key and 82 on this one, both with
# total_experts=1 for expert 1576. It is published in the public rankings bundle at
# cdn.fantasypros.com/assets/js/min/pages/rankings/bundle-*.js as the apiKey passed
# to the api.fantasypros.com client, so this is the same request the page itself
# makes. The personal key stays as the fallback below, capped but real.
FANTASYPROS_WEB_KEY = "zjxN52G3lP4fORpHRftGI2mTU8cTwxVNvkjByM3j"
NFL_SCHEDULE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
NFL_TEAM_ALIASES = {"JAC": "JAX", "LA": "LAR", "WSH": "WAS"}


def load_dotenv():
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_json(url, headers=None, timeout=20, attempts=3):
    request_headers = {"User-Agent": "Mozilla/5.0 FantasyHub/1.0", "Accept": "application/json"}
    request_headers.update(headers or {})
    req = urllib.request.Request(url, headers=request_headers)
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.5 * (attempt + 1))


def weekly_games(season, week, source_text=None):
    """Current-week opponent and kickoff by team, normalized to site abbreviations."""
    if source_text is None:
        req = urllib.request.Request(NFL_SCHEDULE_URL, headers={"User-Agent": "Mozilla/5.0 FantasyHub/1.0"})
        with urllib.request.urlopen(req, timeout=20) as response:
            source_text = response.read().decode("utf-8")
    games = {}
    eastern = ZoneInfo("America/New_York")
    for row in csv.DictReader(io.StringIO(source_text)):
        if row.get("season") != str(season) or row.get("game_type") != "REG" or row.get("week") != str(week):
            continue
        away = NFL_TEAM_ALIASES.get(row.get("away_team"), row.get("away_team"))
        home = NFL_TEAM_ALIASES.get(row.get("home_team"), row.get("home_team"))
        if not away or not home:
            continue
        kickoff = None
        try:
            local = datetime.datetime.strptime(
                f'{row["gameday"]} {row["gametime"]}', "%Y-%m-%d %H:%M"
            ).replace(tzinfo=eastern)
            kickoff = local.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        except (KeyError, TypeError, ValueError):
            pass
        games[away] = {"opp": home, "home": False, "kickoff": kickoff}
        games[home] = {"opp": away, "home": True, "kickoff": kickoff}
    return games


def check_games(games, week):
    """Refuse to publish a board whose matchups are empty or one-sided."""
    assert games, f"no week {week} games in the nflverse schedule"
    assert len(games) >= 24, f"week {week}: only {len(games)} teams scheduled"
    for team, g in games.items():
        back = games.get(g["opp"])
        assert back and back["opp"] == team and back["home"] != g["home"],             f"week {week}: {team} vs {g['opp']} is not mirrored"


def norm(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    value = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", value, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", value.lower())


def ppr_score(stats):
    if not stats:
        return None
    get = lambda key: stats.get(key, 0) or 0
    total = (get("pass_yd") * 0.04 + get("pass_td") * 4 - get("pass_int")
             + get("rush_yd") * 0.1 + get("rush_td") * 6 + get("rec")
             + get("rec_yd") * 0.1 + get("rec_td") * 6 - get("fum_lost") * 2
             + (get("pass_2pt") + get("rush_2pt") + get("rec_2pt")) * 2)
    return round(total, 1)


def load_yuh_idp_scoring():
    """Read yuH IDP weights from Leagues/yuH/league.json, with locked fallback."""
    scoring = dict(DEFAULT_YUH_IDP_SCORING)
    lj = ROOT / "Leagues" / "yuH" / "league.json"
    if lj.exists():
        try:
            raw = (json.loads(lj.read_text(encoding="utf-8")).get("scoring_settings") or {})
            for k in DEFAULT_YUH_IDP_SCORING:
                if raw.get(k) is not None:
                    scoring[k] = float(raw[k])
        except Exception as exc:
            print(f"Warning: could not read yuH league scoring: {exc}")
    return scoring


def yuh_idp_score(stats, scoring=None):
    """Score Sleeper IDP component stats under yuH rules; add any offense PPR."""
    if not stats:
        return None
    weights = scoring or DEFAULT_YUH_IDP_SCORING
    if not any(stats.get(k) is not None for k in weights):
        return None
    total = sum(float(stats.get(k) or 0.0) * float(w) for k, w in weights.items())
    if any(stats.get(k) is not None for k in SCORE_KEYS):
        total += ppr_score(stats) or 0.0
    return round(total, 1)


def extract_def_stats(stats):
    """Capture Sleeper D/ST component stats (PA, YA, sacks, INT, FR, FF, TD, etc)."""
    if not stats:
        return None
    out = {k: round(float(stats[k]), 2) for k in DEF_STAT_KEYS if stats.get(k) is not None}
    return out or None


def current_nfl_state():
    state = get_json("https://api.sleeper.app/v1/state/nfl")
    season = int(state.get("season") or datetime.date.today().year)
    week = max(1, min(18, int(state.get("week") or 1)))
    return season, week


def sleeper_projections(season, current_week=1):
    players = {}
    current_stats = {}
    out_ros = load_out_ros_players(current_week)
    yuh_scoring = load_yuh_idp_scoring()
    for week in WEEKS:
        url = f"https://api.sleeper.app/projections/nfl/{season}/{week}?season_type=regular"
        rows = get_json(url)
        for row in rows if isinstance(rows, list) else []:
            player = row.get("player") or {}
            pid = str(row.get("player_id") or player.get("player_id") or "")
            pos = player.get("position") or row.get("position")
            stats = row.get("stats") or {}
            if not pid or pos not in OFF_POS:
                continue
            if pid in out_ros and week >= out_ros[pid]:
                continue
            if pos in IDP_POS:
                pts = yuh_idp_score(stats, yuh_scoring)
                if pts is None and stats.get("pts_ppr") is not None:
                    pts = round(float(stats["pts_ppr"]), 1)
            else:
                pts = round(float(stats["pts_ppr"]), 1) if stats.get("pts_ppr") is not None else None
            if pts is None:
                continue
            entry = players.setdefault(pid, {
                "id": pid,
                "name": " ".join(x for x in (player.get("first_name"), player.get("last_name")) if x).strip(),
                "pos": pos,
                "team": row.get("team") or player.get("team"),
                "sleeper": [None] * 18,
            })
            entry["sleeper"][week - 1] = pts
            if pos == "DEF" and week == current_week:
                def_stats = extract_def_stats(stats)
                if def_stats:
                    entry["defStats"] = def_stats
            current_stats[(pid, week)] = {key: stats[key] for key in SCORE_KEYS if stats.get(key) is not None}
        time.sleep(0.08)
    return players, current_stats


def player_name_index(players):
    index = {}
    for pid, player in players.items():
        index.setdefault(norm(player.get("name")), []).append(pid)
    return index


def resolve_player(index, players, name, pos=None, team=None):
    candidates = index.get(norm(name), [])
    if len(candidates) == 1:
        return candidates[0]
    for pid in candidates:
        player = players[pid]
        if pos and player.get("pos") != pos:
            continue
        if team and player.get("team") and player.get("team") != team:
            continue
        return pid
    return None


def bettingpros_props(season, week):
    headers = {"x-api-key": BETTINGPROS_KEY}
    props, page = [], 1
    while True:
        url = f"{BETTINGPROS_API}/props?sport=NFL&season={season}&week={week}&limit=200&page={page}"
        payload = get_json(url, headers=headers)
        props.extend(payload.get("props") or [])
        total_pages = int((payload.get("_pagination") or {}).get("total_pages") or 1)
        if page >= total_pages:
            break
        page += 1
        time.sleep(0.25)
    return props


VEGAS_SOURCE = "BettingPros"
ODDS_API_MARKETS = {"player_pass_interceptions": 101, "player_pass_tds": 102, "player_pass_yds": 103,
                    "player_receptions": 104, "player_reception_yds": 105, "player_rush_yds": 107}


def odds_api_props(week):
    """BettingPros shape from The Odds API, for days its feed lags the books (week 15: 0 props
    while 9 books had lines). Median line across books, median odds at that line.
    Cached per week for 36h: one pull costs ~190 of the 500 monthly free credits."""
    import statistics
    from fetch_odds_api import KEYFILE
    cache = ROOT / ".agents" / "artifacts" / "vegas-refresh" / f"odds-api-props-w{week}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < 36 * 3600:
        return json.loads(cache.read_text(encoding="utf-8"))
    key = os.environ.get("ODDS_API_KEY") or (KEYFILE.read_text(encoding="utf-8").strip() if KEYFILE.exists() else "")
    if not key:
        return []
    base = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
    horizon = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=8)).isoformat()
    lines = {}
    for event in get_json(f"{base}/events?apiKey={key}"):
        if event["commence_time"] > horizon:
            continue
        odds = get_json(f"{base}/events/{event['id']}/odds?apiKey={key}&regions=us,us_dfs"
                        f"&markets={','.join(ODDS_API_MARKETS)}&oddsFormat=american")
        for book in odds.get("bookmakers", []):
            for market in book["markets"]:
                pair = {}
                for o in market["outcomes"]:
                    pair.setdefault((o["description"], o.get("point")), {})[o["name"]] = o["price"]
                for (name, point), sides in pair.items():
                    if point is not None and "Over" in sides and "Under" in sides:
                        lines.setdefault((name, market["key"]), []).append((point, sides["Over"], sides["Under"]))
    props = []
    for (name, market), rows in lines.items():
        line = statistics.median_low([r[0] for r in rows])
        at = [r for r in rows if r[0] == line]
        props.append({"market_id": ODDS_API_MARKETS[market], "participant": {"name": name},
                      "over": {"consensus_line": line, "consensus_odds": statistics.median_low([r[1] for r in at])},
                      "under": {"consensus_line": line, "consensus_odds": statistics.median_low([r[2] for r in at])}})
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(props), encoding="utf-8")
    return props


POLYMARKET_API = "https://gateway.polymarket.us/v1/events/slug"
POLYMARKET_TYPES = {
    "football_player_passing_yards": "pass_yd",
    "football_player_passing_touchdowns": "pass_td",
    "football_player_interceptions_thrown": "pass_int",
    "football_player_rushing_yards": "rush_yd",
    "football_player_receiving_yards": "rec_yd",
    "football_player_receptions": "rec",
    "football_player_touchdowns": "any_td",
    "football_player_fantasy_points_ppr": "ppr_line",
}
# A wide quote on a 10% touchdown chance has no usable midpoint, so this is tighter than yardage.
MAX_TD_SPREAD = 0.10


def split_any_td(mean, pos, sleeper):
    """Any-scorer touchdowns (never passing) as rushing and receiving, in Sleeper's mix."""
    rush, rec = (max(0.0, sleeper.get(k) or 0.0) for k in ("rush_td", "rec_td"))
    share = rush / (rush + rec) if rush + rec else float(pos in {"QB", "RB"})
    return {k: v for k, v in (("rush_td", mean * share), ("rec_td", mean * (1 - share))) if v}


def polymarket_weekly(players, games, week):
    """Quote-backed upcoming full-game Polymarket US props and PPR references."""
    now = datetime.datetime.now(datetime.timezone.utc)
    eastern = ZoneInfo("America/New_York")
    index = player_name_index(players)
    out_ros = load_out_ros_players(week)
    selected = {}
    accepted = []
    errors = []
    requests = successes = requested_games = rejected = 0

    def team_code(value):
        value = str(value or "").upper()
        return NFL_TEAM_ALIASES.get(value, value)

    def timestamp(value):
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))

    def american(probability):
        return (-100 * probability / (1 - probability) if probability >= 0.5
                else 100 * (1 - probability) / probability)

    for home, game in games.items():
        if not game.get("home") or not game.get("kickoff"):
            continue
        kickoff = timestamp(game["kickoff"])
        if kickoff <= now:
            continue
        away = game["opp"]
        expected = {away, home}
        date = kickoff.astimezone(eastern).date().isoformat()
        slug = f"nfl-{away.lower()}-{home.lower()}-{date}"
        slugs = [slug]
        if "JAX" in expected:
            slugs.append(slug.replace("-jax-", "-jac-"))
        requested_games += 1
        event = None
        for candidate in slugs:
            requests += 1
            try:
                # A secondary source outage cannot spend the entire daily refresh budget.
                event = get_json(f"{POLYMARKET_API}/{candidate}", timeout=5, attempts=1).get("event")
                slug = candidate
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and candidate != slugs[-1]:
                    continue
                errors.append({"slug": candidate, "reason": f"HTTP {exc.code}"})
            except Exception as exc:
                errors.append({"slug": candidate, "reason": type(exc).__name__})
                break
        if not isinstance(event, dict) or not event:
            if not any(error["slug"] in slugs for error in errors):
                errors.append({"slug": slug, "reason": "missing event"})
            continue
        try:
            teams = {str(t["id"]): team_code(t.get("abbreviation")) for t in event["teams"]}
            valid_event = (event.get("slug") == slug and set(teams.values()) == expected
                           and timestamp(event.get("startTime") or event.get("startDate")) == kickoff
                           and event.get("active") is True and event.get("closed") is False
                           and event.get("hidden") is False and not event.get("liveStartTime")
                           and event.get("period") in (None, "", "NS"))
        except (KeyError, TypeError, ValueError):
            valid_event = False
        if not valid_event:
            errors.append({"slug": slug, "reason": "event identity, kickoff or pregame status mismatch"})
            continue
        markets = event.get("markets")
        if not isinstance(markets, list):
            errors.append({"slug": slug, "reason": "missing market list"})
            continue
        successes += 1
        for market in markets:
            if not isinstance(market, dict):
                rejected += 1
                continue
            stat = POLYMARKET_TYPES.get(market.get("sportsMarketType"))
            if not stat:
                continue
            meta = market.get("metadata") or {}
            if not isinstance(meta, dict):
                rejected += 1
                continue
            line_slug = market.get("slug") or ""
            label = str(meta.get("lineLabel") or "")
            sides = market.get("marketSides") or []
            try:
                bid = float(market["bestBidQuote"]["value"])
                ask = float(market["bestAskQuote"]["value"])
                line = float(market["line"])
                threshold_match = re.search(r"-gte(\d+(?:[.p]\d+)?)$", line_slug)
                quoted_threshold = (float(threshold_match.group(1).replace("p", "."))
                                    if threshold_match else None)
                valid = (
                    market.get("active") is True and market.get("closed") is False
                    and market.get("hidden") is False and market.get("status") == "MARKET_STATUS_OPEN"
                    and market.get("period") in (None, "", "FULL_GAME")
                    and line_slug.startswith(f"astatc-{slug}-")
                    and timestamp(market["gameStartTime"]) == kickoff
                    and math.isfinite(bid) and math.isfinite(ask) and 0 < bid <= ask < 1
                    and ask - bid <= 0.20 + 1e-9
                    and math.isfinite(line) and line > 0 and quoted_threshold == line
                    and len(sides) == 2 and {str(side.get("description")).lower() for side in sides} == {"yes", "no"}
                    and any(side.get("long") is True and str(side.get("description")).lower() == "yes" for side in sides)
                )
                if stat != "ppr_line":
                    valid = valid and line.is_integer() and label == f"{line:g}+"
                # Every rung above 1+ is a longshot; the 1+ price alone sets the mean.
                if stat == "any_td":
                    valid = valid and line == 1 and ask - bid <= MAX_TD_SPREAD + 1e-9
            except (KeyError, TypeError, ValueError, AttributeError):
                valid = False
            if not valid:
                rejected += 1
                continue
            side_teams = {team_code((side.get("team") or {}).get("abbreviation"))
                          for side in sides if (side.get("team") or {}).get("abbreviation")}
            metadata_team = teams.get(str(meta.get("teamId")))
            if len(side_teams) > 1 or (metadata_team and side_teams and metadata_team not in side_teams):
                rejected += 1
                continue
            team = metadata_team or next(iter(side_teams), None)
            name = meta.get("playerName")
            if not isinstance(name, str):
                rejected += 1
                continue
            eligible = [
                pid for pid in index.get(norm(name), [])
                if players[pid].get("pos") in {"QB", "RB", "WR", "TE"}
                and team_code(players[pid].get("team")) == team and team in expected
                and out_ros.get(pid, 19) > week
            ]
            if len(eligible) != 1:
                rejected += 1
                continue
            pid = eligible[0]
            midpoint = (bid + ask) / 2
            quote = {"line": line, "lineLabel": label, "yesProbability": round(midpoint, 4),
                     "bid": bid, "ask": ask, "slug": line_slug}
            if stat != "ppr_line":
                mean, _, method = devig.market_mean(
                    "rec_td" if stat == "any_td" else stat, line - 0.5, american(midpoint), american(1 - midpoint))
                if mean is None or not math.isfinite(mean) or method == "line-only":
                    rejected += 1
                    continue
                quote["mean"] = mean
            key = (pid, stat)
            priority = (abs(midpoint - 0.5), ask - bid, line, line_slug)
            accepted.append((pid, stat))
            if key not in selected or priority < selected[key][0]:
                selected[key] = (priority, quote)

    stats, fantasy, provenance = {}, {}, {}
    for (pid, stat), (_, quote) in selected.items():
        if stat == "ppr_line":
            fantasy[pid] = quote
        else:
            stats.setdefault(pid, {})[stat] = quote["mean"]
            if stat == "any_td":
                quote["lineLabel"] = "1+ touchdown, rushing or receiving"
                provenance.setdefault(pid, {}).update(rush_td=quote, rec_td=quote)
            else:
                provenance.setdefault(pid, {})[stat] = quote
    report = {
        "available": bool(selected), "fetchedAt": now.isoformat(timespec="seconds"),
        "requestedGames": requested_games, "successfulGames": successes, "requests": requests,
        "errors": errors, "acceptedMarkets": len(accepted),
        "acceptedStatMarkets": sum(stat != "ppr_line" for _, stat in accepted),
        "acceptedPprMarkets": sum(stat == "ppr_line" for _, stat in accepted),
        "rejectedMarkets": rejected, "matchedPlayers": len({pid for pid, _ in accepted}),
        "selectedComponents": sum(map(len, stats.values())), "fantasyPlayers": len(fantasy),
    }
    return stats, fantasy, provenance, report


def prizepicks_weekly(players, games, from_file=None):
    """Import a full-game board; never carry a prior game's props into this week."""
    path = pathlib.Path(from_file) if from_file else PRIZEPICKS_PATH
    if not path.exists():
        return {}, {}, {"available": False, "players": 0}
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if from_file:
        included = {(r["type"], r["id"]): r.get("attributes", {})
                    for r in doc.get("included", [])}
        rows = []
        for row in doc.get("data", []):
            a, rel = row.get("attributes", {}), row.get("relationships", {})
            ref = lambda key: (rel.get(key, {}).get("data") or {}).get("id")
            p = included.get(("new_player", ref("new_player")), {})
            duration = included.get(("duration", ref("duration")), {})
            if (ref("league") != "9" or duration.get("name") != "Full"
                    or p.get("combo") or a.get("is_promo")
                    or a.get("odds_type") != "standard"
                    or a.get("allowed_wager_types") != "under_or_over"
                    or a.get("in_game") or a.get("is_live")
                    or a.get("status") != "pre_game"):
                continue
            if a.get("stat_type") not in {*PRIZEPICKS_STATS, "Fantasy Score"}:
                continue
            rows.append({"player": p.get("name") or p.get("display_name"),
                         "team": p.get("team"), "pos": p.get("position"),
                         "stat_type": a.get("stat_type"), "line": a.get("line_score"),
                         "start_time": a.get("start_time"), "odds_type": "standard"})
        doc = {"league": "9", "importedAt": datetime.datetime.now(datetime.timezone.utc)
               .isoformat(timespec="seconds"), "rows": rows}
    # Older parser exports lacked the promotion/duration filters. Do not reuse them.
    if not doc.get("importedAt") or str(doc.get("league")) != "9":
        return {}, {}, {"available": False, "players": 0, "reason": "no validated import"}
    index = player_name_index(players)
    values, accepted, rejected, unmatched = {}, [], 0, set()
    for row in doc.get("rows", []):
        team = NFL_TEAM_ALIASES.get(row.get("team"), row.get("team"))
        game = games.get(team) or {}
        try:
            kickoff = datetime.datetime.fromisoformat(row["start_time"])
            expected = datetime.datetime.fromisoformat(game["kickoff"].replace("Z", "+00:00"))
            line = float(row["line"])
            valid = (kickoff == expected and math.isfinite(line) and line >= 0
                     and row.get("odds_type") == "standard"
                     and row.get("pos") in {"QB", "RB", "WR", "TE"})
        except (KeyError, TypeError, ValueError):
            valid = False
        if not valid:
            rejected += 1
            continue
        pid = resolve_player(index, players, row.get("player"), row.get("pos"), team)
        if not pid:
            unmatched.add(row.get("player"))
            continue
        # Player, position and team must all agree, including unique-name matches.
        if players[pid].get("pos") != row.get("pos") or NFL_TEAM_ALIASES.get(
                players[pid].get("team"), players[pid].get("team")) != team:
            unmatched.add(row.get("player"))
            continue
        stat = PRIZEPICKS_STATS.get(row.get("stat_type"))
        key = (pid, stat or row.get("stat_type"))
        if key in values and values[key] != line:
            raise ValueError(f"Conflicting PrizePicks lines for {row['player']} {key[1]}")
        values[key] = line
        accepted.append(row)
    stats, fantasy = {}, {}
    for (pid, stat), value in values.items():
        if stat == "Fantasy Score":
            fantasy[pid] = value
        elif stat in SCORE_KEYS:
            stats.setdefault(pid, {})[stat] = value
    if from_file:
        if not stats:
            raise ValueError("PrizePicks import has no matching current-week stat lines")
        doc["rows"] = accepted
        doc["count"] = len(accepted)
        doc["importReport"] = {"rejectedRows": rejected, "unmatched": sorted(unmatched)}
        PRIZEPICKS_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                                  encoding="utf-8")
    report = {} if from_file else doc.get("importReport", {})
    return stats, fantasy, {"available": bool(stats), "players": len(stats),
                            "fantasyPlayers": len(fantasy), "importedAt": doc.get("importedAt"),
                            "rejectedRows": rejected + report.get("rejectedRows", 0),
                            "unmatched": sorted(unmatched | set(report.get("unmatched", [])))}


def vegas_projection(props, players, sleeper_stats, week, pp_stats=None, component_sources=None, pm_stats=None):
    index = player_name_index(players)
    market_stats = {}
    for prop in props:
        stat = BETTINGPROS_MARKETS.get(prop.get("market_id"))
        if not stat:
            continue
        participant = prop.get("participant") or {}
        player = participant.get("player") or {}
        name = participant.get("name") or player.get("name")
        pid = resolve_player(index, players, name, player.get("position"), player.get("team"))
        if not pid:
            continue
        over, under = prop.get("over") or {}, prop.get("under") or {}
        line = over.get("consensus_line")
        if line is None:
            line = under.get("consensus_line")
        if line is None:
            line = over.get("line")
        mean, _, _ = devig.market_mean(stat, line, over.get("consensus_odds"), under.get("consensus_odds"))
        if mean is not None:
            market_stats.setdefault(pid, {})[stat] = mean

    # Players with a secondary market line can also get a market estimate.
    # A touchdown price alone is not enough to call the rest of a row a market read.
    for pid, stats in (pm_stats or {}).items():
        if set(stats) - {"any_td"}:
            market_stats.setdefault(pid, {})

    # A player PrizePicks prices and BettingPros does not still gets a market read.
    # Measured 2026-09-16, week 2: 196 projections against 187 from consensus alone,
    # so the board is mostly overlap and its real contribution is per-stat fills on
    # players both sources carry, not new names.
    for pid in (pp_stats or {}):
        market_stats.setdefault(pid, {})

    # Every market projection borrows something, so a bare "this row borrows"
    # flag marks all 247 of them and says nothing. What matters is how much of
    # the projected total came from Sleeper rather than from a real line: a QB
    # borrowing two-point conversions is still a market read, a WR borrowing
    # rec_td is Sleeper wearing a market label.
    projections, borrowed, borrowed_share, components = {}, {}, {}, {}
    for pid, stats in market_stats.items():
        filled = dict(stats)
        origins = {key: VEGAS_SOURCE for key in stats}
        fills = []
        sleeper = sleeper_stats.get((pid, week)) or {}
        pm = dict((pm_stats or {}).get(pid) or {})
        # An open scorer quote can outlive a player's weekly participation projection.
        # Only replace the touchdown fill when Sleeper still projects in-game production.
        if (sleeper and pm.get("any_td") is not None
                and not {"rush_td", "rec_td"} & filled.keys()):
            # Both keys are set so a Sleeper fill cannot add touchdowns on top of the total.
            pm.update({"rush_td": 0.0, "rec_td": 0.0},
                      **split_any_td(pm["any_td"], (players.get(pid) or {}).get("pos"), sleeper))
        for key in SCORE_KEYS:
            if key not in filled and pm.get(key) is not None:
                filled[key] = pm[key]
                origins[key] = "Polymarket US"
        pp = (pp_stats or {}).get(pid) or {}
        for key in SCORE_KEYS:
            if key not in filled and pp.get(key) is not None:
                filled[key] = pp[key]
                origins[key] = "PrizePicks"
        for key in SCORE_KEYS:
            if key not in filled and sleeper.get(key) is not None:
                filled[key] = sleeper[key]
                fills.append(key)
                origins[key] = "Sleeper"
        if component_sources is not None:
            component_sources[pid] = origins
        points = ppr_score(filled)
        if points is not None:
            # The market half includes consensus, Polymarket US and PrizePicks. Counting a
            # PrizePicks line as a Sleeper borrow would understate real market
            # coverage, which is the number the table uses to flag a soft row.
            market_only = ppr_score({k: v for k, v in filled.items() if k not in fills}) or 0.0
            projections[pid] = points
            borrowed[pid] = fills
            borrowed_share[pid] = round(max(0.0, points - market_only) / points, 3) if points else 0.0
            # The stat line the total was built from. Without it the Vegas column
            # is a number with no way to audit which market produced it, so a bad
            # line and a real edge look identical.
            components[pid] = {k: round(v, 2) for k, v in filled.items() if v}
    return projections, borrowed, borrowed_share, components


def board_stamp(season, week, expert_id, rank_type, scoring, api_key=FANTASYPROS_WEB_KEY,
                position="RB"):
    """When that expert last submitted this board, or None if he has no such board.

    One cheap probe of a single position. FantasyPros stamps every position of a
    submission within seconds of each other, so RB answers "when did he last
    touch this board" for the whole board.
    """
    params = {"position": position, "type": rank_type, "scoring": scoring,
              "week": 0 if rank_type == "ros" else week, "experts": "available",
              "sport": "NFL", "filters": f"{expert_id}:{expert_id}"}
    url = (f"https://api.fantasypros.com/public/v2/json/nfl/{season}"
           f"/consensus-rankings?{urllib.parse.urlencode(params)}")
    try:
        payload = get_json(url, headers={
            "x-api-key": api_key, "Origin": "https://www.fantasypros.com",
            "Referer": "https://www.fantasypros.com/"})
    except Exception:
        return None
    if int(payload.get("total_experts") or 0) != 1 or not (payload.get("players") or []):
        return None
    return payload.get("last_updated_ts")


def freshest_scoring(season, week, expert_id, rank_type, options=("PPR", "HALF")):
    """Which scoring holds this expert's LIVE board, with the stamps that decided it.

    The same expert id serves a separate board per scoring and an analyst only
    keeps the one his outlet publishes current. Jacob Gibbs publishes half-PPR
    (CBS/SportsLine), so his PPR mirror lags: measured 2026-09-19, his ROS PPR
    board was stamped 9/15 and carried Bijan RB1 / Gibbs RB2 / Jacobs RB12, while
    his half board was stamped 9/18 and carried Gibbs RB1 / Jacobs RB51. Pulling
    PPR because the league is PPR quietly bought a three-day-old board and the
    wrong RB1. Probing is one request per scoring and it self-corrects the week
    he switches, which hardcoding HALF would not.
    """
    stamps = {s: board_stamp(season, week, expert_id, rank_type, s) for s in options}
    dated = {s: ts for s, ts in stamps.items() if ts}
    if not dated:
        return options[0], stamps
    return max(dated, key=dated.get), stamps


def fantasypros_rankings(season, week, players, expert_id=None, api_key=None,
                         rank_type="weekly", allow_empty=False, scoring="PPR"):
    """Weekly or rest-of-season ECR, or one expert's board when expert_id is given.

    Tries the site's own uncapped key first and falls back to the personal
    public-tier key, which returns the top 10 per position and nothing else.

    rank_type "ros" is the rest-of-season board. It is a DIFFERENT and much
    smaller expert pool than the weekly one (4 of 11 available experts publish
    one, measured 2026-09-15) and it is not rebuilt daily, so the returned meta
    carries the board's own timestamp. A rest-of-season rank quietly two weeks
    old outranks nothing; read `staleDays` before trusting it.

    allow_empty is for a board that is legitimately absent rather than broken:
    Jacob Gibbs publishes a weekly board and no rest-of-season one, so his ROS
    column is expected to be empty and must not fail the build. It lights up on
    its own the week he starts publishing.
    """
    if api_key is None:
        last_error = "FANTASYPROS_API_KEY is not set"
        for candidate in (FANTASYPROS_WEB_KEY, os.environ.get("FANTASYPROS_API_KEY")):
            if not candidate:
                continue
            try:
                return fantasypros_rankings(season, week, players, expert_id, api_key=candidate,
                                            rank_type=rank_type, allow_empty=allow_empty,
                                            scoring=scoring)
            except Exception as exc:
                last_error = f"key ending {candidate[-4:]}: {exc}"
                print(f"  fantasypros: {last_error}, trying the next one")
        return {}, {"available": False, "reason": str(last_error), "unmatched": 0,
                    "rankType": rank_type, "scoring": scoring}
    index = player_name_index(players)
    rankings = {}
    unmatched = 0
    limit_per_position = None
    api_limited = False
    # The board is only as fresh as its STALEST position, so keep both ends.
    stamps = []
    expert_counts = []
    headers = {
        "x-api-key": api_key,
        # The uncapped key is the browser client's, and the API checks the origin.
        "Origin": "https://www.fantasypros.com",
        "Referer": "https://www.fantasypros.com/",
    }
    for pos in ("QB", "RB", "WR", "TE"):
        params = {"position": pos, "type": rank_type, "scoring": scoring,
                  # The rest-of-season board is not a week, and FantasyPros
                  # answers it as week 0.
                  "week": 0 if rank_type == "ros" else week,
                  "experts": "available", "sport": "NFL"}
        if expert_id is not None:
            # FantasyPros silently ignores one id here. Repeating the id forces
            # expert-only mode and is confirmed by total_experts=1 in the response.
            params["filters"] = f"{expert_id}:{expert_id}"
        query = urllib.parse.urlencode(params)
        url = f"https://api.fantasypros.com/public/v2/json/nfl/{season}/consensus-rankings?{query}"
        payload = get_json(url, headers=headers)
        if expert_id is not None:
            returned_ids = set(re.findall(r"\d+", str(payload.get("filters") or "")))
            if allow_empty and int(payload.get("total_experts") or 0) == 0:
                # He has no board of this type. Not a failure, just nothing to show.
                continue
            if int(payload.get("total_experts") or 0) != 1 or returned_ids != {str(expert_id)}:
                raise RuntimeError(f"FantasyPros did not isolate expert {expert_id}")
        if payload.get("total_experts") is not None:
            expert_counts.append(int(payload["total_experts"]))
        if payload.get("last_updated_ts"):
            stamps.append(int(payload["last_updated_ts"]))
        if payload.get("limit") is not None:
            limit_per_position = int(payload["limit"])
        api_limited = api_limited or bool(payload.get("public_api_limited"))
        for row in payload.get("players") or []:
            name = row.get("player_name") or row.get("name")
            team = row.get("player_team_id") or row.get("team")
            pid = resolve_player(index, players, name, pos, team)
            if not pid:
                unmatched += 1
                continue
            rank = row.get("rank_ecr")
            if rank is not None:
                rankings[pid] = int(round(float(rank)))
        time.sleep(0.15)
    if not rankings:
        if allow_empty:
            return {}, {"available": False, "rankType": rank_type, "expertId": expert_id,
                        "scoring": scoring, "unmatched": 0,
                        "reason": f"no {rank_type} {scoring} board published"}
        # An empty board is how a rejected key looks once the HTTP layer is happy,
        # so raise rather than let the caller record honest-looking zero coverage.
        raise RuntimeError(f"FantasyPros returned no ranked players for {rank_type} week {week}")
    oldest = min(stamps) if stamps else None
    return rankings, {
        "available": True, "limited": api_limited, "rankType": rank_type,
        # Which scoring this board came from. A half-PPR board in a PPR table is
        # readable, but only if the column says so.
        "scoring": scoring,
        "limitPerPosition": limit_per_position, "unmatched": unmatched,
        "expertId": expert_id, "keySource": "web" if api_key == FANTASYPROS_WEB_KEY else "personal",
        # Timestamps are the board's, not ours. A fresh pipeline run does not
        # make a two-week-old rest-of-season board current.
        "updatedTs": oldest,
        "updated": datetime.datetime.fromtimestamp(oldest).date().isoformat() if oldest else None,
        "newestTs": max(stamps) if stamps else None,
        "staleDays": round((time.time() - oldest) / 86400, 1) if oldest else None,
        # The ROS consensus is 4 experts deep against roughly 30 on the weekly
        # board, so the same "ECR" label hides a much thinner sample.
        "experts": min(expert_counts) if expert_counts else None,
    }


def self_check():
    assert ppr_score({"pass_yd": 250, "pass_td": 2, "rush_yd": 30, "pass_int": 1}) == 20.0
    params = urllib.parse.urlencode({"filters": f"{GIBBS_EXPERT_ID}:{GIBBS_EXPERT_ID}"})
    assert "filters=1576%3A1576" in params
    fake_players = {"1": {"name": "Test Player", "pos": "WR", "team": "SEA"}}
    fake_prop = [{
        "market_id": 105,
        "participant": {"name": "Test Player", "player": {"position": "WR", "team": "SEA"}},
        "over": {"consensus_line": 69.5, "consensus_odds": -110},
        "under": {"consensus_line": 69.5, "consensus_odds": -110},
    }]
    sleeper = {("1", 1): {"rec": 5, "rec_td": 0.4}}
    projected, borrowed, share, parts = vegas_projection(fake_prop, fake_players, sleeper, 1)
    assert projected["1"] == 14.3 and set(borrowed["1"]) == {"rec", "rec_td"}
    # The components have to reconcile to the total, or the table would show a
    # stat line that does not add up to the number beside it.
    assert parts["1"] == {"rec_yd": 69.5, "rec": 5, "rec_td": 0.4}, parts["1"]
    assert abs(ppr_score(parts["1"]) - projected["1"]) < 0.05
    # A PrizePicks line outranks the Sleeper fill for the same stat and does not
    # count against market coverage; consensus still outranks PrizePicks.
    _, borrowed2, share2, parts2 = vegas_projection(
        fake_prop, fake_players, sleeper, 1, {"1": {"rec_td": 0.9, "rec_yd": 10.0}})
    assert parts2["1"]["rec_td"] == 0.9, parts2["1"]
    assert parts2["1"]["rec_yd"] == 69.5, "consensus must win over a PrizePicks line"
    assert set(borrowed2["1"]) == {"rec"}, borrowed2["1"]
    assert share2["1"] < share["1"], (share2["1"], share["1"])
    # An any-scorer price replaces both Sleeper touchdown fills and keeps their mix.
    mixed = {("1", 1): {"rec": 5, "rec_td": 0.3, "rush_td": 0.1}}
    sources = {}
    total, borrowed3, _, parts3 = vegas_projection(
        fake_prop, fake_players, mixed, 1, None, sources, {"1": {"any_td": 0.8}, "2": {"any_td": 0.5}})
    assert parts3["1"]["rec_td"] == 0.6 and parts3["1"]["rush_td"] == 0.2, parts3["1"]
    assert set(borrowed3["1"]) == {"rec"} and sources["1"]["rec_td"] == "Polymarket US"
    assert set(total) == {"1"}, "a touchdown price alone must not create a Vegas row"
    assert split_any_td(0.4, "WR", {}) == {"rec_td": 0.4} and split_any_td(0.4, "QB", {}) == {"rush_td": 0.4}
    # 69.5 receiving yards is the only real line, worth 7.0 of 14.3 points once
    # ppr_score rounds. The rest, 5 receptions plus 0.4 receiving TDs, is
    # borrowed, so just over half this "market" projection is actually Sleeper.
    assert abs(share["1"] - 0.510) < 0.002, share["1"]
    # The uncapped key has to stay the first one tried or the cap comes straight back.
    assert FANTASYPROS_WEB_KEY and len(FANTASYPROS_WEB_KEY) == 40
    # ROS is week 0 on their side. Sending the real week silently returns the
    # WEEKLY board under a ros label, which is the failure that looks fine.
    for rank_type, week, expected in (("ros", 7, 0), ("weekly", 7, 7)):
        assert (0 if rank_type == "ros" else week) == expected
    # An expert's board exists once per scoring and only one of them is kept
    # current, so "freshest wins" has to survive a tie, a missing board, and the
    # case where the DEFAULT scoring is the stale one. That last case is the real
    # bug: Gibbs' PPR mirror answers happily and is three days behind.
    real = globals()["board_stamp"]
    try:
        stamps = {("PPR", 1789501542), ("HALF", 1789763629)}
        globals()["board_stamp"] = lambda *a, **k: dict(stamps)[a[4] if len(a) > 4 else k["scoring"]]
        assert freshest_scoring(2026, 0, 1576, "ros")[0] == "HALF"
        globals()["board_stamp"] = lambda *a, **k: {"PPR": 2, "HALF": None}[a[4] if len(a) > 4 else k["scoring"]]
        assert freshest_scoring(2026, 0, 1576, "ros")[0] == "PPR"
        globals()["board_stamp"] = lambda *a, **k: None
        # Nobody published anything: fall back to the first option rather than
        # crashing a build over a column.
        assert freshest_scoring(2026, 0, 1576, "ros")[0] == "PPR"
    finally:
        globals()["board_stamp"] = real
    sample = (
        "season,game_type,week,gameday,gametime,away_team,home_team\n"
        "2026,REG,2,2026-09-20,13:00,WSH,LA\n"
    )
    games = weekly_games(2026, 2, sample)
    assert games["WAS"] == {"opp": "LAR", "home": False, "kickoff": "2026-09-20T17:00:00Z"}
    assert games["LAR"] == {"opp": "WAS", "home": True, "kickoff": "2026-09-20T17:00:00Z"}
    # IDP scoring uses yuH settings instead of Sleeper's generic pts_ppr (~0.5),
    # and DEF preserves component projections (pts_allow, sack, int, fum_rec).
    cashman_stats = {
        "idp_tkl_solo": 4.33, "idp_tkl_ast": 3.46, "idp_sack": 0.4,
        "idp_sack_yd": 0.69, "idp_tkl_loss": 0.58, "idp_qb_hit": 0.29,
        "idp_pass_def": 0.17, "idp_fum_rec": 0.06, "pts_ppr": 0.52,
    }
    assert yuh_idp_score(cashman_stats) == 8.9, yuh_idp_score(cashman_stats)
    assert yuh_idp_score({"pts_ppr": 0.52}) is None
    def_stats = extract_def_stats({"pts_allow": 17.5, "yds_allow": 294.4, "sack": 2.94, "int": 0.89, "fum_rec": 0.68, "def_td": 0.21})
    assert def_stats == {"pts_allow": 17.5, "yds_allow": 294.4, "sack": 2.94, "int": 0.89, "fum_rec": 0.68, "def_td": 0.21}, def_stats
    try:
        check_games({"WAS": games["WAS"]}, 2)
        raise RuntimeError("check_games accepted a one-sided schedule")
    except AssertionError:
        pass
    print("weekly rankings self-check ok")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--week", type=int)
    parser.add_argument("--prizepicks-file", help="import a browser-saved NFL projections JSON")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        return

    load_dotenv()
    season, current_week = current_nfl_state()
    if args.week is not None:
        current_week = max(1, min(18, args.week))
    games = weekly_games(season, current_week)
    check_games(games, current_week)
    print(f"NFL schedule: week {current_week}, {len(games)} teams")

    print(f"Sleeper weekly projections: {season} weeks 1-18")
    players, stats = sleeper_projections(season, current_week)
    print(f"  {len(players)} offensive players")

    print(f"BettingPros props: week {current_week}")
    props = bettingpros_props(season, current_week)
    if not props:
        global VEGAS_SOURCE
        try:
            props = odds_api_props(current_week)
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"  The Odds API unavailable ({getattr(exc, 'code', type(exc).__name__)}); continuing with independent markets")
        if props:
            VEGAS_SOURCE = "Sportsbooks"
        print(f"  BettingPros empty; The Odds API books: {len(props)} props")
    pm_stats, pm_fantasy, pm_provenance, pm_meta = polymarket_weekly(players, games, current_week)
    pp_stats, pp_fantasy, pp_meta = prizepicks_weekly(players, games, args.prizepicks_file)
    vegas_sources = {}
    vegas, vegas_borrowed, vegas_borrowed_share, vegas_components = vegas_projection(
        props, players, stats, current_week, pp_stats, vegas_sources, pm_stats)
    pm_used = {pid: origins for pid, origins in vegas_sources.items()
               if pid in vegas and "Polymarket US" in origins.values()}
    pm_meta.update({
        "addedComponents": sum(list(origins.values()).count("Polymarket US") for origins in pm_used.values()),
        "addedComponentPlayers": len(pm_used),
        "addedPlayers": sum(pid not in pp_stats and VEGAS_SOURCE not in origins.values()
                            for pid, origins in pm_used.items()),
    })
    print(f"  Polymarket US: {pm_meta['successfulGames']}/{pm_meta['requestedGames']} games, "
          f"{pm_meta['acceptedMarkets']} accepted markets, {pm_meta['matchedPlayers']} players, "
          f"{pm_meta['addedComponents']} components for {pm_meta['addedComponentPlayers']} players, "
          f"{pm_meta['addedPlayers']} new Vegas players")
    print(f"  {len(props)} props, "
          f"{len(vegas)} player point projections; PrizePicks stats for {len(pp_stats)} players")

    try:
        ecr, ecr_meta = fantasypros_rankings(season, current_week, players)
    except Exception as exc:
        print(f"  FantasyPros unavailable: {exc}")
        ecr, ecr_meta = {}, {"available": False, "reason": str(exc)[:160], "unmatched": 0}

    # One board per tracked analyst. A single one failing is his column going
    # blank, not the build dying and taking the other three with it.
    tracked, tracked_meta, tracked_scoring = {}, {}, {}
    for spec in TRACKED_EXPERTS:
        scoring = spec.get("scoring", "PPR")
        if scoring == "auto":
            scoring, stamps = freshest_scoring(season, current_week, spec["id"], "weekly")
            print(f"  {spec['name']} weekly: {scoring} is his live board "
                  + ", ".join(f"{s}={datetime.date.fromtimestamp(ts).isoformat() if ts else 'none'}"
                              for s, ts in stamps.items()))
        tracked_scoring[spec["key"]] = scoring
        try:
            tracked[spec["key"]], tracked_meta[spec["key"]] = fantasypros_rankings(
                season, current_week, players, spec["id"], allow_empty=True, scoring=scoring)
        except Exception as exc:
            print(f"  FantasyPros {spec['name']} unavailable: {exc}")
            tracked[spec["key"]] = {}
            tracked_meta[spec["key"]] = {"available": False, "reason": str(exc)[:160],
                                         "unmatched": 0, "expertId": spec["id"],
                                         "scoring": scoring}
    gibbs, gibbs_meta = tracked.get("gibbs", {}), tracked_meta.get("gibbs", {})

    # Rest of season. A separate board, a separate expert pool, and its own
    # staleness: it answers "who do I want for the remaining weeks", which is the
    # question every trade and every start/sit past this Sunday actually asks.
    try:
        ros, ros_meta = fantasypros_rankings(season, 0, players, rank_type="ros")
    except Exception as exc:
        print(f"  FantasyPros ROS unavailable: {exc}")
        ros, ros_meta = {}, {"available": False, "reason": str(exc)[:160], "unmatched": 0,
                             "rankType": "ros"}
    # He started publishing a rest-of-season board in week 2. allow_empty keeps a
    # missing one a blank column instead of a failed build, and the scoring probe
    # is what stops the column from quietly showing his abandoned PPR mirror
    # instead of the half-PPR board he actually maintains.
    gibbs_ros_scoring, gibbs_ros_stamps = freshest_scoring(season, 0, GIBBS_EXPERT_ID, "ros")
    print(f"  Jacob Gibbs ROS: {gibbs_ros_scoring} is his live board, "
          + ", ".join(f"{s}={datetime.date.fromtimestamp(ts).isoformat() if ts else 'none'}"
                      for s, ts in gibbs_ros_stamps.items()))
    try:
        gibbs_ros, gibbs_ros_meta = fantasypros_rankings(
            season, 0, players, GIBBS_EXPERT_ID, rank_type="ros", allow_empty=True,
            scoring=gibbs_ros_scoring)
    except Exception as exc:
        print(f"  FantasyPros Gibbs ROS unavailable: {exc}")
        gibbs_ros, gibbs_ros_meta = {}, {"available": False, "reason": str(exc)[:160],
                                         "unmatched": 0, "rankType": "ros",
                                         "expertId": GIBBS_EXPERT_ID,
                                         "scoring": gibbs_ros_scoring}
    # Both stamps, so the site can say WHY it is showing a half-PPR board in a PPR
    # table rather than leaving that as a mystery to re-derive by hand.
    gibbs_ros_meta["scoringStamps"] = {
        s: (datetime.date.fromtimestamp(ts).isoformat() if ts else None)
        for s, ts in gibbs_ros_stamps.items()}

    output_players = []
    for pid, player in players.items():
        row = dict(player)
        row["vegas"] = vegas.get(pid)
        row["vegasBorrowed"] = vegas_borrowed.get(pid, [])
        # Per-stat expected values behind row["vegas"], so the table can show
        # the components and mark which of them were Sleeper fills.
        row["vegasStats"] = vegas_components.get(pid)
        row["vegasStatSources"] = vegas_sources.get(pid, {})
        row["prizepicksFantasy"] = pp_fantasy.get(pid)
        row["polymarketProps"] = pm_provenance.get(pid, {})
        row["polymarketFantasy"] = pm_fantasy.get(pid)
        # Share of the Vegas projection that came from Sleeper fills, 0 to 1.
        row["vegasBorrowedShare"] = vegas_borrowed_share.get(pid)
        row["ecr"] = ecr.get(pid)
        # Per-analyst ranks. `gibbs` stays a top-level alias because the sort
        # keys and the player card already read it by that name.
        row["experts"] = {k: v.get(pid) for k, v in tracked.items() if v.get(pid) is not None}
        row["gibbs"] = gibbs.get(pid)
        row["ros"] = ros.get(pid)
        row["gibbsRos"] = gibbs_ros.get(pid)
        output_players.append(row)
    output_players.sort(key=lambda p: (p["pos"], -(p["sleeper"][current_week - 1] or -999), p["name"]))

    payload = {
        "season": season,
        "currentWeek": current_week,
        "scoring": "PPR",
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "games": games,
        "sources": {
            "schedule": "nflverse current NFL schedule, kickoff converted from Eastern to UTC",
            "vegas": "Full-PPR estimate from price-adjusted BettingPros consensus (or sportsbook fallback), then Polymarket US quotes (including each player's 1+ touchdown price), current-game standard PrizePicks lines, and Sleeper fills. Direct Polymarket US PPR and PrizePicks fantasy-score lines are separate market references.",
            "sleeper": "Sleeper weekly pts_ppr (offense/K/DEF), yuH IDP scoring (IDP), and D/ST component projections",
            "ecr": "FantasyPros weekly expert consensus rankings",
            "gibbs": f"FantasyPros weekly {tracked_scoring.get('gibbs', 'PPR')} ranking for Jacob Gibbs, expert {GIBBS_EXPERT_ID}",
            "experts": "FantasyPros weekly ranking, one isolated analyst board per tracked expert, each in the scoring that analyst keeps current",
            "ros": "FantasyPros rest-of-season PPR expert consensus rankings",
            "gibbsRos": f"FantasyPros rest-of-season {gibbs_ros_scoring} ranking for Jacob Gibbs, expert {GIBBS_EXPERT_ID}, when he publishes one",
        },
        "coverage": {
            "sleeperPlayers": len(output_players), "bettingProsProps": len(props),
            "vegasPlayers": len(vegas),
            "prizepicks": pp_meta, "polymarket": pm_meta,
            "ecrPlayers": len(ecr), "gibbsPlayers": len(gibbs),
            "rosPlayers": len(ros), "gibbsRosPlayers": len(gibbs_ros),
            "ecr": ecr_meta, "gibbs": gibbs_meta, "ros": ros_meta, "gibbsRos": gibbs_ros_meta,
        },
        # What the table renders a column for, so adding an analyst is a builder
        # change and not a site change.
        "trackedExperts": [
            {**{k: spec[k] for k in ("key", "id", "name", "label")},
             "scoring": tracked_scoring.get(spec["key"], "PPR"),
             "players": len(tracked.get(spec["key"]) or {}),
             "meta": tracked_meta.get(spec["key"]) or {}}
            for spec in TRACKED_EXPERTS
        ],
        "players": output_players,
    }
    OUT.write_text("window.WEEKLY_RANKINGS = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"  FantasyPros ECR {len(ecr)}; "
          + ", ".join(f"{spec['name']} {len(tracked.get(spec['key']) or {})}"
                      for spec in TRACKED_EXPERTS))
    print(f"  FantasyPros ROS {len(ros)} (as of {ros_meta.get('updated')}, "
          f"{ros_meta.get('staleDays')}d old, {ros_meta.get('experts')} experts), "
          f"Gibbs ROS {len(gibbs_ros)} ({gibbs_ros_scoring}, as of "
          f"{gibbs_ros_meta.get('updated')})")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
