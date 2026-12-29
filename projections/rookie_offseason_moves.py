"""Dated nflverse transaction observations for offseason feature research.

Use a completed-day cutoff. An observation is a date on the transaction wire,
with no announcement time or contract effective time. The archive omits
reserve/future deals, reserve activations, practice-squad releases, and non-football
injury and illness list moves. Missing transactions do not establish roster membership.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import os
from pathlib import Path

import pandas as pd

from build_prospect_profile import BASE, fetch

COLUMNS = (
    "season", "date", "transaction_type", "transaction_code", "description",
    "gsis_id", "esb_id", "full_name", "first_name", "last_name", "from_team", "to_team",
)


def load_moves(
    season: int, start: dt.date, cutoff: dt.date, *, cache: Path | None = None,
) -> pd.DataFrame:
    """Load observed moves within an inclusive date window in one NFL league year.

    January and February moves may be in the previous league-year file. The
    caller chooses each league year needed for the window. Optional source
    values such as GSIS ID or from/to team remain missing.
    """
    today = dt.datetime.now(dt.timezone.utc).date()
    if not 1990 <= season <= today.year or not start <= cutoff < today:
        raise ValueError("Use an NFL league year from 1990 onward and a completed-day date window")

    name = f"transactions_{season}.parquet"
    cache_dir = os.environ.get("NFLVERSE_CACHE")
    if cache is None and cache_dir:
        cache = Path(cache_dir)
    body = fetch("transactions", name, cache=cache).read_bytes()
    rows = pd.read_parquet(io.BytesIO(body), columns=list(COLUMNS))
    dates = pd.to_datetime(rows["date"], errors="raise")
    if dates.isna().any() or not dates.eq(dates.dt.normalize()).all():
        raise ValueError(f"{name} contains missing or non-date transaction dates")
    if not rows["season"].eq(season).fillna(False).all():
        raise ValueError(f"{name} contains rows outside NFL league year {season}")

    inside = dates.between(pd.Timestamp(start), pd.Timestamp(cutoff))
    observed = rows.loc[inside].copy()
    observed["source_row"] = observed.index + 1
    observed.sort_values("date", kind="stable", inplace=True, ignore_index=True)
    observed.attrs.update(
        source_url=f"{BASE}/transactions/{name}",
        source_sha256=hashlib.sha256(body).hexdigest(),
    )
    return observed
