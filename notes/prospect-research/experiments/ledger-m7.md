# Experiment ledger: M7, why draft slot alone (K0) beats M6, and pre-registered fixes

Owner request (Trevor, 2026-11-28): find out by position why draft position alone beat the last candidate,
then test the most promising fixes now on existing history, draft-day inputs only, same players, chronological
draft-class folds, judged on log loss and calibration against K0. Previously examined seasons are development
evidence; any new candidate stays research unless it earns promotion. M6 stays served (owner decision).

## Row-level evidence first (2026-11-28)

`m6_feature_families.py`, `m6b_landing_athleticism.py` and `m6c_offset_ridge.py` now write `M6-oof.csv`,
`M6b-oof.csv` and `M6c-oof.csv`: player id, name, draft class, fold (the forward test class), position, pick,
y, and every model's held-out probability on identical rows. Each script reads its CSV back and asserts every
model's log loss equals the JSON value (|diff| < 1e-12). Rerun on the same source state as the committed
JSON (DB and nflverse cache copied from the main checkout, not refreshed): M6 reproduces to the last digit.

## Diagnosis (`m7_diagnose_fix.py --diagnose`, `M7-diagnosis.json`, from M6-oof.csv plus per-fold refits)

Log loss by pick band, forward folds, K0 / M4 / M6 (n):

| Hit line | R1 (1-32) | R2 (33-64) | R3 (65-100) | Day 3+ (101+) | Slope K0 / M4 / M6 |
|---|---|---|---|---|---|
| QB12 | 0.716 / 0.741 / 0.822 (28) | 0.684 / 0.743 / 0.729 (7) | 0.108 / 0.093 / 0.133 (15) | 0.213 / 0.223 / 0.215 (55) | 0.89 / 0.91 / 0.71 |
| RB24 | 0.293 / 0.304 / 0.281 (14) | 0.604 / 0.642 / 0.636 (28) | 0.725 / 0.701 / 0.705 (28) | 0.406 / 0.388 / 0.417 (153) | 0.91 / 1.05 / 0.79 |
| WR24 | 0.716 / 0.674 / 0.726 (45) | 0.624 / 0.645 / 0.646 (53) | 0.521 / 0.490 / 0.528 (43) | 0.141 / 0.149 / 0.150 (182) | 1.07 / 1.12 / 0.90 |
| TE12 | 0.753 / 0.617 / 0.807 (9) | 0.810 / 0.727 / 0.861 (16) | 0.578 / 0.558 / 0.536 (23) | 0.237 / 0.250 / 0.233 (82) | 0.79 / 1.04 / 0.73 |

Why, by position:
- QB: no profile signal survives the folds. M4's talent-score coefficient is negative in 9 of 10 forward folds;
  M6's coefficients flip sign (aya 70%, weight 60%, age 60%, team pass attempts 70% positive). With 20 hits the
  extra terms only add variance: M6 loses most in round 1 (0.822 vs 0.716) and runs overconfident (0.71).
- RB: profile helps on later picks. M4 beats K0 in round 3 and day 3 (0.701 / 0.388 vs 0.725 / 0.406); its
  talent coefficient is positive in 11 of 11 folds. M6 gives that back in round 2 and day 3 (slope 0.79).
- WR: M4 gains in rounds 1 and 3; M6 loses in every band. Its unstable terms are team pass attempts (36%
  positive) and weight (64%).
- TE: M4 gains in rounds 1 to 3; M6 is overconfident in rounds 1 and 2 (0.807 / 0.861 vs K0 0.753 / 0.810).
- M4 vs M6: M4 compresses the builder's talent inputs (QB rush_ypg_best, comp_final, draft_age, power; RB
  ryptpa_final, scrim_ypg, weight, speed_score, stars; WR ryptpa_career, early, stars; TE ryptpa_best,
  speed_score, power) into one fold-local percentile and fits three parameters (IRLS lambda 1, straight line in
  log pick). M6 drops recruiting stars, conference power and early declare, adds landing and age, and fits a
  three-term capital spline plus 7 to 9 standardized features at C 0.1: slopes 0.71 to 0.90 (overfit). Median
  imputation is not the cause: fold medians barely move (speed score, 16-22% missing, ranges about 2-4 points;
  team volume 6-7% missing).

## Pre-registered fixes (locked 2026-11-28 before any candidate score was read; committed before scoring)

