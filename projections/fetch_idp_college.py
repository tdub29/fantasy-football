"""Cache ESPN's public college career stat lines for defenders (no login, one GET per player).

ESPN's NFL athlete id is also his college athlete id for nearly every drafted player, so the id comes
from nflverse players.parquet and current college players from ESPN box scores. Raw responses stay in
the uncommitted cache; build_idp_prospects.py writes the tidy table that is committed.

    python projections/fetch_idp_college.py ids.txt
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CACHE = pathlib.Path(__file__).resolve().parent / "idp-prospect-cache" / "espn-college"
URL = "https://site.web.api.espn.com/apis/common/v3/sports/football/college-football/athletes/{}/stats"


def fetch(aid: str) -> str:
    out = CACHE / f"{aid}.json"
    if out.exists():
        return "cached"
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(aid), headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                body = r.read()
            json.loads(body)
            out.write_bytes(body)
            return "ok"
        except urllib.error.HTTPError as e:
            if e.code == 404:  # ESPN holds no college line for this id; recorded as such, never filled
                out.write_text('{"missing": true}')
                return "missing"
        except (OSError, ValueError):
            pass
        time.sleep(2 * (k + 1))
    return "failed"


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    ids = [x.strip() for x in open(sys.argv[1]) if x.strip()]
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(fetch, ids))
    print({k: res.count(k) for k in sorted(set(res))})
    bad = [i for i, r in zip(ids, res) if r == "failed"]
    sys.exit(f"failed: {bad[:20]}" if bad else 0)
