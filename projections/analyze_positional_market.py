"""What each league's managers actually pay for a position, from every completed trade.

KTC is a crowd board. These leagues trade at their own prices. Two estimators, both
symmetric (neither side of a trade is treated as the "price"), both reported as ratios
because only ratios between positions are identified:

1. Symmetric fit. Per trade, log V(A) - log V(B) = c * (pieces A - pieces B), with
   V = sum m_pos * KTC. m_QB / m_WR is what a QB costs per KTC point against a WR.
   exp(c) is the extra-piece multiplier: the KTC a side must add per extra piece it takes.
2. Best-asset regression (model-free). For whoever received the single most valuable
   asset, regress log(KTC given / KTC received) on that asset's position plus the count
   of extra pieces given. exp(b_QB - b_WR) is the QB-vs-WR premium.

An RB-anchored linear fit was not identified (regression dilution pulled every
non-reference position to about 0.6), and a fit with a free power exponent collapsed
(alpha about 0.05), audit 2026-12-01.

Players are valued on the league format's KTC board (1QB or superflex) at the trade date.
Picks use KTC's at-date Mid-tier round value when ktc-history.js has it, else today's
round value (today's board overstates past pick values about 10% where measurable).

    python projections/analyze_positional_market.py           # writes notes/positional-market.md
    python projections/analyze_positional_market.py --self-check
"""
from __future__ import annotations

import bisect
import datetime
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "site" / "data"))
import build_trade_history as th  # noqa: E402
import build_trade_tendency as tt  # noqa: E402

POS5 = ["RB", "QB", "WR", "TE", "PICK"]   # RB is the internal anchor; only ratios are reported
RATIOS = [("QB", "WR"), ("QB", "RB"), ("TE", "WR"), ("PICK", "WR")]
MIN_TRADES = 8      # a ratio resting on fewer trades is suppressed
MIN_FIT = 15        # fewer trades than this in a league: no fit at all
OUT = ROOT / "notes" / "positional-market.md"


def js_obj(path):
    s = path.read_text(encoding="utf-8")
    return json.loads(s[s.index("=") + 1:].strip().rstrip(";"))


def ktc_boards():
    src = (ROOT / "site" / "data" / "ktc.js").read_text(encoding="utf-8")
    data, _ = json.JSONDecoder().raw_decode(src[src.index("{"):])
    boards = {}
    for bid, key in (("ktc-oneqb", "one"), ("ktc-superflex", "sf")):
        b = next(r for r in data["rankings"] if r["id"] == bid)
        players = {tt.norm(p["name"]) + p["pos"]: p["ktcValue"] for p in b["players"]}
        picks = {}
        for p in b.get("picks", []):
            picks.setdefault((int(p["season"]), int(p["round"])), []).append(p["ktcValue"])
        boards[key] = (players, {k: sum(v) / len(v) for k, v in picks.items()})
    return boards


def ktc_history():
    """(grids, player series, pick series). Pick series: (season, round) -> {fmt: [grid, vals]}."""
    h = js_obj(ROOT / "site" / "data" / "ktc-history.js")
    grids = [[datetime.datetime.strptime(d, "%y%m%d").timestamp() for d in g] for g in h["grids"]]
    series, picks = {}, {}
    for p in h["players"].values():
        fmts = {k: p[k] for k in ("one", "sf") if k in p}
        if p["pos"] == "RDP":
            parts = p["name"].split()   # "2026 Mid 1st"
            if len(parts) == 3 and parts[1] == "Mid":
                picks[(int(parts[0]), int(parts[2][0]))] = fmts
        else:
            series[tt.norm(p["name"]) + p["pos"]] = fmts
    return grids, series, picks


def _at(s, grids, ts):
    if s:
        g, vals = grids[s[0]], s[1]
        i = bisect.bisect_right(g, ts) - 1
        if 0 <= i < len(vals) and vals[i]:
            return vals[i]
    return None


def value_at(name_key, fmt, ts, boards, hist):
    """(value, dated): dated is False when the player's history does not reach the trade."""
    v = _at(hist[1].get(name_key, {}).get(fmt), hist[0], ts)
    return (v, True) if v else (boards[fmt][0].get(name_key, 0), False)


def pick_at(season, rnd, fmt, ts, boards, hist):
    v = _at(hist[2].get((season, rnd), {}).get(fmt), hist[0], ts)
    return v or tt.pick_value(boards[fmt][1], season, rnd)


