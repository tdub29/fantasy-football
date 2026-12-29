"""Build the December college grade and historical rookie slot reference.

    python projections/build_college_class_grades.py --rubric projections/college-grade-rubric-v1.json --output site/data/college-class-grades.js
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd

import build_prospect_model as bpm
import prospect_db as pdb
import prospect_grade_snapshots as snapshots
import prospect_population as population


VERSION = 1
REFERENCE = (2015, 2024)
TRAIN_END = 2025
NEUTRAL_FIELDS = ("stars",)
FORMATS = ("1qb", "sf", "1qb_tep", "sf_tep")
ORDER = bpm.ROOT / "notes" / "prospect-research" / "experiments" / "RD1-rows.csv"


def freeze_models():
    """Fit the existing PB1 recipe once against the pinned closed NFL outcomes."""
    uri = pdb.DB_PATH.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        bpm._CON = con
        ps, bio, draft, nfl, age = bpm.prepare()
        exits = population.build(ps, bio, draft, nfl, age, con)
        sources = pdb.source_shas(con)
    models = {}
    for pos, cols in bpm.PROFILE_FEATS.items():
        last = TRAIN_END - bpm.TARGET[pos][1] + 1
        pool = exits[
            (exits.cpos == pos) & exits.draft_year.between(bpm.FIRST_CLASS, last)
            & (exits.outcome_year + exits.win - 1 <= TRAIN_END) & exits.hit.notna()
        ]
        inputs = pool[cols].to_numpy(float)
        pipe = bpm.fit_talent(inputs, pool.hit.to_numpy(float), None)
        imputer, scaler, estimator = (step for _, step in pipe.steps)
        model = {
            "fields": cols,
            "fill": imputer.statistics_.tolist(),
            "center": scaler.mean_.tolist(),
            "scale": scaler.scale_.tolist(),
            "weight": estimator.coef_[0].tolist(),
            "intercept": float(estimator.intercept_[0]),
            "trained": len(pool),
        }
        np.testing.assert_allclose(margins(inputs, model), pipe.decision_function(inputs), rtol=1e-12, atol=1e-12)
        models[pos] = model
    return {"version": VERSION, "age": age, "train_end": TRAIN_END, "models": models,
            "neutral_fields": list(NEUTRAL_FIELDS),
            "source_sha256": sources, "reference": list(REFERENCE)}


def margins(inputs, model):
    values = np.where(np.isnan(inputs), model["fill"], inputs)
    z = (values - model["center"]) / model["scale"]
    return z @ model["weight"] + model["intercept"]


def score_snapshots(raw, rubric, freeze):
    frames = []
    for pos, model in rubric["models"].items():
        group = raw[raw.pos == pos].copy()
        inputs = group[model["fields"]].to_numpy(float, copy=True)
        # Recruiting archive coverage varies by year. Keep that input constant across classes.
        for i, field in enumerate(model["fields"]):
            if field in NEUTRAL_FIELDS:
                inputs[:, i] = model["fill"][i]
        group["margin"] = margins(inputs, model)
        if freeze:
            model["reference_margins"] = sorted(group.loc[group.year.between(*REFERENCE), "margin"])
        ref = np.asarray(model["reference_margins"])
        lo, center, hi = np.quantile(ref, [0.25, 0.50, 0.75])
        if not np.isfinite(ref).all() or not hi > lo:
            raise ValueError(f"{pos} has an invalid grade reference")
        group["grade"] = 50 + 10 * (group.margin - center) / (hi - lo)
        group["percentile"] = 50 * (np.searchsorted(ref, group.margin, side="left")
                                    + np.searchsorted(ref, group.margin, side="right")) / len(ref)
        group["top1"] = group.margin >= np.quantile(ref, 0.99)
        group["top5"] = group.margin >= np.quantile(ref, 0.95)
        frames.append(group)
    return pd.concat(frames, ignore_index=True)


def slot_reference(grades, ps, con):
    """Link existing reconstructed rookie slots to that year's college snapshots."""
    order = pd.read_csv(ORDER, usecols=["draft_year", "pick", "pos", *[f"slot_{f}" for f in FORMATS]])
    picks = pd.read_sql_query(
        """SELECT d.season, d.pick, d.position AS pos, d.college, d.pfr_player_name, p.espn_id
             FROM nfl_draft_pick d LEFT JOIN nfl_player p ON p.gsis_id = d.gsis_id
             WHERE d.season >= ? AND d.position IN ('QB','RB','WR','TE')""", con, params=(REFERENCE[0],),
    )
    # Match by the same ESPN-ID/name-and-school rules used by the existing prospect builder.
    picks["player_id"] = bpm.link_college(picks, picks.espn_id, ps)
    picks = picks.rename(columns={"season": "draft_year"})
    scores = grades[["year", "player_id", "pos", "grade"]].rename(columns={"year": "draft_year"})
    picks = picks.merge(scores, on=["draft_year", "player_id", "pos"], how="left", validate="many_to_one")
    joined = order.merge(picks[["draft_year", "pick", "pos", "grade", "player_id"]],
                         on=["draft_year", "pick", "pos"], how="left", validate="one_to_one")
    joined = joined[joined.draft_year.between(REFERENCE[0], bpm.SEASON)]
    return summarize_slot_grades(joined), joined


