"""Every number the model card quotes for M7's edge over draft slot alone (K0), from M7-oof.csv.

Gain = K0 log loss minus served-M7 log loss, per player, on forward out-of-fold rows (positive = M7 better).
Intervals and shares resample whole draft classes (the builder's class_bootstrap). The selection-adjusted
p-value asks how often the best of F1, F2 and F3 would gain this much with no true edge: the same class
resamples, each variant's gain centred on zero, largest of the three. It covers those three variants only.
Exploratory: these classes have been examined many times and the 2016 cut was chosen after seeing them.

    python notes/prospect-research/experiments/m7_edge_table.py           # print the card block
    python notes/prospect-research/experiments/m7_edge_table.py --check   # exit 1 if the card's block differs
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
import pandas as pd

EXP = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(EXP), str(EXP.parents[2] / "projections")]
import build_prospect_model as bpm  # noqa: E402
from m4_monitor import slope  # noqa: E402

CARD = EXP.parent / "model-card.md"
START, END = "<!-- M7-EDGE:START (m7_edge_table.py) -->", "<!-- M7-EDGE:END -->"
SERVED = {"QB": "F2", "RB": "F2", "WR": "F3", "TE": "F1"}
N = 200_000   # draws: the second decimal of a share and the fourth of an interval stop moving


def boot(d, base="p_K0", n=N):
    return bpm.class_bootstrap(d.y.to_numpy(float), d[base].to_numpy(float), d.p_M7.to_numpy(float),
                               d["class"].to_numpy(), n=n)


def gain(d):
    return bpm.ll(d.y, d.p_K0) - bpm.ll(d.y, d.p_M7)


def adjusted_p(d, seed=7):
    y = d.y.to_numpy(float)
    nll = lambda c: -(y * np.log(p := d[c].clip(1e-4, 1 - 1e-4)) + (1 - y) * np.log(1 - p))   # noqa: E731
    g = pd.DataFrame({f: nll("p_K0") - nll(f"p_{f}") for f in ("F1", "F2", "F3")}).groupby(d["class"])
    tot, size = g.sum().to_numpy(), g.size().to_numpy()
    obs = tot.sum(0) / size.sum()
    k = np.random.default_rng(seed).integers(0, len(size), (N, len(size)))
    null = tot[k].sum(1) / size[k].sum(1)[:, None] - obs
    return float((null.max(1) >= obs.max()).mean())


def block():
    d = pd.read_csv(EXP / "M7-oof.csv")
    rec = json.loads((EXP / "M7.json").read_text(encoding="utf-8"))["results"]
    d["p_M7"] = np.select([d.pos == p for p in SERVED], [d[f"p_{f}"] for f in SERVED.values()], np.nan)
    assert d.p_M7.notna().all() and not d.duplicated(["pos", "gsis_id"]).any()
    out = [START, "", "| Draft classes | Players / hits | Gain per player | 90% interval | Share of resamples M7 wins |",
           "|---|---|---|---|---|"]
    for lo in range(2013, 2021):
        x = d[d["class"] >= lo]
        b = boot(x)
        out.append(f"| {lo} on | {len(x)} / {int(x.y.sum())} | {gain(x):+.4f} | {b['lo']:+.4f} to {b['hi']:+.4f} | {b['p']:.0%} |")
    out += ["", "| Position (served) | Players / hits | Gain, all classes | 90% interval | Share M7 wins | "
            "Gain, 2013 to 2015 | Gain, 2016 on | Selection-adjusted p |", "|---|---|---|---|---|---|---|---|"]
    for pos, f in SERVED.items():
        x = d[d.pos == pos]
        r = rec[f"{pos}{x.cut.iloc[0]}"]
        saved = r["candidates"][f]["vs_K0"]
        # the older card table is the same rows: log loss, share (4,000 draws) and slope must equal M7.json
        assert abs(bpm.ll(x.y, x.p_M7) - r["logloss"][f]) < 1e-9 and abs(bpm.ll(x.y, x.p_K0) - r["logloss"]["K0"]) < 1e-9
        assert abs(boot(x, n=4000)["p"] - saved["boot"]["p"]) < 1e-9
        assert abs(boot(x, "p_M4", 4000)["p"] - r["candidates"][f]["vs_M4_boot"]["p"]) < 1e-9
        assert abs(slope(x.y, x.p_M7) - saved["cand"]["slope"]) < 5e-3
        b, late = boot(x), x["class"] >= 2016
        out.append(f"| {pos}{x.cut.iloc[0]} ({f}) | {len(x)} / {int(x.y.sum())} | {gain(x):+.4f} | {b['lo']:+.4f} to {b['hi']:+.4f} | "
                   f"{b['p']:.0%} | {gain(x[~late]):+.4f} (n {(~late).sum()}) | {gain(x[late]):+.4f} (n {late.sum()}) | {adjusted_p(x):.2f} |")
    te = d[d.pos == "TE"]
    out += ["", f"TE forecast {te.p_M7.mean():.0%} against {te.y.mean():.0%} observed; beats the fold base rate in "
            f"{boot(te, 'p_BASE', 4000)['p']:.1%} of 4,000 resamples.", "", END]
    return "\n".join(out)


if __name__ == "__main__":
    text = block()
    if "--check" in sys.argv:
        ok = text in CARD.read_text(encoding="utf-8").replace("\r\n", "\n")
        print("card block matches M7-oof.csv" if ok else "card block differs from M7-oof.csv; paste this one:\n" + text)
        sys.exit(not ok)
    print(text)
