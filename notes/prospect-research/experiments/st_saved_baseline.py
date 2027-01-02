"""Second comparison for ledger-st.md: the ST candidates against the M7 predictions saved on 2026-11-28 (M7-oof.csv),
because recomputing M7 on today's store does not reproduce them. Reads the ST-*-oof.csv files; fits nothing."""
import json

import pandas as pd

import st_style as st

out = {}
ref = pd.read_csv(st.EXP / "M7-oof.csv")
for pos, v in st.SERVED.items():
    d = pd.read_csv(st.EXP / f"ST-{pos}-oof.csv").merge(ref[ref.pos == pos][["gsis_id", f"p_{v}"]], on="gsis_id", validate="1:1")
    y, g, base = d.y.to_numpy(float), d["class"].to_numpy(int), d[f"p_{v}"].to_numpy(float)
    new = g >= 2020
    r = {"n": len(d), "saved_M7": st.bpm.ll(y, base), "recomputed_M7": st.bpm.ll(y, d.p_M7.to_numpy(float))}
    for c in ("S1", "S2", "S3"):
        p = d[f"p_{c}"].to_numpy(float)
        r[c] = {"logloss": st.bpm.ll(y, p), **st.bpm.class_bootstrap(y, base, p, g),
                "gain_2020_on": st.bpm.ll(y[new], base[new]) - st.bpm.ll(y[new], p[new])}
    out[pos] = r
    print(pos, {k: (round(x, 4) if isinstance(x, float) else {a: round(b, 4) for a, b in x.items()} if isinstance(x, dict) else x) for k, x in r.items()})
(st.EXP / "ST-saved-baseline.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
