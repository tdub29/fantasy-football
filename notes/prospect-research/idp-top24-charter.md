# IDP prospects: chance of a top-24 season, charter

Locked 2027-01-02, before any 1999 to 2007 draft class was joined to an NFL outcome.
Code: `projections/build_idp_top24.py`. Replaces: the order across positions on #prospects/IDP (IDP1 model M0).

**Decision.** Which rookie defender to take in yuH: 10 teams, two IDP_FLEX each, so about 20 start. A rookie matters
when he becomes startable. The live order targets total points over three seasons, which rewards positions that
pile up bench-level points.

**Outcome.** At least one top-24 season by total yuH points in NFL years 1 to 3, ranked among all defenders.

**Model (role).** Logistic on log pick, one slope, a N(0, 1) shift per role. No tuning. Trained on classes 2008 to
2023 (2,045 picks, 90 hits). Roles come from draft listing, combine listing and weight only: EDGE, IDL, OFF, RUSH
(LB listed DE/EDGE/DL or at 245 lb or more), CB, S, or DB when nothing says which.

**Compared with.** The live order (draft-pick curve per position on three-year points, built here) and a pick-only
logistic. No public IDP rookie ranking is archived for these classes, so none is beaten or claimed.

**Confirmation set.** Classes 1999 to 2007: 1,120 drafted defenders, 91.5% with an NFL id, 68% with a combine row
(none in 1999). One run, `--confirm`, which refuses to run twice.

**Pass, all four required.**
1. Mean within-class AUC above the live order in at least 90% of 4,000 class draws (seed 7).
2. Log loss below pick-only in at least 90% of draws.
3. Top-24 players in the model's top 10 per class, mean not below the live order.
4. Calibration slope 0.75 to 1.25.

If it fails, the live order stays and these classes are spent.

**What was already looked at (classes 2008 to 2023).** Nine candidates: pick, position, role, role with its own slope,
role with college production, and value-over-replacement versions by position and role, and role points curves. Three
linebacker weight cuts (245, 250, none). Role was chosen for top-10 hits; position alone had a slightly better AUC and
log loss. Forward folds 2013 to 2023: AUC 0.8605 against 0.8294, top-10 hits 2.45 against 2.00, slope 0.89.

**Known limits.**
- The test runs backward in time: trained on later classes, tested on earlier ones. It tests whether the role pattern
  is real, not whether it holds in future. Classes 2024 on are the forward test, first scored after Week 18 of 2026.
- nflverse recorded no TFL or QB hits for parts of 2003 to 2007. They are estimated from sacks, tackles and passes
  defended. Doing the same to 2008 to 2024 keeps 0.909 of top-24 seasons and shrinks the model's AUC edge (0.038 to
  0.029), so the estimate does not favor the model. Classes 1999 and 2000 need no estimate and are reported by class.
  (Corrected after review: QB hits for 1999 to 2002 run at about half their later volume, so those classes are thin too.
  Estimating them changes no label. The run also missed 2006, whose tackles for loss total 1 rather than 0. With that
  fixed one top-24 season swaps, no prospect's label changes and the result is the same.)
- 1999 has no combine data, so all its defensive backs are in the unresolved group.
- The earlier page's role rule split 149 defensive backs by their later NFL listing. This rule does not.

## Result, scored once 2027-01-02: FAIL, the live order stays

1,120 picks, 41 with a top-24 season. Within-class AUC 0.851 against 0.802 for the live order, ahead in 87.2% of class
draws (90% required). Log loss beat pick-only in 99.3%. Top-10 hits 2.11 against 2.00 (57% of draws). Calibration slope
1.00, but it expected 1.30 times the hits that happened. The live order was ahead or tied on AUC in classes 2000, 2003,
2004 and 2007. These classes are spent.

## Independent review, 2027-01-02: accepted with fixes, the FAIL stands

The reviewer reran the test and got the same numbers. With 41 hits it means "not shown", not "disproved". The 2001 class,
with one hit, supplies most of the AUC gain; without it the gain is 0.008. A t interval on the gain is 0.049 [-0.037, 0.135].

Next test, replacing the 2024-alone plan: classes 2024 to 2028 together, after the 2030 season, under the same four
requirements. One class cannot decide this. 2024 is reported alone after Week 18 of 2026 as a description only, and its
points to date were already visible when this was locked.