def league_trades(chain, raw, fmt, boards, hist, sleeper):
    """Rows {season, a: [(pos, ktc)], b: [...]} plus counts of trades dropped and why."""
    rows, dropped = [], {"undated": 0, "farpick": 0}
    for season in chain:
        lid = season["id"]
        for week in range(19):
            for tx in raw.get((lid, "tx", week)) or []:
                if tx.get("type") != "trade" or tx.get("status") != "complete" or len(tx.get("roster_ids") or []) != 2:
                    continue
                ts = (tx.get("status_updated") or tx.get("created") or 0) / 1000
                sides = {str(r): [] for r in tx["roster_ids"]}
                undated = 0
                for pid, rid in (tx.get("adds") or {}).items():
                    p = sleeper.get(str(pid)) or {}
                    pos = p.get("position")
                    if pos not in ("QB", "RB", "WR", "TE") or str(rid) not in sides:
                        continue
                    v, dated = value_at(tt.norm(p.get("full_name")) + pos, fmt, ts, boards, hist)
                    sides[str(rid)].append((pos, v))
                    undated += not dated
                for pk in tx.get("draft_picks") or []:
                    to = str(pk.get("owner_id"))
                    if to in sides:
                        sides[to].append(("PICK", pick_at(int(pk["season"]), int(pk["round"]), fmt, ts, boards, hist)))
                a, b = sides.values()
                if sum(v for _, v in a + b) < 1500 or not a or not b:
                    continue   # waiver-level swaps carry no price signal
                # A player with no KTC history at the trade date is almost always one who has
                # since left the board (value 0 today), so the trade cannot be priced. Dropping
                # those leans the sample toward star trades; the count is reported.
                if undated:
                    dropped["undated"] += 1
                    continue
                yr = datetime.datetime.fromtimestamp(ts).year
                if any(abs(int(pk["season"]) - yr) > 2 for pk in tx.get("draft_picks") or []):
                    dropped["farpick"] += 1
                    continue
                rows.append({"season": season["season"], "a": a, "b": b})
    return rows, dropped


def sym_fit(rows):
    """[m_QB, m_WR, m_TE, m_PICK] relative to RB, then c (log extra-piece multiplier)."""
    from scipy.optimize import least_squares
    pa = [np.array([POS5.index(p) for p, _ in r["a"]]) for r in rows]
    pb = [np.array([POS5.index(p) for p, _ in r["b"]]) for r in rows]
    va = [np.array([max(v, 1) for _, v in r["a"]]) for r in rows]
    vb = [np.array([max(v, 1) for _, v in r["b"]]) for r in rows]
    dn = np.array([len(r["a"]) - len(r["b"]) for r in rows])

    def resid(th_):
        m = np.exp(np.append(0.0, th_[:4]))
        out = [np.log((m[pa[i]] * va[i]).sum()) - np.log((m[pb[i]] * vb[i]).sum()) for i in range(len(rows))]
        # weak prior toward KTC (m = 1) so a thinly traded position stays put
        return np.concatenate([np.array(out) - th_[4] * dn, 0.15 * th_[:4]])

    th_ = least_squares(resid, np.zeros(5)).x
    return np.append(np.exp(th_[:4]), th_[4])


def best_asset_design(rows):
    X, y, head = [], [], []
    for r in rows:
        ma, mb = max(v for _, v in r["a"]), max(v for _, v in r["b"])
        rec, giv = (r["a"], r["b"]) if ma >= mb else (r["b"], r["a"])
        sg, sr = sum(v for _, v in giv), sum(v for _, v in rec)
        if sg <= 0 or sr <= 0:
            continue
        h = max(rec, key=lambda x: x[1])[0]
        X.append([1.0] + [float(h == p) for p in POS5[1:]] + [len(giv) - len(rec)])
        y.append(np.log(sg / sr))
        head.append(h)
    return np.array(X), np.array(y), head


def best_asset_fit(X, y):
    """[b_QB, b_WR, b_TE, b_PICK] (log premium vs an RB headline), then b_piece."""
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    return b[1:]


def ratio(est, a, b, kind):
    """Price of position a per KTC point relative to position b."""
    def g(p):
        if p == "RB":
            return 1.0 if kind == "sym" else 0.0
        return est[..., POS5.index(p) - 1]
    return g(a) / g(b) if kind == "sym" else np.exp(g(a) - g(b))


