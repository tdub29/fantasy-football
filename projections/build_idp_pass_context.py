"""Collect IDP passing-down, pressure and availability evidence."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from idp_pass_usage import build_pass_usage
from idp_rush_usage import build_rush_usage


HERE = Path(__file__).resolve().parent


def read_json(path: Path) -> dict:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path,
                        default=Path(os.environ.get("NFLVERSE_CACHE", HERE / "nflverse-cache")))
    parser.add_argument("--sources", type=Path, default=HERE / "idp-context-sources.json")
    parser.add_argument("--role-context", type=Path, default=HERE / "idp-role-context.json")
    parser.add_argument("--out", type=Path, default=HERE / "idp-pass-context.json")
    parser.add_argument("--season", type=int)
    parser.add_argument("--through-week", type=int)
    args = parser.parse_args()

    role = read_json(args.role_context)
    board = read_json(HERE / "idp-xstats-research.json")
    season = args.season or role.get("season") or board.get("season")
    week = args.through_week or role.get("through_week")
    if week is None and board.get("season") == season:
        week = board.get("throughWeek")
    payload = {"season": season, "through_week": week,
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    if season is None or week is None:
        payload.update(status="skipped_no_cutoff", reason="No completed week in the role or IDP source")
    else:
        documented = read_json(args.sources)
        payload.update(
            status="collected",
            passing_down_usage=build_pass_usage(args.cache_dir, season, week),
            pressure_and_availability=build_rush_usage(args.cache_dir, season, week, documented),
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=args.out.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(payload, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            handle.write("\n")
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(args.out)
    finally:
        temp.unlink(missing_ok=True)
    print(f"IDP pass context: {payload['status']}, season={season}, throughWeek={week}. Wrote {args.out}")


if __name__ == "__main__":
    main()