def summarize_slot_grades(joined):
    tables = {}
    for fmt in FORMATS:
        groups = joined.groupby(f"slot_{fmt}").grade
        tables[fmt] = []
        for slot in range(1, 49):
            values = groups.get_group(slot).dropna() if slot in groups.groups else pd.Series(dtype=float)
            tables[fmt].append({"mean": float(values.mean()) if len(values) >= 5 else None, "n": len(values)})
    return tables


def payload(grades, slots, rubric, current):
    classes = {}
    for (year, pos), group in grades.groupby(["year", "pos"]):
        players = group.sort_values(["grade", "player_id"], ascending=[False, True]).head(25)
        rows = players[["player_id", "name", "team", "grade", "percentile"]].rename(columns={"player_id": "id"})
        classes.setdefault(int(year), {})[pos] = {
            "count": len(group), "top1": int(group.top1.sum()), "top5": int(group.top5.sum()),
            "topGrade": float(players.grade.iloc[0]), "players": rows.to_dict("records"),
        }
    baseline = {}
    for pos in bpm.POS:
        years = [classes[year][pos] for year in range(REFERENCE[0], REFERENCE[1] + 1)]
        baseline[pos] = {key: float(np.median([x[key] for x in years]))
                         for key in ("count", "top1", "top5", "topGrade")}
    now = grades[grades.year == current]
    return {"version": rubric["version"], "current": current, "reference": rubric["reference"],
            "checkpoint": "December 20", "baseline": baseline, "classes": classes, "slots": slots,
            "currentGrades": {str(row.player_id): float(row.grade) for row in now.itertuples(index=False)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rubric", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze-rubric", action="store_true")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.freeze_rubric and args.rubric.exists():
        parser.error("use a new file to freeze a versioned rubric")
    if datetime.now(timezone.utc) < datetime(bpm.SEASON, 12, 21, tzinfo=timezone.utc):
        parser.error("the December college snapshot is not complete")

    rubric = freeze_models() if args.freeze_rubric else json.loads(args.rubric.read_text(encoding="utf-8"))
    if (rubric["version"] != VERSION or tuple(rubric["reference"]) != REFERENCE
            or tuple(rubric["neutral_fields"]) != NEUTRAL_FIELDS):
        parser.error("rubric is for a different grade version or reference period")
    uri = pdb.DB_PATH.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        bpm._CON = con
        seasons = range(bpm.FIRST_CFB, bpm.SEASON + 1)
        ps = snapshots.regular_college_seasons(seasons)
        rosters, recruits = bpm.load_rosters(seasons), bpm.load_recruits(seasons)
        frames = [snapshots.snapshot_features(ps, rosters, recruits, y, rubric["age"]).assign(year=y + 1)
                  for y in range(REFERENCE[0] - 1, bpm.SEASON + 1)]
        raw = pd.concat(frames, ignore_index=True)
        if raw.duplicated(["year", "player_id"]).any() or raw.name.isna().any() or raw.team.isna().any():
            raise ValueError("college snapshots contain duplicate identities or missing names and teams")
        counts = raw.groupby(["year", "pos"]).size()
        if len(counts) != len(frames) * len(bpm.POS):
            raise ValueError("a college snapshot is missing a position")
        grades = score_snapshots(raw, rubric, args.freeze_rubric)
        slots, joined = slot_reference(grades, ps, con)

    result = payload(grades, slots, rubric, bpm.SEASON + 1)
    export = json.dumps(result, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
        grades.to_csv(args.evidence / "grades.csv", index=False)
        joined.to_csv(args.evidence / "slot-joins.csv", index=False)
    if args.freeze_rubric:
        args.rubric.write_text(json.dumps(rubric, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    args.output.write_text(f"window.COLLEGE_CLASS_GRADES={export};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
