"""Build weekly D/ST Vegas context and strictly causal YTD defense rates -> site/data/defense-weekly.js.

Replaces the legacy Week-10-hardcoded Poisson script with verified Vegas implied
opponent totals (`spread_line` > 0 = home team favored) and strictly `< target_week`
nflverse PBP defense rates (`pressure_rate`, `sack_rate`, `sacks_pg`, `to_pg`).

Usage:
    python projections/build_defense_model.py
    python projections/build_defense_model.py --week 12 --self-check
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import pathlib
import re
import urllib.request
from typing import Any

import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SITE_DATA = ROOT / "site" / "data"
OUT_PATH = SITE_DATA / "defense-weekly.js"
LIVE_GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
TEAM_ALIASES = {"JAC": "JAX", "LA": "LAR", "WSH": "WAS", "OAK": "LV", "STL": "LAR", "SD": "LAC"}


def norm_team(team: Any) -> str:
    s = str(team or "").strip().upper()
    return TEAM_ALIASES.get(s, s)


def detect_season_week() -> tuple[int, int]:
    wr_path = SITE_DATA / "weekly-rankings.js"
    if wr_path.exists():
        head = wr_path.read_text(encoding="utf-8")[:600]
        m_s = re.search(r'"season"\s*:\s*(\d+)', head)
        m_w = re.search(r'"currentWeek"\s*:\s*(\d+)', head)
        if m_s and m_w:
            return int(m_s.group(1)), int(m_w.group(1))
    return 2026, 12


def load_all_games(season: int, cache_dir: pathlib.Path) -> pd.DataFrame:
    """Load season games from live nflverse games.csv, falling back to cached games.parquet."""
    try:
        req = urllib.request.Request(LIVE_GAMES_URL, headers={"User-Agent": "Mozilla/5.0 FantasyHub/1.0"})
        txt = urllib.request.urlopen(req, timeout=20).read().decode("utf-8")
        g_live = pd.read_csv(io.StringIO(txt))
        g_live = g_live[(g_live["season"] == season) & (g_live["game_type"] == "REG")].copy()
        if len(g_live):
            return g_live
    except Exception:
        pass

    for fname, reader in (("games.parquet", pd.read_parquet), ("games.csv", pd.read_csv)):
        cached = cache_dir / fname
        if cached.exists():
            g_loc = reader(cached)
            g_loc = g_loc[(g_loc["season"] == season) & (g_loc["game_type"] == "REG")].copy()
            if len(g_loc):
                return g_loc
    raise RuntimeError(f"No games found for season={season}")


def load_week_games(season: int, week: int, cache_dir: pathlib.Path, all_games: pd.DataFrame | None = None) -> pd.DataFrame:
    """Load target-week Vegas lines, preferring live nflverse games.csv over cached."""
    g_src = all_games if all_games is not None else load_all_games(season, cache_dir)
    g_wk = g_src[g_src["week"] == week].copy()
    if not len(g_wk):
        raise RuntimeError(f"No games found for season={season} week={week}")
    assert int(g_wk["spread_line"].isna().sum()) == 0, f"Missing spread_line for {season} W{week}"
    assert int(g_wk["total_line"].isna().sum()) == 0, f"Missing total_line for {season} W{week}"
    return g_wk


PA_TIERS = ((0, 10), (6, 7), (13, 4), (20, 1), (27, 0), (34, -1))


def dst_fantasy_points(row: dict[str, Any], pa: float) -> float:
    """Sleeper default DST fantasy points for one team-game."""
    f = lambda k: float(row.get(k) or 0)
    pts = (f("def_sacks") + 2.0 * f("def_interceptions") + 2.0 * f("fumble_recovery_opp")
           + 6.0 * (f("def_tds") + f("special_teams_tds")) + 2.0 * f("def_safeties")
           + 2.0 * (f("def_punt_blocks") + f("def_fg_blocks") + f("def_pat_blocks")))
    return round(pts + next((v for cap, v in PA_TIERS if pa <= cap), -4), 1)


def compute_dst_game_logs(season: int, target_week: int, cache_dir: pathlib.Path, all_games: pd.DataFrame) -> dict[str, list[dict[str, Any]]]:
    """Per-team completed-week DST box scores and Sleeper default DST points (< target_week)."""
    tw_path = cache_dir / f"stats_team_week_{season}.parquet"
    if not tw_path.exists():
        return {}
    t = pd.read_parquet(tw_path)
    t = t[(t["season"] == season) & (t["season_type"] == "REG") & (t["week"] < target_week)].copy()
    g_fin = all_games[all_games["home_score"].notna() & all_games["away_score"].notna()]
    allowed: dict[tuple[str, int], tuple[int, int]] = {}
    for r in g_fin.itertuples(index=False):
        ht, at, wk = norm_team(r.home_team), norm_team(r.away_team), int(r.week)
        allowed[(ht, wk)] = (int(r.away_score), 1)
        allowed[(at, wk)] = (int(r.home_score), 0)

    logs: dict[str, list[dict[str, Any]]] = {}
    for r in t.to_dict("records"):
        tm = norm_team(r.get("team"))
        opp = norm_team(r.get("opponent_team"))
        wk = int(r.get("week") or 0)
        info = allowed.get((tm, wk))
        if info is None:
            continue
        pa, is_home = info
        sacks = round(float(r.get("def_sacks") or 0), 1)
        ints = int(round(float(r.get("def_interceptions") or 0)))
        fr = int(round(float(r.get("fumble_recovery_opp") or 0)))
        td = int(round(float(r.get("def_tds") or 0) + float(r.get("special_teams_tds") or 0)))
        safe = int(round(float(r.get("def_safeties") or 0)))
        blk = int(round(float(r.get("def_punt_blocks") or 0) + float(r.get("def_fg_blocks") or 0) + float(r.get("def_pat_blocks") or 0)))
        pts = dst_fantasy_points(r, pa)
        logs.setdefault(tm, []).append({
            "wk": wk, "opp": opp, "home": is_home, "pa": pa,
            "sacks": int(sacks) if sacks.is_integer() else sacks,
            "int": ints, "fr": fr, "td": td, "safe": safe, "blk": blk, "pts": pts,
        })
    for tm in logs:
        logs[tm].sort(key=lambda x: x["wk"])
    return logs


def compute_ytd_defense_rates(season: int, target_week: int, cache_dir: pathlib.Path) -> tuple[dict[str, dict[str, float]], int, int]:
    """Compute strictly < target_week defense rates; returns (by_team, pbp_season, through_week)."""
    pbp_cols = ["season", "week", "season_type", "game_id", "defteam", "pass_attempt", "sack", "qb_hit", "interception", "fumble_lost"]
    cur_path = cache_dir / f"play_by_play_{season}.parquet"
    pbp_season = season
    pbp = pd.read_parquet(cur_path, columns=pbp_cols) if cur_path.exists() else pd.DataFrame(columns=pbp_cols)
    pbp = pbp[(pbp["season_type"] == "REG") & (pbp["week"] < target_week) & pbp["defteam"].notna()].copy()

    if len(pbp) == 0:
        prev_path = cache_dir / f"play_by_play_{season - 1}.parquet"
        if not prev_path.exists():
            raise RuntimeError(f"No PBP parquet found for {season} (< W{target_week}) or {season - 1}")
        pbp_season = season - 1
        pbp = pd.read_parquet(prev_path, columns=pbp_cols)
        pbp = pbp[(pbp["season_type"] == "REG") & pbp["defteam"].notna()].copy()

    through_week = int(pbp["week"].max())
    if pbp_season == season:
        assert through_week < target_week, f"Leakage: max PBP week {through_week} >= target W{target_week}"

    pbp["team"] = pbp["defteam"].map(norm_team)
    pbp["is_dropback"] = ((pbp["pass_attempt"] == 1) | (pbp["sack"] == 1)).astype(float)
    pbp["sacks"] = pbp["sack"].fillna(0).astype(float)
    pbp["qbh"] = pbp["qb_hit"].fillna(0).astype(float)
    pbp["ints"] = pbp["interception"].fillna(0).astype(float)
    pbp["fr"] = pbp["fumble_lost"].fillna(0).astype(float)

    agg = pbp.groupby("team", as_index=False).agg(
        games=("game_id", "nunique"),
        opp_db=("is_dropback", "sum"),
        sacks=("sacks", "sum"),
        qbh=("qbh", "sum"),
        ints=("ints", "sum"),
        fr=("fr", "sum"),
    )
    by_team: dict[str, dict[str, float]] = {}
    for r in agg.itertuples(index=False):
        g = max(int(r.games), 1)
        db = max(float(r.opp_db), 1.0)
        by_team[str(r.team)] = {
            "games": int(r.games),
            "pressure_rate": round((float(r.sacks) + float(r.qbh)) / db, 4),
            "sack_rate": round(float(r.sacks) / db, 4),
            "sacks_pg": round(float(r.sacks) / g, 2),
            "to_pg": round((float(r.ints) + float(r.fr)) / g, 2),
        }
    return by_team, pbp_season, through_week


def build(season: int, week: int, cache_dir: pathlib.Path, self_check: bool = False) -> dict[str, Any]:
    all_games = load_all_games(season, cache_dir)
    g_wk = load_week_games(season, week, cache_dir, all_games=all_games)
    rates, pbp_season, through_week = compute_ytd_defense_rates(season, week, cache_dir)
    game_logs = compute_dst_game_logs(season, week, cache_dir, all_games)

    defenses: list[dict[str, Any]] = []
    for g in g_wk.itertuples(index=False):
        ht = norm_team(g.home_team)
        at = norm_team(g.away_team)
        sp = float(g.spread_line)
        tot = float(g.total_line)
        # nflverse spread_line > 0 means home team is favored by sp points.
        for tm, opp, is_home, def_spread in ((ht, at, 1, sp), (at, ht, 0, -sp)):
            opp_imp = round((tot - def_spread) / 2.0, 1)
            tm_imp = round((tot + def_spread) / 2.0, 1)
            assert abs((tm_imp + opp_imp) - tot) <= 0.2, f"Implied total mismatch for {tm}: {tm_imp}+{opp_imp} vs {tot}"
            if sp > 0 and is_home == 1:
                assert tm_imp > opp_imp, f"Home favorite orientation broken on {tm} vs {opp} (sp={sp})"
            st = rates.get(tm)
            if st is None:
                raise RuntimeError(f"Missing YTD defense PBP stats for {tm}")
            defenses.append({
                "team": tm,
                "opp": opp,
                "home": is_home,
                "opp_implied": opp_imp,
                "team_implied": tm_imp,
                "games": st["games"],
                "pressure_rate": st["pressure_rate"],
                "sack_rate": st["sack_rate"],
                "sacks_pg": st["sacks_pg"],
                "to_pg": st["to_pg"],
            })

    defenses.sort(key=lambda d: (d["opp_implied"], d["team"]))
    payload = {
        "season": int(season),
        "week": int(week),
        "throughWeek": int(through_week),
        "pbpSeason": int(pbp_season),
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": f"nflverse Vegas spread/total + YTD < W{week} defense PBP rates",
        "defenses": defenses,
        "gameLogs": game_logs,
    }

    if self_check:
        assert payload["week"] == week
        assert 26 <= len(defenses) <= 32, f"Expected 26..32 teams, got {len(defenses)}"
        if week == 12 and season == 2026:
            assert len(defenses) == 32, f"Expected 32 teams in 2026 W12, got {len(defenses)}"
        assert pbp_season < season or through_week < week
        for d in defenses:
            for k in ("opp_implied", "team_implied", "pressure_rate", "sack_rate", "sacks_pg", "to_pg"):
                assert d[k] is not None and pd.notna(d[k]), f"NaN {k} on {d['team']}"
        if game_logs:
            assert len(game_logs) >= 28, f"Expected >=28 teams in gameLogs, got {len(game_logs)}"
            for tm, rows in game_logs.items():
                for row in rows:
                    assert row["wk"] < week, f"Leakage in gameLogs {tm} W{row['wk']} >= W{week}"
                    assert row["pts"] is not None and row["pa"] is not None
        print(f"build_defense_model self-check ok: {len(defenses)} teams, season={season} W{week}, throughWeek={through_week}")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("window.DEFENSE_WEEKLY = " + json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH.relative_to(ROOT)} ({len(defenses)} teams, season={season} W{week}, throughWeek={through_week})")
    return payload


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=int, default=None)
    ap.add_argument("--cache", type=pathlib.Path, default=HERE / "nflverse-cache")
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args()

    season, week = detect_season_week()
    if args.week is not None:
        week = int(args.week)
    build(season, week, args.cache, self_check=args.self_check)


if __name__ == "__main__":
    main()