def league_market(rows, dropped, n_boot=200, seed=7):
    """Everything the note and the site show for one league, as plain JSON."""
    out = {"trades": len(rows), "dropped": dropped,
           "seasons": [min((r["season"] for r in rows), default=None), max((r["season"] for r in rows), default=None)]}
    if len(rows) < MIN_FIT:
        out["note"] = f"Only {len(rows)} priceable trades; at least {MIN_FIT} are needed to fit."
        return out
    rng = np.random.default_rng(seed)
    idx = [rng.integers(0, len(rows), len(rows)) for _ in range(n_boot)]
    sym, sym_d = sym_fit(rows), np.array([sym_fit([rows[k] for k in i]) for i in idx])
    X, y, head = best_asset_design(rows)
    ba = best_asset_fit(X, y)
    rng2 = np.random.default_rng(seed + 1)
    ba_d = np.array([best_asset_fit(X[i], y[i]) for i in (rng2.integers(0, len(y), len(y)) for _ in range(1000))])
    with_pos = {p: sum(1 for r in rows if any(q == p for q, _ in r["a"] + r["b"])) for p in POS5}
    head_n = {p: head.count(p) for p in POS5}

    def entry(est, draws, n, a, b, kind):
        n_min = min(n[a], n[b])
        e = {"a": a, "b": b, "n": [n[a], n[b]]}
        if n_min < MIN_TRADES:
            e["suppressed"] = f"{min((a, b), key=lambda p: n[p])} in only {n_min} trades, need {MIN_TRADES}"
            return e
        lo, hi = np.percentile(ratio(draws, a, b, kind), [10, 90])
        e.update(value=round(float(ratio(est, a, b, kind)), 2), lo=round(float(lo), 2), hi=round(float(hi), 2))
        return e

    def piece(central, draws):
        lo, hi = np.percentile(np.exp(draws), [10, 90])
        return {"value": round(float(np.exp(central)), 2), "lo": round(float(lo), 2), "hi": round(float(hi), 2)}

    out["symmetric"] = {"ratios": [entry(sym, sym_d[:, :4], with_pos, a, b, "sym") for a, b in RATIOS],
                        "piece": piece(sym[4], sym_d[:, 4]), "count": "trades containing the position"}
    out["best_asset"] = {"ratios": [entry(ba, ba_d[:, :4], head_n, a, b, "ba") for a, b in RATIOS],
                         "piece": piece(ba[4], ba_d[:, 4]), "count": "trades headlined by the position"}
    return out


def synthetic(seed=1, n=400, m_qb=0.5, c=np.log(1.5), head_sd=0.0):
    """Trades that balance exactly under a known market: QBs at m_qb of KTC, each extra piece x exp(c).
    head_sd adds lognormal KTC error to the single-asset side (KTC mispricing the star)."""
    rng = np.random.default_rng(seed)
    m = dict(zip(POS5, [1.0, m_qb, 1.0, 1.0, 1.0]))
    rows = []
    for _ in range(n):
        h = POS5[rng.integers(0, 5)]
        v = rng.uniform(3000, 8000)
        k = int(rng.integers(1, 4))
        total = m[h] * v * np.exp(c * (k - 1))            # value the k-piece side must send
        shares = rng.dirichlet([20] * k)
        b = [(POS5[[0, 2, 3, 4][rng.integers(0, 4)]], total * s * np.exp(rng.normal(0, 0.1))) for s in shares]
        rows.append({"season": "x", "a": [(h, v * np.exp(rng.normal(0, head_sd)))], "b": b})
    return rows


def self_check():
    rows = synthetic()
    mk = league_market(rows, {"undated": 0, "farpick": 0}, n_boot=30)
    qw = {k: next(e for e in mk[k]["ratios"] if e["a"] == "QB" and e["b"] == "WR") for k in ("symmetric", "best_asset")}
    for k, e in qw.items():
        assert abs(e["value"] - 0.5) < 0.08, (k, e)
        assert abs(mk[k]["piece"]["value"] - 1.5) < 0.15, (k, mk[k]["piece"])
    # and a market with no discount must not invent one
    flat = league_market(synthetic(seed=2, m_qb=1.0), {"undated": 0, "farpick": 0}, n_boot=30)
    for k in ("symmetric", "best_asset"):
        e = next(e for e in flat[k]["ratios"] if e["a"] == "QB" and e["b"] == "WR")
        assert abs(e["value"] - 1.0) < 0.1, (k, e)
    # KTC that misprices the star (sd 0.45 in log terms, about what real boards show): the
    # symmetric fit still recovers the planted 0.50; the best-asset regression is attenuated
    # toward 1 (about 0.65 over seeds 1 to 5), so it must still read a clear discount but no tighter.
    noisy = league_market(synthetic(head_sd=0.45), {"undated": 0, "farpick": 0}, n_boot=30)
    nq = {k: noisy[k]["ratios"][0] for k in ("symmetric", "best_asset")}
    assert abs(nq["symmetric"]["value"] - 0.5) < 0.08, nq
    assert 0.5 <= nq["best_asset"]["value"] < 0.8, nq
    # thin positions are suppressed, not reported, by both estimators
    thin = [r for r in rows if not any(p == "QB" for p, _ in r["a"] + r["b"])] +            [r for r in rows if any(p == "QB" for p, _ in r["a"])][:5]
    tm = league_market(thin, {"undated": 0, "farpick": 0}, n_boot=10)
    for k in ("symmetric", "best_asset"):
        e = tm[k]["ratios"][0]
        assert "suppressed" in e and "value" not in e, (k, e)
    print(f"self-check ok: planted QB/WR 0.50 recovered as {qw['symmetric']['value']:.2f} (symmetric) and "
          f"{qw['best_asset']['value']:.2f} (best-asset); planted piece x1.50 as "
          f"x{mk['symmetric']['piece']['value']:.2f} and x{mk['best_asset']['piece']['value']:.2f}; "
          f"with 0.45 KTC noise on the star {nq['symmetric']['value']:.2f} and {nq['best_asset']['value']:.2f} "
          "(best-asset attenuated toward 1); no-discount market reads about 1.00; thin QB suppressed in both")


