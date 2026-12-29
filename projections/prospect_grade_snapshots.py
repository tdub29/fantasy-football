"""Reconstruct FBS prospect profiles at the same point in each draft cycle."""

import numpy as np
import pandas as pd

import build_prospect_model as bpm


def regular_college_seasons(seasons) -> pd.DataFrame:
    """Return season_metrics rows built from regular-season games through Dec 20."""
    game_key = ["season", "game_id", "team_id"]
    player_key = ["season", "player_id", "team_id"]
    categories = ["receiving", "rushing", "passing"]
    box_fields = {
        "receptions": "rec",
        "receivingYards": "rec_yds",
        "receivingTouchdowns": "rec_td",
        "rushingAttempts": "rush_att",
        "rushingYards": "rush_yds",
        "rushingTouchdowns": "rush_td",
        "passingYards": "pass_yds",
        "passingTouchdowns": "pass_td",
        "interceptions": "pass_int",
    }
    frames = []
    for season in seasons:
        games = pd.read_parquet(
            bpm.CFB / f"cfb_team_opponent_splits_{season}.parquet",
            columns=[*game_key, "season_type", "game_date"],
        )
        games = games[games.season.eq(season) & games.season_type.eq(2)]
        date = pd.to_datetime(games.game_date, utc=True, errors="coerce")
        if date.isna().any():
            raise ValueError(f"{season}: regular-season game without a date")
        games = games.loc[date.lt(pd.Timestamp(f"{season}-12-21", tz="UTC")), game_key]
        teams = pd.read_parquet(
            bpm.CFB / f"cfb_receiving_{season}.parquet", columns=["team_id", "pos_team", "fbs_class"]
        ).dropna().drop_duplicates()
        teams["team_id"] = pd.to_numeric(teams.team_id, errors="raise")
        games = games.merge(teams, on="team_id", validate="many_to_one")

        team_box = pd.read_parquet(bpm.CFB / f"team_box_{season}.parquet", columns=[*game_key, "completionAttempts"])
        team_box = games.merge(team_box.drop_duplicates(), on=game_key, how="left", validate="one_to_one")
        team_box["attempts"] = pd.to_numeric(team_box.completionAttempts.str.split("/").str[-1], errors="coerce")
        team_line = team_box.groupby("team_id").agg(team_games=("game_id", "size"),
                                                    known_attempts=("attempts", "count"),
                                                    team_attempts=("attempts", "sum"))
        team_line["team_attempts"] = team_line.team_attempts.where(team_line.known_attempts.eq(team_line.team_games))

        box = pd.read_parquet(
            bpm.CFB / f"player_box_{season}.parquet",
            columns=[*game_key, "athlete_id", "athlete_name", "category", "completions/passingAttempts", *box_fields],
        )
        box = box.loc[box.category.isin(categories) & box.athlete_id.gt(0)].drop_duplicates()
        box = box.merge(games[game_key], on=game_key, validate="many_to_one")
        if box.duplicated([*game_key, "athlete_id", "category"]).any():
            raise ValueError(f"{season}: duplicate offensive player box line")
        box = box.rename(columns={**box_fields, "athlete_id": "player_id", "athlete_name": "name"})
        pass_parts = box["completions/passingAttempts"].str.split("/")
        box["pass_comp"] = pass_parts.str[0]
        box["pass_att"] = pass_parts.str[1]
        numeric = [*box_fields.values(), "pass_comp", "pass_att"]
        box[numeric] = box[numeric].apply(pd.to_numeric, errors="coerce")
        by_player = box.groupby(player_key)
        played = box.groupby([*player_key, "category"]).game_id.nunique().unstack("category")
        played = played.reindex(columns=categories).add_prefix("g_")
        line = by_player[numeric].sum().join(by_player["name"].last()).join(played).reset_index()
        frames.append(line.merge(teams, on="team_id", validate="many_to_one").join(team_line, on="team_id"))

    # Box scores do not publish targets. Preserve that missingness in the returned features.
    ps = bpm.season_metrics(pd.concat(frames, ignore_index=True).assign(targets=np.nan))
    ps[["targets", "t_targets", "target_share"]] = np.nan
    # Use official team attempts, which can include pass plays uncredited to a player.
    ps["t_pass_att"] = ps.pop("team_attempts")
    ps["pass_den"] = ps.t_pass_att.clip(lower=bpm.PASS_DEN_PG * ps.team_games)
    ps["ryptpa"] = ps.rec_yds / ps.pass_den
    ps["ryptpa_posted"] = ps.rec_yds / ps.t_pass_att.replace(0, np.nan)
    ps["thin"] = ps.t_pass_att.isna() | ps.t_pass_att.lt(bpm.MIN_PASS_PG * ps.team_games)
    # The cutoff completes the regular season. Apply the same rule even in the active year.
    ps["qual"] = ps.games.ge(np.maximum(3, np.ceil(ps.team_games / 2)))
    return ps.drop(columns="known_attempts")


