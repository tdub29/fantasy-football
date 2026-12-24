"""N4 (critique row 4): MyFantasyLeague rookie ADP as a benchmark beside K0 and M7. Spec: ledger-n.md. Reads saved API
responses from N_MFL (adpJUNE_YYYY.json, adp_YYYY.json, players_YYYY.json); never fetches."""
from n_common import *  # noqa: F403

MFL = pathlib.Path(os.environ["N_MFL"])
PL = pd.read_parquet(DATA / "players.parquet", columns=["gsis_id", "espn_id"]).dropna()
ESPN = dict(zip(PL.espn_id.astype(str).str.replace(r"\.0$", "", regex=True), PL.gsis_id))


def auc(y, s, w=None):
    """AUC, or one AUC per row of w when w holds resampling counts per player."""
    s, h = np.asarray(s, float), y == 1
    d = s[h][:, None] - s[~h][None, :]
    c = (d > 0) + 0.5 * (d == 0)
    if w is None:
        return c.mean()
    a, b = w[:, h], w[:, ~h]
    with np.errstate(invalid="ignore"):
        return ((a @ c) * b).sum(1) / (a.sum(1) * b.sum(1))


def adp(year, kind):
    """gsis id and (name, pos) -> average pick for that class's rookies, plus the deepest average pick."""
    a = json.loads((MFL / f"{kind}_{year}.json").read_text(encoding="utf-8"))["adp"].get("player", [])
    a = {p["id"]: float(p["averagePick"]) for p in a}
    out = {}
    for p in json.loads((MFL / f"players_{year}.json").read_text(encoding="utf-8"))["players"]["player"]:
        if p["id"] in a and p.get("draft_year") == str(year) and p["position"] in bpm.POS:
            last, first = p["name"].split(", ", 1)
            for key in {ESPN.get(p.get("espn_id")), (bpm.name_key(f"{first} {last}"), p["position"])} - {None}:
                out[key] = a[p["id"]]
    return out, max(a.values())


def boot(y, a, b, g, how, n=4000, seed=7):
    """90% interval of AUC(a) - AUC(b); how = player (resampled within class) or class."""
    rng, cl, w = np.random.default_rng(seed), np.unique(g), np.zeros((n, len(y)))
    if how == "class":
        w = rng.multinomial(len(cl), np.full(len(cl), 1 / len(cl)), n)[:, np.searchsorted(cl, g)].astype(float)
    else:
        for c in cl:
            j = np.flatnonzero(g == c)
            w[:, j] = rng.multinomial(len(j), np.full(len(j), 1 / len(j)), n)
    d = auc(y, a, w) - auc(y, b, w)
    d = d[np.isfinite(d)]
    return {"lo": np.percentile(d, 5), "hi": np.percentile(d, 95), "share_adp_better": (d > 0).mean()}


from sklearn.metrics import roc_auc_score  # noqa: E402
_r = np.random.default_rng(0)
_y, _s = _r.integers(0, 2, 60), _r.integers(0, 9, 60)
_i = _r.integers(0, 60, 60)   # self-check: counts give the same AUC as the resampled rows
assert np.isclose(auc(_y, _s), roc_auc_score(_y, _s))
assert np.isclose(auc(_y, _s, np.bincount(_i, minlength=60)[None].astype(float))[0], roc_auc_score(_y[_i], _s[_i]))

S, res, rows = seasons(), {}, []
for era, kind, years in (("2020-2023 June", "adpJUNE", (2020, 2021, 2022, 2023)),
                         ("2013-2019 thin", "adp", (2013, 2014, 2015, 2016, 2017, 2019))):
    book = {c: adp(c, kind) for c in years}
    for pos in bpm.POS:
        tp = population(pos)
        label(tp, player_seasons(tp, S, pos, bpm.TARGET[pos][1]), bpm.TARGET[pos][0])
        tp = tp[tp.fwd_M7.notna() & tp.draft_year.isin(years)].reset_index(drop=True)
        tp["adp"] = [book[c][0].get(i, book[c][0].get((bpm.name_key(n), pos), np.nan))
                     for c, i, n in zip(tp.draft_year, tp.gsis_id, tp.name)]
        tp["adp_filled"] = tp.adp.fillna(tp.draft_year.map(lambda c: book[c][1] + 1))
        y, g, s = tp.hit.to_numpy(float), tp.draft_year.to_numpy(int), -tp.adp_filled.to_numpy(float)
        r = {"n": len(tp), "hits": y.sum(), "classes": len(set(g)), "with_adp": tp.adp.notna().sum(),
             "hits_without_adp": y[tp.adp.isna()].sum(),
             "auc": {"ADP": auc(y, s), "K0": auc(y, tp.fwd_K0), "M7": auc(y, tp.fwd_M7)}}
        for b in ("K0", "M7"):
            q = tp[f"fwd_{b}"].to_numpy(float)
            iv = {h: boot(y, s, q, g, h) for h in ("player", "class")}
            read = ("ADP better" if min(i["lo"] for i in iv.values()) > 0 else
                    f"{b} better" if max(i["hi"] for i in iv.values()) < 0 else "no reliable gap")
            r[f"ADP_minus_{b}"] = {"gap": r["auc"]["ADP"] - r["auc"][b], **iv, "read": read}
        res[f"{pos} {era}"] = r
        rows.append(tp[["pos", "class", "name", "gsis_id", "pick", "hit", "fwd_K0", "fwd_M7", "adp", "adp_filled"]].assign(era=era))
finish("N4", res, pd.concat(rows))
