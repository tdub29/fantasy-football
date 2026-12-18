"""Build position SOS from schedule plus defense-vs-position results.

Early in a season the prior season is pooled in by games played, as a baseline. Once a
defense has CURRENT_ONLY_AFTER games this season, last season is dropped: a defense's
personnel and scheme turn over, so by midseason last year's results only add noise. The current Sleeper
week defines the cutoff, so a Thursday game never leaks into a week that is still
being played.

Opponent adjustment:
Computes Points Allowed Over Expected (PAOE) for each defense and position using
a leave-one-out opponent baseline (points scored by that offense's position across
other games). This distinguishes shutdown defenses from defenses that merely
faced weak offensive schedules.

Inputs:
  historical/player_stats/week_{prior_season}.csv (if available, else derived/def_vs_pos.csv)
  nflverse current-season weekly player stats, with local-file fallback
  site/data/sos.js and site/data/weekly-rankings.js

DEF (team defense) is the mirror: the opponent is an offense, rated by the DST fantasy
points defenses score against it (sacks, takeaways, return and defensive TDs, safeties,
blocks, points-allowed tiers), with the same leave-one-out opponent adjustment.

Emits site/data/sos-grid.js (window.SOS_GRID).
"""
import csv
import io
import json
import pathlib
import sys
import urllib.request
from collections import defaultdict

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
SITE = ROOT / "site" / "data"
HISTORICAL = ROOT / "historical"
DVP = HISTORICAL / "derived" / "def_vs_pos.csv"
POSITIONS = ["QB", "RB", "WR", "TE"]
CURRENT_STATS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_week_{season}.csv"
)
# def_vs_pos uses nflverse codes; schedule uses Sleeper-style codes.
ENV_TO_NFLVERSE = {"LAR": "LA"}
NFLVERSE_TO_ENV = {"LA": "LAR"}

sys.path.insert(0, str(HISTORICAL))
from build_def_vs_pos import offense_points_ppr  # noqa: E402


