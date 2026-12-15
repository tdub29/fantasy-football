"""Pull KeepTradeCut's daily dynasty-value history via KTC's bulk versioned endpoints,
preserving any pre-window points from the existing site/data/ktc-history.js archive.

KTC serves two versioned JSON endpoints off /dynasty-rankings (carrying an instance
affinity cookie + Referer):
  - /dynasty-rankings/player-pool?v=<playersVersion>&sr=2
  - /dynasty-rankings/histories?v=<historiesVersion>&sr=2

Each history item encodes points as compact "YYMMDD<int_value>" strings under
`oneQB.valueHistory` and `superflex.valueHistory` for the rolling ~6-month daily
window. Older multi-year weekly points already archived in `site/data/ktc-history.js`
(dating back to 2023-03-10) are preserved ahead of the fresh window so player cards
keep their full multi-year trajectory up through today.

Usage:
    python site/data/build_ktc_history.py
    python site/data/build_ktc_history.py --self-check
"""
import argparse
import http.cookiejar
import json
import pathlib
import re
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "site" / "data" / "ktc-history.js"
RANKINGS = "https://keeptradecut.com/dynasty-rankings"
FORMATS = ("sf", "one")


def fetch_ktc_bulk():
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [
        ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        ("Accept", "text/html,application/xhtml+xml,application/json,*/*"),
        ("Accept-Language", "en-US,en;q=0.9"),
    ]
    with opener.open(RANKINGS, timeout=20) as r:
        html = r.read().decode("utf-8", errors="replace")

    mp = re.search(r"var\s+playersVersion\s*=\s*['\"]([^'\"]+)['\"]", html)
    mh = re.search(r"var\s+historiesVersion\s*=\s*['\"]([^'\"]+)['\"]", html)
    p_url = f"{RANKINGS}/player-pool?v={mp.group(1)}&sr=2" if mp else f"{RANKINGS}/player-pool"
    h_url = f"{RANKINGS}/histories?v={mh.group(1)}&sr=2" if mh else f"{RANKINGS}/histories"
    hdrs = {"Referer": RANKINGS, "Accept": "application/json"}

    with opener.open(urllib.request.Request(p_url, headers=hdrs), timeout=25) as r:
        pool = json.loads(r.read().decode("utf-8"))
    with opener.open(urllib.request.Request(h_url, headers=hdrs), timeout=30) as r:
        histories = json.loads(r.read().decode("utf-8"))
    return pool, histories


def load_existing_archive():
    """Decode existing window.KTC_HISTORY into {pid: {fmt: [(dateYYMMDD, val), ...]}}."""
    if not OUT.exists():
        return {}
    try:
        raw = OUT.read_text(encoding="utf-8")
        obj, _ = json.JSONDecoder().raw_decode(raw, raw.index("{"))
        grids = obj.get("grids") or []
        archived = {}
        for pid, rec in (obj.get("players") or {}).items():
            p_entry = {}
            for fmt in FORMATS:
                pair = rec.get(fmt)
                if isinstance(pair, list) and len(pair) == 2 and 0 <= int(pair[0]) < len(grids):
                    dates = grids[int(pair[0])]
                    vals = pair[1]
                    if len(dates) == len(vals):
                        p_entry[fmt] = list(zip(dates, [int(v) for v in vals]))
            if p_entry:
                archived[str(pid)] = p_entry
        return archived
    except Exception:
        return {}


def decode_compact_series(raw_list, every, prior_pairs=()):
    """Decode KTC ['YYMMDDVVVV', ...] strings, merge with older archive points, and sample."""
    daily = []
    for item in raw_list or []:
        s = str(item or "")
        if len(s) >= 7 and s[:6].isdigit() and s[6:].lstrip("-").isdigit():
            daily.append((s[:6], int(s[6:])))
    if not daily:
        return list(prior_pairs)
    daily.sort(key=lambda x: x[0])
    # Deduplicate same-day stamps (keep last reading of the day)
    by_day = {}
    for d, v in daily:
        by_day[d] = v
    clean_daily = sorted(by_day.items())
    first_new = clean_daily[0][0]
    older = [(d, int(v)) for d, v in prior_pairs if re.fullmatch(r"\d{6}", str(d)) and str(d) < first_new]

    sampled_new = clean_daily[::every]
    if sampled_new[-1][0] != clean_daily[-1][0]:
        sampled_new.append(clean_daily[-1])
    return older + sampled_new


