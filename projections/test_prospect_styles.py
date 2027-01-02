import numpy as np
import pandas as pd

import prospect_styles as ps


def totals(n, run, seed):
    rng = np.random.default_rng(seed)
    att = rng.integers(300, 900, n)
    d = pd.DataFrame({"games": 30, "rush_att": (att * run).astype(int), "pass_att": att})
    d["rush_yds"], d["plays_qb"] = d.rush_att * 5, d.rush_att + d.pass_att
    d["pass_comp"], d["pass_yds"] = (d.pass_att * .62).astype(int), d.pass_att * 7
    d["weight"] = rng.normal(215, 8, n)
    return d


def test_runner_and_passer_split_and_a_thin_career_is_uncertain():
    tot = pd.concat([totals(40, 0.1, 1), totals(40, 0.6, 2)], ignore_index=True)
    m = ps.StyleModel("QB").fit(tot)
    P = m.proba(tot)
    assert np.allclose(P.sum(1), 1)
    assert set(P[:40].argmax(1)).isdisjoint(P[40:].argmax(1))
    thin = tot.iloc[[79]].copy()
    thin[["games", "rush_att", "pass_att", "plays_qb", "rush_yds", "pass_comp", "pass_yds"]] = [1, 3, 5, 8, 15, 3, 35]
    thin["weight"] = np.nan
    assert m.limited(thin)[0] and not m.limited(tot)[0]
    assert abs(m.transform(thin)[0, 0]) < abs(m.transform(tot.iloc[[79]])[0, 0])   # run share pulled to the middle


def test_training_rows_alone_set_the_groups():
    tot = totals(60, 0.2, 3)
    a = ps.StyleModel("QB").fit(tot).centers()
    later = totals(60, 0.7, 4)
    m = ps.StyleModel("QB").fit(tot)
    m.proba(later)
    assert np.allclose(a, m.centers())


def test_frozen_groups_load_with_one_name_each():
    for pos, m in ps.load_frozen().items():
        assert len(set(m.names_)) == m.k_ == len(m.describe())
        assert np.isfinite(m.centers().to_numpy()).all()
        assert not set(ps.inputs(pos)) & {"pick", "log_pick", "round", "hit", "best_ppg"}