def load_js(path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


def load_context():
    schedule = load_js(SITE / "sos.js")["teams"]
    weekly = load_js(SITE / "weekly-rankings.js")
    season = int(weekly["season"])
    completed_week = max(0, int(weekly.get("currentWeek") or 1) - 1)
    return schedule, season, completed_week


def current_rows(season):
    """Fetch current stats, falling back to last local nflverse snapshot."""
    try:
        request = urllib.request.Request(
            CURRENT_STATS_URL.format(season=season),
            headers={"User-Agent": "Mozilla/5.0 FantasyHub/1.0"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode("utf-8-sig")
        return list(csv.DictReader(io.StringIO(text))), "nflverse live weekly stats"
    except Exception as exc:
        local = HISTORICAL / "player_stats" / f"week_{season}.csv"
        if not local.exists():
            print(f"current DvP unavailable ({exc}); using prior season only")
            return [], "prior season only"
        with local.open(encoding="utf-8-sig") as source:
            return list(csv.DictReader(source)), f"local {local.name} fallback"


def compute_season_paoe(rows, season, through_week):
    """
    Computes Points Allowed Over Expected (PAOE) for each defense and position in a given season.
    Returns:
      deltas: (def_team, pos) -> list of deltas (actual - leave-one-out expected)
      pos_league_avg: pos -> float
      team_games_count: int
    """
    game_pos = defaultdict(lambda: {'pts': 0.0, 'def': ''})
    def_game = defaultdict(lambda: {'pts': 0.0, 'off': ''})
    team_games = set()

    for r in rows:
        if r.get("season_type") != "REG":
            continue
        try:
            row_season = int(r.get("season") or 0)
            week = int(r.get("week") or 0)
        except Exception:
            continue
        if row_season != season or not (1 <= week <= through_week):
            continue
        pos = (r.get("position") or "").upper()
        if pos not in POSITIONS:
            continue
        off = r.get("recent_team") or r.get("team_abbr") or r.get("team")
        defe = r.get("opponent_team")
        if not off or not defe:
            continue
        defe = NFLVERSE_TO_ENV.get(defe, defe)
        off = NFLVERSE_TO_ENV.get(off, off)

        pts = offense_points_ppr(r)
        game_pos[(off, week, pos)]['pts'] += pts
        game_pos[(off, week, pos)]['def'] = defe
        def_game[(defe, week, pos)]['pts'] += pts
        def_game[(defe, week, pos)]['off'] = off
        team_games.add((defe, week))

    off_pos_totals = defaultdict(lambda: {'pts': 0.0, 'games': 0})
    for (off, week, pos), data in game_pos.items():
        off_pos_totals[(off, pos)]['pts'] += data['pts']
        off_pos_totals[(off, pos)]['games'] += 1

    pos_league_totals = defaultdict(lambda: {'pts': 0.0, 'games': 0})
    for (off, pos), data in off_pos_totals.items():
        if data['games'] > 0:
            pos_league_totals[pos]['pts'] += data['pts'] / data['games']
            pos_league_totals[pos]['games'] += 1
    pos_league_avg = {
        p: (pos_league_totals[p]['pts'] / pos_league_totals[p]['games'] if pos_league_totals[p]['games'] else 0.0)
        for p in POSITIONS
    }

    def_deltas = defaultdict(list)
    for (defe, week, pos), data in def_game.items():
        off = data['off']
        actual = data['pts']
        tot_pts = off_pos_totals[(off, pos)]['pts']
        tot_games = off_pos_totals[(off, pos)]['games']
        if tot_games > 1:
            expected = (tot_pts - actual) / (tot_games - 1)
        else:
            expected = pos_league_avg[pos]
        def_deltas[(defe, pos)].append(actual - expected)

    return def_deltas, pos_league_avg, len(team_games)


# Sleeper default DST scoring. Points-allowed tiers by the opponent's final score.
PA_TIERS = ((0, 10), (6, 7), (13, 4), (20, 1), (27, 0), (34, -1))


def dst_points(row, pa):
    """DST fantasy points for one team-game from an nflverse stats_team_week row."""
    f = lambda k: float(row.get(k) or 0)
    pts = (f("def_sacks") + 2 * f("def_interceptions") + 2 * f("fumble_recovery_opp")
           + 6 * (f("def_tds") + f("special_teams_tds")) + 2 * f("def_safeties")
           + 2 * (f("def_punt_blocks") + f("def_fg_blocks") + f("def_pat_blocks")))
    return pts + next((v for cap, v in PA_TIERS if pa <= cap), -4)


def dst_paoe(season, through_week):
    """(offense, 'DEF') -> per-game list of DST points scored against that offense minus
    the defense's own leave-one-out average. Positive = offense is generous to DSTs."""
    sys.path.insert(0, str(HERE))
    import build_split_cube as cube
    t = cube.read("stats_team", f"stats_team_week_{season}.parquet")
    g = cube.read("schedules", "games.parquet")
    t = t[(t["season"] == season) & (t["season_type"] == "REG") & (t["week"] <= through_week)]
    g = g[(g["season"] == season) & g["home_score"].notna()]
    allowed = {}
    for r in g.itertuples():
        allowed[(r.home_team, int(r.week))] = float(r.away_score)
        allowed[(r.away_team, int(r.week))] = float(r.home_score)
    games = []  # (defense, offense, pts)
    for r in t.to_dict("records"):
        pa = allowed.get((r["team"], int(r["week"])))
        if pa is None:
            continue
        games.append((NFLVERSE_TO_ENV.get(r["team"], r["team"]),
                      NFLVERSE_TO_ENV.get(r["opponent_team"], r["opponent_team"]), dst_points(r, pa)))
    by_def = defaultdict(list)
    for d, _, p in games:
        by_def[d].append(p)
    league = sum(p for _, _, p in games) / len(games) if games else 0.0
    deltas = defaultdict(list)
    for d, o, p in games:
        n = len(by_def[d])
        expected = (sum(by_def[d]) - p) / (n - 1) if n > 1 else league
        deltas[(o, "DEF")].append(p - expected)
    return deltas, league, len(games)


CURRENT_ONLY_AFTER = 6


def blend(prior_deltas, curr_deltas):
    """Per-game deltas to rate from: this season alone once it has enough games."""
    return curr_deltas if len(curr_deltas) >= CURRENT_ONLY_AFTER else prior_deltas + curr_deltas


def pooled_dst(season, through_week):
    prior, prior_avg, _ = dst_paoe(season - 1, 18)
    curr, curr_avg, n_curr = dst_paoe(season, through_week) if through_week else ({}, 0.0, 0)
    base = curr_avg if n_curr else prior_avg
    fpa, paoe = {}, {}
    for key in set(prior) | set(curr):
        d = blend(prior.get(key, []), curr.get(key, []))
        paoe[key] = sum(d) / len(d)
        fpa[key] = base + paoe[key]
    return fpa, paoe


def pooled_dvp(history_rows, live_rows, season, through_week):
    prior_years = sorted({
        int(row["season"]) for row in history_rows
        if row.get("season", "").isdigit() and int(row["season"]) < season
    })
    if not prior_years:
        raise ValueError(f"no completed DvP season before {season}")
    prior_season = prior_years[-1]

    prior_csv = HISTORICAL / "player_stats" / f"week_{prior_season}.csv"
    is_real_history = history_rows and any(r.get("def_team") in ("ARI", "KC", "SF", "BAL") for r in history_rows)
    if prior_csv.exists() and is_real_history:
        with prior_csv.open(encoding="utf-8-sig") as f:
            prior_rows = list(csv.DictReader(f))
        deltas_prior, league_avg_prior, _ = compute_season_paoe(prior_rows, prior_season, 18)
    else:
        prior_totals = defaultdict(float)
        prior_counts = defaultdict(int)
        for row in history_rows:
            if int(row["season"]) == prior_season and row["opp_pos"] in POSITIONS:
                prior_totals[row["opp_pos"]] += float(row["fp_ppr_total"])
                prior_counts[row["opp_pos"]] += int(row["games"])
        league_avg_prior = {p: (prior_totals[p] / prior_counts[p] if prior_counts[p] else 0.0) for p in POSITIONS}
        deltas_prior = defaultdict(list)
        for row in history_rows:
            if int(row["season"]) == prior_season and row["opp_pos"] in POSITIONS:
                g = int(row["games"])
                delta = float(row.get("fp_ppr_per_g") or (float(row["fp_ppr_total"]) / g)) - league_avg_prior[row["opp_pos"]]
                deltas_prior[(row["def_team"], row["opp_pos"])] = [delta] * g

    deltas_curr, league_avg_curr, current_team_games = compute_season_paoe(live_rows, season, through_week)
    base_league_avg = league_avg_curr if current_team_games > 0 else league_avg_prior

    pooled_fpa = {}
    pooled_paoe = {}
    all_teams = set([t for t, p in deltas_prior] + [t for t, p in deltas_curr])

    for pos in POSITIONS:
        for team in all_teams:
            d = blend(deltas_prior.get((team, pos), []), deltas_curr.get((team, pos), []))
            if d:
                avg_delta = sum(d) / len(d)
            else:
                avg_delta = 0.0
            pooled_paoe[(team, pos)] = avg_delta
            pooled_fpa[(team, pos)] = base_league_avg[pos] + avg_delta

    return pooled_fpa, pooled_paoe, prior_season, current_team_games


def build_payload(schedule, history_rows, live_rows, season, through_week, source, dst=None):
    fpa, paoe, prior_season, current_team_games = pooled_dvp(
        history_rows, live_rows, season, through_week
    )
    if dst is not None:
        fpa.update(dst[0])
        paoe.update(dst[1])
    positions = POSITIONS + (["DEF"] if dst is not None else [])
    rank = {}
    for pos in positions:
        teams = sorted(
            {team for team, player_pos in fpa if player_pos == pos},
            key=lambda team: (fpa[(team, pos)], team),
        )
        for number, team in enumerate(teams, start=1):
            rank[(team, pos)] = number
    n_def = len({team for team, pos in fpa if pos == "RB"})

    def dvp(env_abbr, pos):
        code = ENV_TO_NFLVERSE.get(env_abbr, env_abbr)
        code = NFLVERSE_TO_ENV.get(code, code)
        r = rank.get((code, pos))
        val = fpa.get((code, pos))
        delta = paoe.get((code, pos))
        return r, val, delta

    teams_sorted = sorted(schedule)
    grid = {pos: {} for pos in positions}
    for pos in positions:
        for team in teams_sorted:
            games = []
            for game in schedule[team]["schedule"]:
                number, allowed, delta = dvp(game["opp"], pos)
                games.append({
                    "week": game["week"], "opp": game["opp"], "home": game["home"],
                    "rank": number,
                    "fpa": round(allowed, 1) if allowed is not None else None,
                    "paoe": round(delta, 1) if delta is not None else None,
                })
            grid[pos][team] = games

    has_current = current_team_games > 0
    if has_current:
        week_label = f"W1-{through_week}" if through_week > 1 else "W1"
        current_only = through_week > CURRENT_ONLY_AFTER  # every team has 6 games once the bye is behind it
        season_label = f"{season} {week_label}" if current_only else f"{prior_season} + {season} {week_label}"
        pooling = (f"{season} games only (prior season dropped once a defense has {CURRENT_ONLY_AFTER} games)"
                   if current_only else f"pooled {prior_season} plus completed {season} games")
        note = (
            f"opponent defense-vs-position: opponent-adjusted PPR allowed over expected, "
            f"{pooling} through Week {through_week} "
            f"by games (1 = toughest / fewest allowed relative to baseline, {n_def} = easiest / most generous)"
        )
    else:
        season_label = str(prior_season)
        note = (
            f"opponent defense-vs-position: {prior_season} opponent-adjusted PPR allowed, "
            f"ranked (1 = toughest / fewest allowed relative to baseline, {n_def} = easiest / most generous)"
        )

    return {
        "season": season_label,
        "positions": positions,
        "n_def": n_def,
        "note": note,
        "source": source,
        "basis": {
            "prior_season": prior_season,
            "current_season": season,
            "current_through_week": through_week if has_current else 0,
            "current_team_games": current_team_games,
            "method": f"opponent-adjusted fantasy points over expected; prior season pooled by games until a defense has {CURRENT_ONLY_AFTER} current games, then current season only",
        },
        "teams": teams_sorted,
        # Only a complete 17-game schedule proves its single bye.
        "bye_weeks": {
            team: sorted(set(range(1, 19)) - {g["week"] for g in schedule[team]["schedule"]})
            for team in teams_sorted
            if len({g["week"] for g in schedule[team]["schedule"]}) == 17
        },
        "grid": grid,
    }


def self_check():
    history = []
    for team, base in (("AAA", 10), ("BBB", 20)):
        for pos in POSITIONS:
            history.append({
                "season": "2025", "def_team": team, "opp_pos": pos,
                "games": "2", "fp_ppr_total": str(base * 2),
                "fp_ppr_per_g": str(base),
            })
    current = [
        {"season": "2026", "week": "1", "season_type": "REG", "position": "RB",
         "team": "CCC", "opponent_team": "AAA", "rushing_yards": "100"},
        {"season": "2026", "week": "2", "season_type": "REG", "position": "RB",
         "team": "CCC", "opponent_team": "AAA", "rushing_yards": "900"},
    ]
    fpa, paoe, prior, team_games = pooled_dvp(history, current, 2026, 1)
    assert prior == 2025
    assert team_games == 1
    assert ("AAA", "RB") in fpa
    assert ("BBB", "RB") in fpa
    assert blend([9.0] * 17, [1.0] * 5) == [9.0] * 17 + [1.0] * 5
    assert blend([9.0] * 17, [1.0] * 6) == [1.0] * 6
    _, _, _, no_games = pooled_dvp(history, current, 2026, 0)
    assert no_games == 0
    # DST tiers: a shutout with 2 sacks and an INT is 2 + 2 + 10; 35 allowed is -4.
    assert dst_points({"def_sacks": 2, "def_interceptions": 1}, 0) == 14
    assert dst_points({}, 35) == -4 and dst_points({}, 21) == 0 and dst_points({}, 20) == 1
    print("build_sos_grid self-check ok")


def main():
    if "--self-check" in sys.argv:
        self_check()
        return
    schedule, season, through_week = load_context()
    with DVP.open(encoding="utf-8") as source:
        history_rows = list(csv.DictReader(source))
    live_rows, source = current_rows(season)
    try:
        dst = pooled_dst(season, through_week)
    except Exception as exc:  # DST is additive; the four positions still ship without it
        print(f"DEF column skipped: {exc}")
        dst = None
    payload = build_payload(
        schedule, history_rows, live_rows, season, through_week, source, dst
    )
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "sos-grid.js").write_text(
        "window.SOS_GRID = "
        + json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        + ";\n",
        encoding="utf-8",
    )
    basis = payload["basis"]
    print(
        f"wrote sos-grid.js: {len(payload['teams'])} teams x {payload['positions']}; "
        f"{basis['prior_season']} plus {basis['current_team_games']} "
        f"team-games through {basis['current_season']} Week "
        f"{basis['current_through_week']} ({source})"
    )


if __name__ == "__main__":
    main()