def compact(out, every, failed):
    grids, gidx = [], {}
    players = {}
    for pid, rec in out.items():
        entry = {"name": rec["name"], "pos": rec["pos"]}
        for fmt in FORMATS:
            v = rec.get(fmt)
            if not v:
                continue
            key = tuple(d for d, _ in v)
            if key not in gidx:
                gidx[key] = len(grids)
                grids.append(list(key))
            entry[fmt] = [gidx[key], [int(val) for _, val in v]]
        if len(entry) > 2:
            players[pid] = entry
    return {"generated": time.strftime("%Y-%m-%d"), "every": every,
            "grids": grids, "players": players, "failed": failed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only the top N ranked players")
    ap.add_argument("--every", type=int, default=7, help="keep every Nth point (7 = weekly)")
    args = ap.parse_args()

    pool, histories = fetch_ktc_bulk()
    archived = load_existing_archive()
    hist_by_id = {int(h["playerID"]): h for h in histories if isinstance(h, dict) and h.get("playerID") is not None}

    people = [p for p in pool if isinstance(p, dict) and p.get("position") != "RDP" and p.get("playerID") is not None]
    if args.limit:
        people = people[:args.limit]

    out, failed, points = {}, [], 0
    for p in people:
        pid_int = int(p["playerID"])
        pid = str(pid_int)
        name = p.get("playerName") or pid
        pos = p.get("position") or ""
        h = hist_by_id.get(pid_int)
        prior = archived.get(pid) or {}
        sf_pts = decode_compact_series(((h or {}).get("superflex") or {}).get("valueHistory"), args.every, prior.get("sf", ()))
        one_pts = decode_compact_series(((h or {}).get("oneQB") or {}).get("valueHistory"), args.every, prior.get("one", ()))
        if not sf_pts and not one_pts:
            failed.append(name)
            continue
        rec = {"name": name, "pos": pos}
        if sf_pts:
            rec["sf"] = sf_pts
            points += len(sf_pts)
        if one_pts:
            rec["one"] = one_pts
            points += len(one_pts)
        out[pid] = rec

    if not out:
        raise SystemExit("no histories captured; refusing to write an empty board")
    payload = compact(out, args.every, failed)
    OUT.write_text("window.KTC_HISTORY = " + json.dumps(payload, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    kb = OUT.stat().st_size / 1024
    print(f"wrote {OUT.relative_to(ROOT)}: {len(out)} players, {points} points, {kb:.0f} KB")
    return 0


def self_check():
    assert OUT.exists(), "ktc-history.js missing"
    raw = OUT.read_text(encoding="utf-8")
    obj, _ = json.JSONDecoder().raw_decode(raw, raw.index("{"))
    players = obj.get("players") or {}
    grids = obj.get("grids") or []
    assert len(players) >= 400, f"expected 400+ players in ktc-history.js, got {len(players)}"
    g = players.get("1415")
    assert g and "sf" in g and "one" in g, "Jahmyr Gibbs (1415) missing sf/one series"
    sf_dates = grids[g["sf"][0]]
    sf_vals = g["sf"][1]
    assert len(sf_dates) == len(sf_vals) and len(sf_dates) >= 20, f"short series: {len(sf_dates)}"
    assert sf_dates == sorted(sf_dates) and len(set(sf_dates)) == len(sf_dates), "dates must be strictly increasing"
    assert all(isinstance(v, int) and v > 0 for v in sf_vals), "values must be positive ints"
    print(f"self-check ok: {len(players)} players, Gibbs {len(sf_dates)} pts ({sf_dates[0]} .. {sf_dates[-1]})")
    return 0


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        sys.exit(self_check())
    sys.exit(main())