All three: K0 log-odds as a fixed offset (K0 refit on each fold's training rows), plus a ridge adjustment with
a free intercept. Lambda from {0.3, 1, 3, 10, 30, 100} by inner leave-one-class-out on the fold's training
classes only (ties go to the larger lambda). Same rows as `M6-oof.csv`, same charter forward folds and embargo,
same hit lines (QB/TE 12, RB/WR 24). One run each, no iteration.
- F1: one feature, M4's talent score (fold-local percentile of the builder's talent model, rebuilt inside every
  outer and inner fold as M4 does), z-scored on the training rows.
- F2: F1 plus talent score x 1(pick >= 65), so the profile can matter more from round 3 on.
- F3: the talent model's own inputs (as listed above) as separate z-scored features, missing set to 0 plus one
  0/1 indicator per input (tests whether compressing them into one score is what helps).

Not tried, with reason: partial pooling across positions (M4 already wins at RB/WR/TE without it; a pooled
fit needs per-position windows and is a larger change); monotone constraints (a single talent coefficient
already carries the sign); dropping families from M6 by ablation (the ablations above were read on the forward
folds, so selecting on them would be fit to the test classes).

Scored against K0, M4 and M6 (`M6-oof.csv`): log loss, class-bootstrap win probability vs K0 (and vs M4 and
M6), calibration slope and intercept, M7 slices with n by pick band, era and band x era. Every configuration
is listed in `M7.json`; row-level predictions in `M7-oof.csv`, checked against the JSON in code.

Promotion rule, per position: F log loss < K0 log loss AND calibration slope in 0.75-1.25. A candidate that
passes is served at that position with the same card copy rules and an additive breakdown; anything else stays
research on a branch. If more than one passes at a position, the lowest log loss is served.

## Result (2026-11-28, `M7.json`, `M7-oof.csv`; one run, scored after the lock commit 046560d)

Forward log loss on M6-oof.csv's rows; win = share of draft-class bootstrap resamples where F beats K0.

| Hit line | K0 / M4 / M6 | F1 (win, slope) | F2 (win, slope) | F3 (win, slope) | Promoted |
|---|---|---|---|---|---|
| QB12 (105 / 20) | 0.3634 / 0.3772 / 0.3991 | 0.3634 (48%, 0.90) | 0.3610 (57%, 0.90) | 0.3843 (28%, 0.79) | F2 |
| RB24 (223 / 64) | 0.4640 / 0.4538 / 0.4722 | 0.4636 (49%, 0.83) | 0.4547 (84%, 0.88) | 0.4692 (34%, 0.74) | F2 |
| WR24 (323 / 54) | 0.3510 / 0.3491 / 0.3617 | 0.3459 (73%, 0.86) | 0.3434 (78%, 0.89) | 0.3433 (83%, 0.85) | F3 |
| TE12 (130 / 25) | 0.4035 / 0.3883 / 0.4039 | 0.4008 (99%, 0.80) | 0.4015 (99%, 0.80) | 0.4014 (82%, 0.79) | F1 |

F1 at QB ties K0 to four decimals and is not lower, so it fails. Every other F1/F2 passes;
F3 fails at QB (worse) and RB (slope 0.74). Served per the locked tie rule (lowest log loss): QB F2, RB F2, WR F3,
TE F1. Versus M4 they win in QB 88%, RB 47%, WR 80%, TE 34% of resamples, so at RB and TE they do not beat M4.

Slices (log loss, n), K0 vs served candidate:
- QB: round 2 0.684 vs 0.608 (7) carries most of the gain; round 1 0.716 vs 0.708 (28); day 3 0.213 vs 0.223 (55);
  2013-2019 0.325 vs 0.320 (75); 2020+ 0.458 vs 0.463 (30, worse). Fragile: 57% bootstrap, 5 of 10 classes.
- RB: round 3 0.725 vs 0.654 (28), day 3 0.406 vs 0.402 (153), round 2 0.604 vs 0.622 (28, worse); 2020+ 0.432 vs
  0.431 (77).
- WR: round 1 0.716 vs 0.686 (45), round 3 0.521 vs 0.465 (43), round 2 0.624 vs 0.649 (53, worse); 2020+ 0.323 vs
  0.321 (123).
- TE: gains are small (round 1 0.753 vs 0.752, round 2 0.810 vs 0.800, round 3 0.578 vs 0.582 worse); 2020+ 0.289 vs 0.281 (39). Forecast 24% vs 19% observed; beats the fold
  base rate in 89.2% of resamples (bar 90%).

Final fits (`m7_freeze.py`, lambda by inner leave-one-class-out on all mature classes): QB F2 0.3, RB F2 10,
WR F3 30, TE F1 3; 905 drafted players 2014+. Serving is wired on this branch for independent review; it is not
on main until that review passes. M6b, M6c and the non-served F configurations stay research.