def load_all():
    site = th.load_site_leagues()
    chains = {str(l["id"]): th.chain_for(str(l["id"])) for l in site}
    raw = th.fetch_specs(th.endpoint_specs(site, chains))
    boards, hist = ktc_boards(), ktc_history()
    sleeper = json.loads((ROOT / "players-nfl.json").read_text(encoding="utf-8"))
    out = {}
    for l in site:
        fmt = "sf" if any(s == "SUPER_FLEX" for s in l.get("roster_positions", [])) else "one"
        rows, dropped = league_trades(chains[str(l["id"])], raw, fmt, boards, hist, sleeper)
        mk = league_market(rows, dropped)
        mk["format"] = "superflex" if fmt == "sf" else "1QB"
        out[str(l["id"])] = (l["name"].strip(), mk)
    return out


def table(block):
    lines = ["| Price ratio | Central | 80% range | Trades |", "|---|---|---|---|"]
    for e in block["ratios"]:
        n = f"{e['n'][0]} {e['a']}, {e['n'][1]} {e['b']}"
        if "suppressed" in e:
            lines.append(f"| {e['a']} vs {e['b']} | suppressed | {e['suppressed']} | {n} |")
        else:
            lines.append(f"| {e['a']} vs {e['b']} | {e['value']:.2f} | {e['lo']:.2f} to {e['hi']:.2f} | {n} |")
    p = block["piece"]
    return lines + ["", f"Extra-piece multiplier: x{p['value']:.2f} (80% range {p['lo']:.2f} to {p['hi']:.2f}). "
                    "The side taking one more piece hands over that much more KTC per extra piece.", ""]


def main():
    if "--self-check" in sys.argv:
        return self_check()
    lines = ["# What these leagues pay by position", "",
             f"Generated {datetime.date.today()} by `projections/analyze_positional_market.py`. "
             "Each ratio is what managers pay per KTC point for the first position against the second; "
             "1.00 means the league prices them the way KTC does. Ranges are the 10th to 90th percentile "
             "over bootstrap resamples of trades. A ratio resting on fewer than "
             f"{MIN_TRADES} trades at either position is suppressed.", "",
             "Two estimators. The symmetric fit balances every trade with a per-position multiplier and "
             "a per-piece term; trade counts are trades containing the position. The best-asset "
             "regression is model-free: for whoever received the single most valuable asset, how much "
             "more KTC they sent, by that asset's position; trade counts are trades headlined by it. "
             "It is attenuated toward 1.00 when KTC misprices the headline asset: in the self-check, "
             "lognormal KTC error of sd 0.45 on the star turns a planted 0.50 into about 0.65 while "
             "the symmetric fit still reads 0.50. Read its gaps from 1.00 as a lower bound.", "",
             "Trades with a player KTC has no history for at the trade date (nearly always a player "
             "since off the board) cannot be priced and are dropped, which leans the sample toward "
             "trades between established starters.", ""]
    for _, (name, mk) in load_all().items():
        d = mk["dropped"]
        lines += [f"## {name} ({mk['format']}, {mk['trades']} trades, {mk['seasons'][0] or '-'}-{mk['seasons'][1] or '-'})", "",
                  f"Dropped: {d['undated']} with an unpriceable player, {d['farpick']} with a pick more than "
                  "two drafts out.", ""]
        if "note" in mk:
            lines += [mk["note"], ""]
            continue
        lines += ["### Symmetric fit", ""] + table(mk["symmetric"])
        lines += ["### Best-asset regression", ""] + table(mk["best_asset"])
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
