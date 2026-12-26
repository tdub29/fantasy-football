"""Served table for N1, the superflex top-24 QB chance (ledger-n.md), built from N1-oof.csv without rescoring.

curve: bpm.fit_baseline (4-knot spline in log pick, C 0.1) on every linked QB, classes 2008 to 2022, at picks 1 to
262. Read for classes 2023 on. past: each 2013 to 2022 QB's own forward out-of-fold chance, by Sleeper id, so a
player whose outcome is known never shows a chance fitted on that outcome.

    python notes/prospect-research/experiments/n1_freeze.py
"""
import hashlib
import json
import pathlib
import sys

import numpy as np
import pandas as pd

EXP = pathlib.Path(__file__).resolve().parent
ROOT = EXP.parents[2]
sys.path.insert(0, str(ROOT / "projections"))
import build_prospect_model as bpm  # noqa: E402

SRC, OUT = EXP / "N1-oof.csv", ROOT / "site" / "data" / "prospect-sf-qb.js"


def main():
    d = pd.read_csv(SRC)
    assert (len(d), int(d.hit.sum()), d["class"].min(), d["class"].max()) == (158, 45, 2008, 2022)
    fit = bpm.fit_baseline(np.log(d[["pick"]].to_numpy(float)), d.hit.to_numpy(float), None)
    curve = fit.predict_proba(np.log(np.arange(1, 263, dtype=float))[:, None])[:, 1]
    assert (np.diff(curve) < 0).all(), "a later pick must not raise the chance"
    # The independent reviewer's own refit, 2026-12-26.
    for pk, v in {1: .954, 5: .808, 10: .676, 20: .506, 32: .385, 50: .279, 75: .199, 100: .151, 250: .040}.items():
        assert abs(curve[pk - 1] - v) < .001, (pk, curve[pk - 1])
    model = json.loads((ROOT / "site/data/prospect-model.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
    ids = {(r["n"], r["y"], r["pk"]): k for k, r in model["nfl"].items() if r["p"] == "QB" and not r.get("nocfb")}
    fwd = d[d.fwd_N1.notna()]
    past = {ids[k]: round(float(p), 4) for k, p in zip(zip(fwd.name, fwd["class"], fwd.pick), fwd.fwd_N1) if k in ids}
    want = {k for (_, y, _), k in ids.items() if y <= 2022}
    print("no forward chance, so none is shown:", [model["nfl"][k]["n"] for k in sorted(want - set(past))])
    body = {"modelId": "n1-superflex-qb-top24", "source": "N1-oof.csv",
            "source_sha256": hashlib.sha256(SRC.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
            "fit": {"n": len(d), "events": int(d.hit.sum()), "classes": [2008, 2022]},
            "curve": [round(float(v), 4) for v in curve], "past": past}
    OUT.write_text("// Frozen by notes/prospect-research/experiments/n1_freeze.py. Do not hand-edit; a refit is a new model version.\n"
                   f"window.PROSPECT_SF_QB={json.dumps(body, separators=(',', ':'))};\n", encoding="utf-8", newline="\n")
    print(len(past), "past QBs;", OUT.name)


if __name__ == "__main__":
    main()