def snapshot_features(ps, rosters, recruits, season, age0) -> pd.DataFrame:
    """Eligible college-only profiles through Dec 20 of one college season."""
    current = ps.loc[ps.season.eq(season), ["player_id", "name", "team_id", "pos_team"]]
    enrolled = current.player_id
    history = ps[ps.season.le(season) & ps.player_id.isin(enrolled)]
    # The ESPN experience field is unreliable before 2025. Use the same class clock throughout.
    ros = rosters[rosters.season.le(season) & rosters.athlete_id.isin(enrolled)].assign(experience_years=np.nan)
    bio = bpm.player_bio(history, ros, recruits[recruits.season.le(season)])
    same_team = ["player_id", "team_id"]
    pos = ros.loc[ros.season.eq(season), ["athlete_id", "team_id", "position_abbreviation"]].rename(
        columns={"athlete_id": "player_id", "position_abbreviation": "pos"}
    ).drop_duplicates().dropna(subset=["pos"])
    pos = pos[pos.pos.isin(bpm.POS)]
    # Multiple skill positions on one roster are ambiguous, even if the player has game stats.
    pos = pos.drop_duplicates(same_team, keep=False)
    # No dated weights are archived. Prefer the previous year's same-team listing and use a
    # transfer's last listed weight from any earlier season when a same-team value is absent.
    weights = ros.loc[ros.season.lt(season), ["athlete_id", "season", "team_id", "weight"]].rename(
        columns={"athlete_id": "player_id"}
    ).drop_duplicates()
    weights["weight"] = pd.to_numeric(weights.weight, errors="coerce")
    weights = weights[weights.weight.gt(0)]
    weight = weights.loc[weights.season.eq(season - 1), [*same_team, "weight"]].drop_duplicates(
        same_team, keep=False
    )
    latest = weights.season.eq(weights.groupby("player_id").season.transform("max"))
    prior_weight = weights[latest].groupby("player_id").weight.median()
    subj = current.merge(pos, on=same_team, validate="one_to_one").merge(
        weight, how="left", on=same_team, validate="one_to_one"
    ).join(bio[["hs_class", "first_season", "stars"]], on="player_id")
    subj = subj[subj.hs_class.le(season - 2) & subj.player_id.gt(0)].copy()
    subj["weight"] = subj.weight.fillna(subj.player_id.map(prior_weight))
    subj["hs_class"] = subj.hs_class.astype(int)
    subj["sid"] = subj.player_id
    subj["season"], subj["cutoff"], subj["draft_year"], subj["dob"] = season, season, season + 1, pd.NaT
    subj = subj.merge(bpm.career_features(subj, history, age0), on="sid", validate="one_to_one")
    subj = subj[subj.n_qual.ge(1) & (subj.pos.ne("QB") | subj.starts.ge(1))]
    cols = list(dict.fromkeys(name for feats in bpm.PROFILE_FEATS.values() for name in feats))
    return subj.rename(columns={"pos_team": "team"})[["player_id", "name", "pos", "team", "season", "hs_class", *cols]]
