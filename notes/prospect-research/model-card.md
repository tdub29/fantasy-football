# Prospect model card

Built 2026-09-27 by `projections/build_prospect_model.py`, revised 2026-09-28 after a review. The
builder rewrites every number between the METRICS markers below on each run, so those tables always
describe the shipped file (`site/data/prospect-model.js`). The prose above the markers is
hand-written; if a rebuild flips a verdict, the verdict lines in the block say so and this section
needs a reread.

Spec and evidence: `wr-te-models.md`, `rb-qb-methodology.md`, `dynasty-domain-bakery.md`. Data and
its verified coverage: `data-sources.md`.

## Bottom line

**Every position now ships the draft-only hit probability.** Draft capital is the forecast; the
college talent score is a pre-draft profile, not a forecast, at QB, RB, WR and TE alike.
**For drafted players the site's prospect score and hit-line chance (QB/TE top-12, RB/WR top-24) come
from M7**, draft slot plus a college-profile adjustment (section "M7"). **Its edge over draft slot alone is
unproven at every position.** M7 covers 905 of the 960 drafted players on file; the other 55 have no M7 row
and read the draft-only spline (K0), labelled. College players with a mock pick read K0 at that pick, with
pre-draft accuracy unvalidated. M6, served before M7, stays in the file as a fallback no card uses now.

- **WR and RB** changed. On the 2008-2019 development classes, talent + capital beats the spline
  draft-only curve clearly (WR log loss 0.3459 to 0.3200, RB 0.4397 to 0.4206, 99% and 98% of
  class bootstrap resamples). On the untouched 2020-2023 classes it loses: WR 0.3236 to 0.3386,
  RB 0.4314 to 0.4336. The ship rule needs all three runs, so both ship draft-only.
- **QB and TE** were draft-only before and still are. QB talent + capital loses on development
  (0.3745 to 0.3916); TE wins the holdout (0.2895 to 0.2813) on 6 hits but ties on development
  (54% of resamples).
- **Why WR fell apart on the holdout:** the early-declare flag. On 2008-2019, four-year receivers
  hit 5% of the time; on 2020-2023 they hit 11% (Michael Pittman, Chris Olave, Rashee Rice, Puka
  Nacua, Zay Flowers). The COVID extra year of eligibility is the likely reason, and it is a shift
  the history cannot price yet.

The conclusion does not depend on which capital curve is the baseline: talent + capital also loses
the holdout to the old straight line in log pick at QB, RB and WR.

## Charter v2 research, 2026-10-03 to 2026-10-04

Rules, candidates and every number: `validation-charter-v2.md`, `experiments/ledger.md`,
`experiments/ledger-b.md`, the per-candidate JSON beside them, and three independent reviews in
`experiments/review-*.md`. Data now comes from a local SQLite store (`projections/prospect_db.py`);
coverage by class is in `data-coverage.md`.

**After the draft (capital known): draft-only stays at every position, now on firmer evidence.**
Fifteen candidates (A0-A14) were scored on identical embargoed forward folds, 2013 to the last mature
class. One passed the numeric rules (A10, a 50/50 blend at RB) and was rejected on review: v1's
feature sets were pruned on every class, including the ones used to test, so any candidate built on
them is flattered, and two classes carried that pass. A14 removes the leak by choosing features
inside each training fold; it loses to draft capital alone at QB, RB and TE and does not clear the
bootstrap at WR. The 2020-2023 classes are spent as a holdout, so 2024-2026 predictions are frozen
in `experiments/prospective-2024-2026.json` for scoring from January 2027.

**Before the draft: a real forecast now exists.** v1 trained only on drafted players, so its college
numbers were conditional on a draft that has not happened. Population B (`prospect_population.py`)
holds every FBS QB/RB/WR/TE who left college since 2008, drafted or not, about 8,100 mature exits,
with undrafted NFL players linked and never-played players as real zeros. Fit on all of them, the
college profile beats recruiting stars by a wide margin on forward folds at every position (log loss
WR 0.093 to 0.062, RB 0.155 to 0.099, TE 0.144 to 0.100, QB 0.147 to 0.116). Most of that is
separating who gets drafted at all: among drafted players alone the AUC is 0.70-0.74, against
0.52-0.61 for stars (review B). The draft-bucket model built on the same features predicts the round
range far better than base shares (multiclass log loss 0.52 to 0.34 at WR), but it is not shipped.

**What ships (2026-10-04, after eleven reviews).** A pre-draft hit chance for the next draft class at
**WR and RB**, from career-stage models: every FBS player who left college since 2008 adds one row per
completed season, so a junior is compared with juniors, with no exit assumed and C tuned inside
training data. Replayed on the 2012-2021 seasons through the served code (`prospect_serving_backtest.py`):
- **WR (S6n4, completed seasons plus his team's first 4 games, rescaled on returners)** beats
  recruiting stars plus college year (log loss 0.080 to 0.062, AUC 0.77 to 0.90) and the previous S3
  (0.065 to 0.062, 99.9% of season resamples). Average forecast ran 8% high over all replays and 2% low
  on each season's top 60. Known risk: on first-eligible receivers it is under-confident (slope 1.22,
  in band in 58% of resamples). No number until his team has played 4 games.
- **RB (S4n4, completed seasons plus his team's first 4 games this season)** beats stars plus college
  year (log loss 0.148 to 0.118) and the completed-seasons model S3 (0.121 to 0.118, 92% of season
  resamples). Ratio 1.03 overall, 0.97 first-eligible, 1.04 on the top 60. Known risk: the top-60
  calibration slope (0.79) clears its 0.75 floor in only 68% of resamples. No number until his team
  has played 4 games or if he has no stat line this season.

- **RB sophomores (YL1, later classes)**: a model fit only on players who finished a freshman season and
  played the next one. Replayed on 2012-2019, it beats stars plus college year (log loss 0.255 to 0.242,
  94% of resamples) and runs 7% low (10% on each season's top 30). Fragile: calibration held in 67% of
  resamples (53% on the top 30), and among drafted players it ranks no better than stars. Freshmen and
  every other position get no later-class number.

TE and QB fail the serving backtest; WR with live games ran 31% high; the first version, an
exit-scenario transform, was pulled when the backtest found it 2x low for first-eligible players.
Everything after the draft is still draft capital alone.

## Displayed cut model (prospect score and QBx/RBx chances), scored 2026-11-24

**What this section's scoring put on the site on 2026-11-24: the charter's draft-only spline, at the hit line, from a frozen file.**
Drafted cards have since moved to M6 and then M7 (sections below). From
2026-10-11 to 2026-11-24 the prospect card hero, the chance boxes and the board's default sort came
from a different model: one logistic per position and cut on log(pick) and the talent percentile
(ts), L2 lambda 1, refit in the browser on every labelled row each time the data file changed. It had
no fold test, freeze or card entry, and the code comment claiming it "matched or beat pick alone" on
holdout classes had no artifact behind it. It has now been scored and it fails.

Scoring: `python notes/prospect-research/experiments/m4_cut_model.py` (results `experiments/M4.json`, ledger `experiments/ledger-m4.md`,
row-level held-out predictions `experiments/M4-oof.csv`). Three models on identical rows and the
charter's folds: M4 (the shipped spec, with ts rebuilt inside each fold from the builder's talent
model, so no row's ts saw its own or a later class), PICK (the same logistic on log pick alone, the
spec's own fallback) and K0 (the frozen baseline: restricted cubic spline in log pick, C 0.1).
Population A, classes 2008 to the last mature class. Nothing was tuned: lambda, cuts and features are
the shipped values. Configurations run: those three models, both cuts, forward and leave-one-class-out,
plus one sensitivity that trains only on classes 2014+ (what the browser fit could see); all listed in
the JSON. Rule 6 (independent review) passed; see below.

Forward folds (2013 to last mature class), log loss and Brier, lower is better. Slope is the
calibration slope of out-of-fold logits (band 0.75-1.25). Boot is the share of 4,000 class bootstrap
resamples where M4 beats K0 (needs 90%).

| Cut | n / hits | Log loss K0 / PICK / M4 | Brier K0 / PICK / M4 | Boot | Slope K0 / M4 | 2020+ K0 / M4 | LOCO K0 / M4 | M4 fails rules |
|---|---|---|---|---|---|---|---|---|
| QB12 (hit line) | 105 / 20 | 0.3634 / 0.3602 / 0.3772 | 0.1126 / 0.1132 / 0.1167 | 16% | 0.89 / 0.91 | 0.4582 / 0.4638 | 0.3745 / 0.3874 | 1, 2, 3, 4 |
| RB24 (hit line) | 223 / 64 | 0.4640 / 0.4586 / 0.4538 | 0.1457 / 0.1461 / 0.1450 | 89% | 0.91 / 1.05 | 0.4316 / 0.4306 | 0.4400 / 0.4276 | 3 |
| WR24 (hit line) | 323 / 54 | 0.3510 / 0.3574 / 0.3491 | 0.1115 / 0.1119 / 0.1086 | 60% | 1.07 / 1.12 | 0.3227 / 0.3274 | 0.3586 / 0.3494 | 3, 4 |
| TE12 (hit line) | 130 / 25 | 0.4035 / 0.3923 / 0.3883 | 0.1239 / 0.1203 / 0.1187 | 68% | 0.79 / 1.04 | 0.2895 / 0.2867 | 0.4297 / 0.4275 | 3 |
| QB6 | 76 / 12 | 0.4298 / 0.4205 / 0.4203 | 0.1338 / 0.1326 / 0.1317 | 87% | 0.58 / 0.64 | 0.5356 / 0.5224 | 0.2708 / 0.2744 | 2, 3, 5 |
| RB12 | 223 / 37 | 0.3392 / 0.3383 / 0.3392 | 0.0992 / 0.1001 / 0.1004 | 52% | 1.22 / 1.36 | 0.3446 / 0.3381 | 0.3356 / 0.3339 | 1, 3, 5 |
| WR12 | 323 / 28 | 0.2718 / 0.2773 / 0.2662 | 0.0799 / 0.0807 / 0.0778 | 89% | 0.69 / 0.79 | 0.2568 / 0.2484 | 0.2704 / 0.2654 | 3 |
| TE6 | 114 / 8 | 0.2265 / 0.2289 / 0.2299 | 0.0602 / 0.0599 / 0.0602 | 13% | 1.03 / 1.08 | 0.1638 / 0.1656 | 0.2968 / 0.3041 | 1, 2, 3, 4 |

Class-level 90% intervals overlap everywhere: for example WR24 log loss K0 0.311-0.394, M4
0.303-0.399; RB24 K0 0.413-0.515, M4 0.409-0.498; the per-player gain of M4 over K0 has a 90% interval
spanning zero at every cut. Calibration intercepts (slope free) and slices by round with n are in
`M4.json`. PICK fails too (every cut), so the logistic in log pick is not a better draft curve than the
spline. Where M4 looks best (RB24, WR12, TE12) the margin is inside class-to-class noise. The 2014+
sensitivity passes the numeric rules at RB24 only, for M4 and PICK both; it is not the charter population and was not
pre-registered, so it decides nothing.

**Decision.** The cut model is rejected at every position and cut, and the charter baseline stays.
The site now reads `site/data/prospect-cut-model.js`, written by the same script with `--freeze`: K0
at the hit line only (QB/TE top-12, RB/WR top-24; TE served below the charter bar, see below), fit once on every mature
class 2008+ per position, tabulated at picks 1-262. It carries the fit date, git head, source hash, the script's
sha256 (of its LF-normalized bytes, so a CRLF checkout and the committed blob hash alike) and a sha256 of its own object (compact JSON without the sha256 field). The browser fits
nothing. The prospect score is the percentile of the hit-line chance among drafted players in
`prospect-model.js` (classes 2014-2026), so it orders drafted players by pick alone.

Reference-policy check (2026-11-25, same script, same forward folds and rows): K0 against the
training classes' base rate (fold-local, a constant per fold). Bar: K0 beats the base rate in at least
90% of 4,000 draft-class bootstrap resamples (seed 7) at the hit line.

| Hit line | Log loss base / K0 | Gain per player | Boot | 90% interval of gain | LOCO gain |
|---|---|---|---|---|---|
| QB12 | 0.4870 / 0.3634 | +0.124 | 98.5% | +0.028 to +0.215 | +0.121 |
| RB24 | 0.6022 / 0.4640 | +0.138 | 100% | +0.100 to +0.168 | +0.167 |
| WR24 | 0.4515 / 0.3510 | +0.101 | 100% | +0.051 to +0.149 | +0.075 |
| TE12 | 0.4975 / 0.4035 | +0.094 | 88.6% | -0.047 to +0.197 | +0.099 |

TE12 misses the bar. One class drives it (2014: n 10, 0 hits; the reviewer found dropping it gives
100%), and the point gain and leave-one-class-out gain are positive, so this does not show K0 is worse
than the base rate at TE; it shows the advantage is not established. Nothing was refit or re-tuned to
clear the bar. Decision (2026-11-25): TE withheld, base-rate note shown. **Superseded 2026-11-28: TE12 is
served below the charter bar by owner decision** (Trevor: every position must have a prospect score).
Same frozen K0 spec, no tuning. Its record, recomputed from `M4-oof.csv` forward K0 rows (n 130, 25
hits): beats the fold-local base rate in 88.6% of class resamples (bar 90%); calibration slope 0.79,
inside 0.75-1.25, but its 90% class-bootstrap interval is 0.41-1.54 and the slope sits in the band in
only 40% of resamples; forecast 31.3 hits where 25 happened (inside the 95% interval 23.3-39.2). TE
cards carry these numbers in a caution note. The first cuts fail the same bar too (QB6 72.9%, WR12
88.1%, TE6 86.8%; RB12 100%), and none of them is shown either.

Selection optimism (M5, 2026-11-25, `experiments/m5_k0_selection_optimism.py` and `.json`): the K0
spec (restricted cubic spline, 4 knots, C 0.1) was settled on the 2008-2019 classes, which overlap the
forward test classes, so the forward numbers above flatter it by an unknown amount. Two measures:
(1) nested selection: inside each outer forward fold, pick the curve from a fixed grid of 9 specs
(linear to 4-knot splines at several penalties) by inner leave-one-class-out log loss on that fold's
training classes only, then score the outer class; optimism = nested minus fixed-K0 log loss on
identical rows. (2) The 2020+ forward classes, which no spec choice saw. Nothing was tuned.

| Hit line | Fwd log loss K0 / nested | Optimism | Nested slope | 2020+ n / hits | 2020+ K0 slope (90%) | 2020+ beats base |
|---|---|---|---|---|---|---|
| QB12 | 0.363 / 0.392 | +0.029 | 0.68 | 30 / 8 | 0.92 (0.24-1.70) | 85% |
| RB24 | 0.464 / 0.457 | -0.007 | 0.95 | 77 / 20 | 0.97 (0.88-1.32) | 100% |
| WR24 | 0.351 / 0.350 | -0.001 | 1.01 | 123 / 22 | 1.68 (1.34-3.19) | 100% |

Verdict, after the round 5 review (2026-11-28): **only locked rules withdraw a cut.** M5 is reported,
never decisive by itself.
- **QB12 is served.** It passes the locked rules: K0 beats the base rate in 98.5% of resamples and its
  forward slope is 0.89. Reported limitation: with the spec chosen inside each fold, QB's honest
  log loss is 0.392 (not 0.363) and its slope 0.68; on 2020+ (n 30, 8 hits) K0 beats the base rate in
  85% of resamples. Confound: QB's earliest forward fold (2013) has under 3 training classes, so the
  nested run falls back to a linear curve there. The nested-slope test was never a locked rule.
- **RB24 is served**: no optimism, slope 0.97 on 2020+.
- **WR24 is served** (round 7, 2026-11-28). It passes the locked rules: base-rate support 99.98%,
  forward slope 1.07 over all folds, inside 0.75-1.25. The round 5 withdrawal applied the monitor kill
  rule to the 2020+ forward classes, but that rule acts only on classes drafted after the fit
  (draft_year > fit end), and none exist yet; 2020+ is a seen regime check (charter rule 4), reported
  only. Applied that way it would also have killed the served RB24 on 2013-2019. Reported regime
  checks, `m4_monitor.check` on forward out-of-fold K0, not kills:
  - WR24 2020+: 22 hits vs 20.0 forecast, slope 1.69 (95% class-bootstrap 1.30-3.29): K0 is too timid
    for recent receivers (high chances too low, low chances too high). WR 2013-2019: slope 0.85
    (0.45-1.49), 32 hits vs 30.5. WR cards carry this as a caution note.
  - RB24 2013-2019: 44 hits vs 34.2 forecast, outside the 95% interval 26.0-42.4 (K0 under-predicted RB
    hits then), slope 0.92 (0.70-1.49). RB 2020+: 20 hits vs 21.0, slope 0.97.
  - QB12 2013-2019: 12 hits vs 12.7, slope 0.88; 2020+: 8 hits vs 5.9, under the 10-hit floor.
  The monitor first judges WR (and RB) when the 2024 class closes after the 2026 NFL season (about
  2027-01), QB a year later. Nothing refit; the WR table is the same K0 spec as every other cut.

## M6: feature-family model, served by owner decision (2026-11-28)

**Branch `agent/m6b` (for review, not on main): M6c replaces M6 at QB, WR and TE.** M6c keeps draft slot
as a fixed K0 log-odds offset and fits only a ridge adjustment for the other families (lambda by inner
leave-one-class-out, missing inputs set to no adjustment plus a per-family flag). It passed the locked serve
rule (log loss no worse than M6 + 0.001, slope 0.75-1.25) at QB (0.3739 vs 0.3991, slope 0.82), WR (0.3534
vs 0.3617, 0.87) and TE (0.4044 vs 0.4039, 0.77); RB failed (0.4813 vs 0.4722) and stays on M6. M6c still
does not beat draft slot alone anywhere (`experiments/ledger-m6.md`, `M6c.json`). Served from
`prospect-cut-model.js` `m6c` with the same additive breakdown; final lambda 100 at all three positions.

Trevor's decision: the prospect score must visibly use several kinds of evidence at every position, and
cards label the evidence rather than withhold. M6 is a regularized logistic (C 0.1, fold-local imputation
and scaling) on five families: draft capital (the K0 spline in log pick), college production (QB
aya_final, comp_final, rush_ypg_best, starts; RB scrim_ypg, ryptpa_final, dom_best; WR ryptpa_career,
dom_best, breakout_age; TE ryptpa_best, dom_best, breakout_age), athleticism and size (weight,
speed_score), age (draft_age) and landing spot (the drafting team's prior-season pass attempts and PPR
at his position, final before the draft). The spec was fixed in `experiments/ledger-m6.md` before any
score was read; nothing was tuned. Every family had data at every position (30% coverage rule). Missing
from the DB: depth charts, snaps and transactions (so no vacated targets or touches; landing spot is team
volume only) and any composite athleticism score (the combine table gives speed score and weight).

Scored by `experiments/m6_feature_families.py` (`M6.json`) on the charter forward folds, identical rows
to K0, M4 and the base rate from `M4-oof.csv`. Lift = log loss without the family minus log loss with it
(positive = the family helped):

| Hit line | n / hits | Log loss K0 / M4 / M6 | M6 beats K0 | M6 beats base rate | M6 slope | Lift: production / athleticism / age / landing |
|---|---|---|---|---|---|---|
| QB12 | 105 / 20 | 0.3634 / 0.3772 / 0.3991 | 2% | 90% | 0.71 | -0.0041 / -0.0021 / -0.0039 / -0.0233 |
| RB24 | 223 / 64 | 0.4640 / 0.4538 / 0.4722 | 30% | 100% | 0.79 | +0.0038 / -0.0011 / -0.0054 / -0.0072 |
| WR24 | 323 / 54 | 0.3510 / 0.3491 / 0.3617 | 28% | 100% | 0.90 | -0.0090 / -0.0016 / +0.0003 / -0.0019 |
| TE12 | 130 / 25 | 0.4035 / 0.3883 / 0.4039 | 47% | 87% | 0.73 | -0.0078 / +0.0054 / -0.0068 / +0.0011 |

**M6 forecast worse than draft slot alone at QB, RB and WR and tied it at TE**; QB and TE are
overconfident (slopes 0.71 and 0.73, outside 0.75-1.25). The only families that helped were production at
RB, athleticism and landing spot at TE, and age at WR (by 0.0003). It still beats the base rate at RB and
WR in every resample, at QB in 90% and at TE in 87.2% (under the 90% bar; TE cards say so). Served anyway, at
all four positions, by owner decision: each drafted card shows that position's check in plain words and an
additive per-player breakdown. Each family's log-odds contribution (coefficient times his centred, scaled
value) is split into percentage points by exact Shapley, so the parts sum to his chance minus a typical
draftee's (all inputs at the training mean); the freeze asserts the sum for every player. Every input he
lacks is listed (the model set it to the training median). Players map to cards by the same ids as
`prospect-model.js` (gsis, then ESPN); only the 53 draftees with no linked college record get the K0
draft-slot chance, labelled "Pick-only, no profile data". Frozen per
player in `site/data/prospect-cut-model.js` (`m6`); final fit on every mature class 2008+, so historical
cards are in-sample. K0 tables stay in the file for that fallback. The monitor (`m4_monitor.py`) scores
the probability each drafted card displayed, using its frozen M6 chance or the K0 fallback.

Row-level evidence and subgroup slices (2026-11-28; closes review gaps "no row-level held-out predictions for
M6" and "no M7 subgroup slices with n"): `m6_feature_families.py` writes `experiments/M6-oof.csv` (player id,
name, class, fold = forward test class, pick, y, and K0, base rate, M4 and M6 probabilities on identical rows)
and asserts each model's log loss recomputed from the CSV equals `M6.json`. Rerun on the source state of the
served freeze, M6.json reproduces exactly. `m7_diagnose_fix.py --diagnose` writes `experiments/M7-diagnosis.json`:
log loss and mean forecast by pick band (R1 1-32, R2 33-64, R3 65-100, day 3+), era (2013-2019, 2020+) and band x
era with n and hits, calibration slope and calibration-in-the-large, per-fold coefficient signs and fold medians.
Where M6 loses to K0 (log loss, n): QB every band, most in round 1, 0.822 vs 0.716 (28); RB round 2 0.636 vs 0.604 (28) and day 3
0.417 vs 0.406 (153); WR every band; TE rounds 1-2 0.807 / 0.861 vs 0.753 / 0.810 (9 / 16). By era, M6 trails K0
in 2013-2019 and 2020+ at every position except TE 2013-2019 (0.446 vs 0.452, n 91). Median imputation is not
the cause (fold medians move about 2-4 points). Fixes are tested as research (`experiments/ledger-m7.md` on
branch `agent/m6d`); M7 has since replaced M6 on the cards (next section).

## N1: superflex top-24 QB chance (served in superflex leagues; reviewed 2026-12-26)

Drafted QBs with a linked college record show one extra line in superflex leagues: the chance of a top-24 season (8+
games, PPR per game, NFL years 1 to 4) from draft slot alone. Forward folds, classes 2013 to 2022, n 105, 29 hits: log
loss 0.3712 against 0.5879 for the base rate, slope 0.80 with a 90% interval of 0.57 to 1.16. These classes had been scored
many times before, so this is not a fresh confirmation. The card rounds to 5 points and stops at 90%. Limits, the review
and the simple curves that score about as well: `experiments/ledger-n.md`.

## M7: K0 offset plus college-profile adjustment (served for drafted players; scored 2026-11-28)

**M7's edge over draft slot alone is unproven at every position.** The review of 2026-11-28
(`experiments/review-m7-2026-11-28.md`) reproduced the numbers and failed one line of site copy, reworded in
e3eadfa; no re-review is on file. It also noted that the locked promotion rule is weaker than the charter's
gate, which QB, RB and WR would not pass.

Diagnosis and fixes in `experiments/ledger-m7.md` (fixes locked in commit 046560d before scoring). Each
candidate keeps draft slot as a fixed K0 log-odds offset and adds a ridge adjustment, lambda by inner
leave-one-class-out on training classes only: F1 = M4's talent score; F2 = F1 plus talent score x round 3 on;
F3 = the talent model's own inputs with missing indicators. Locked promotion rule per position: log loss below
K0 and calibration slope 0.75-1.25; lowest log loss served. Forward folds, M6-oof.csv rows (`M7.json`,
`M7-oof.csv`):

| Hit line | Served | Log loss K0 / served | Beats K0 | Slope | Profile inputs |
|---|---|---|---|---|---|
| QB12 | F2 | 0.3634 / 0.3610 | 57% | 0.90 | rush_ypg_best, comp_final, draft_age, power (one talent score) |
| RB24 | F2 | 0.4640 / 0.4547 | 84% | 0.88 | ryptpa_final, scrim_ypg, weight, speed_score, stars (one talent score) |
| WR24 | F3 | 0.3510 / 0.3433 | 83% | 0.85 | ryptpa_career, early, stars (separately) |
| TE12 | F1 | 0.4035 / 0.4008 | 99% | 0.80 | ryptpa_best, speed_score, power (one talent score) |

The shares above are the 4,000 draws saved in `M7.json`; the tables below use 200,000, so a share can differ by a
point. They are written by `experiments/m7_edge_table.py`, which also checks the table above against `M7.json`
(`--check` fails if this block and `M7-oof.csv` disagree). Gain is K0 log loss minus M7 log loss per player.

<!-- M7-EDGE:START (m7_edge_table.py) -->

| Draft classes | Players / hits | Gain per player | 90% interval | Share of resamples M7 wins |
|---|---|---|---|---|
| 2013 on | 781 / 163 | +0.0066 | -0.0006 to +0.0140 | 93% |
| 2014 on | 708 / 150 | +0.0062 | -0.0017 to +0.0144 | 90% |
| 2015 on | 641 / 133 | +0.0035 | -0.0039 to +0.0111 | 77% |
| 2016 on | 571 / 124 | +0.0003 | -0.0061 to +0.0067 | 53% |
| 2017 on | 500 / 110 | +0.0008 | -0.0065 to +0.0079 | 57% |
| 2018 on | 424 / 89 | -0.0017 | -0.0089 to +0.0053 | 35% |
| 2019 on | 348 / 75 | -0.0019 | -0.0110 to +0.0079 | 33% |
| 2020 on | 269 / 56 | +0.0018 | -0.0084 to +0.0116 | 69% |

| Position (served) | Players / hits | Gain, all classes | 90% interval | Share M7 wins | Gain, 2013 to 2015 | Gain, 2016 on | Selection-adjusted p |
|---|---|---|---|---|---|---|---|
| QB12 (F2) | 105 / 20 | +0.0023 | -0.0111 to +0.0172 | 58% | +0.0264 (n 29) | -0.0069 (n 76) | 0.76 |
| RB24 (F2) | 223 / 64 | +0.0093 | -0.0026 to +0.0271 | 84% | +0.0318 (n 57) | +0.0015 (n 166) | 0.33 |
| WR24 (F3) | 323 / 54 | +0.0077 | -0.0058 to +0.0212 | 82% | +0.0291 (n 82) | +0.0004 (n 241) | 0.28 |
| TE12 (F1) | 130 / 25 | +0.0027 | +0.0002 to +0.0064 | 99% | -0.0001 (n 42) | +0.0040 (n 88) | 0.12 |

TE forecast 24% against 19% observed; beats the fold base rate in 89.2% of 4,000 resamples.

<!-- M7-EDGE:END -->

How to read them:
- Pooled over positions, the gain nearly vanishes from the 2016 class on. That cut was picked after seeing
  the data, and its interval still contains the full 2013-on gain, so this neither proves nor rules out an edge.
- At QB, RB and WR the gain comes mostly from the 2013 to 2015 classes. TE's small gain is from 2016 on.
- The selection-adjusted p asks how often the best of F1, F2 and F3 would gain this much with no true edge.
  None is below 0.10. TE's 99% share and interval above zero do not count that choice. M4, M6, M6b and M6c were
  also tried on these classes, and the p does not adjust for them.
- Every row is exploratory: these classes have been scored many times.

Most of the QB gain comes from 7 second-round passers, and the 2020+ classes went the other way; TE
forecasts run high (24% vs 19% observed) and beat the fold base rate in 89.2% of resamples, under the 90% bar.
At RB and TE the served model does not beat M4 (47% and 34% of resamples). Landing spot is not used by any
served M7 model. Cards state each position's check; the breakdown is additive (exact Shapley over draft slot
and the profile terms, grouped by family for WR), asserted per player in `experiments/m7_freeze.py`, which also
asserts its chances equal the scoring code path. Frozen as `m7` in `site/data/prospect-cut-model.js` (905
drafted players 2014+; final fit on every mature class 2008+, so historical cards are in-sample); `m6` stays
as the fallback row. The monitor scores the chance each card shows (M7, else M6, else K0). It also reports M7
against K0 on the same players, per position and pooled, once a class drafted after the fit closes; that
comparison is report only and is not part of the kill rule. No untouched confirmation window has been scored.

Draftees with no linked college record (2026-11-25, `experiments/d2_nocfb_k0.py` and `.json`): K0 is
fit only on linked draftees, so the frozen chance was scored on the unlinked ones, all closed classes
2008+. Pooled QB, RB and WR: 6 hits against 9.2 expected, n 80 (QB 1 vs 2.3, n 12; RB 3 vs 3.2, n 23;
WR 2 vs 3.6, n 45). No position had the 10 hits a calibration slope needs. The slice is too small to
validate or reject, so these rows keep their chance and score with a note on the card: pick-only, from
the draft-only model, not validated for draftees without college data. TE rows carry the same note; the TE unlinked slice was not scored.

What is not shown, and why:
- **First-cut chances (QB/TE top-6, RB/WR top-12).** The first cut is not a charter target. Out of
  sample K0 fails the slope band at QB6 (0.58) and WR12 (0.69); worst slice WR12 round 1, n 45,
  forecast 0.36 against 0.20 observed. RB12 (1.22) and TE6 (1.03) sit inside the band and are hidden
  only because the cut is not a charter target; RB12's class-bootstrap 90% interval (1.07-1.52) still says
  it under-predicts. The frozen file no longer holds those tables, and the score no longer uses them.
- **Chance and score before the draft: shown since 2026-12-01, unvalidated.** Under the owner rule
  (2026-11-28, scores for every prospect with the shortfall stated), a college player with a mock-consensus
  pick (`capital-ratings.js` `projected`) gets the frozen K0 hit-line chance read at that pick, and a
  prospect score ranking it against drafted players' draft-slot-only K0 chances. No new fit. The shortfall: K0 is validated only
  for population A after the actual pick, and the mock-to-actual pick error was never measured, so the
  pre-draft accuracy of these numbers is unknown; every such number carries "from mock pick, pre-draft
  accuracy unvalidated" and the number of mocks behind the pick. Rows not found in the mocks and unmocked rows get no number and say why; pick 257
  is not used. No population B model on this target has passed the charter. The default table sorts by this score, then
  mock pick, so rows without a mock pick sit last (ledger-m4.md, 2026-12-01).
- **Profile percentile (ts) is era-relative since 2026-12-01.** It ranks the college-only talent logit
  against drafted players in the 8 draft classes ending at his own (college players: the latest 8), not
  every class since 2008. Against the full pool drafted QBs drifted from a median 23 (2012-15) to 72
  (2024+), mostly rushing yards a game, and 46% of current college QBs read 80+. Display only: the tiers
  and their hit rates below still use the full out-of-sample pool, and no fit changed.
- **College profile model on population B since 2026-12-02 (PB1, owner decision).** A current college
  player's profile chance (tp) and percentile (ts) come from a model fit on every FBS exit at the position
  since 2008, drafted or not, undrafted a miss (`fit_profile`, `PROFILE_FEATS`), not from the drafted-only
  talent model, which answers "hit, given drafted". Walk-forward on population B the drafted-only model
  predicted 6% to 20% in QB deciles 1 to 9 where 0% to 4% hit; Devon Dampier read 47% and the 98th
  percentile. ts for college rows ranks his profile chance against drafted players at the position in the
  latest 8 classes, all scored on this same model, so it still reads "his profile against players who got
  drafted" (against every exit instead, 20 of the 60 listed 2027 QBs read 90+; against drafted players none does). QB completion % and rush yards a
  game are replaced by completions and rush yards above the FBS passer mean (0.613, 29.7 a game, 2004-2019
  seasons) over the season's own attempts and games: shrinking the rates toward that mean improved development log loss at
  every weight tried and never turned up, and this form is the limit. Speed score is dropped (no college
  player has a combine). Drafted rows keep the drafted model. The served score and chance still read the
  mock pick on the K0 curve; no profile number enters them. Numbers in the section above.

- **The hit-rate ladder** (the share of drafted players within 8 score points who reached each cut)
  is removed. It drew its neighbors from `prospect-model.js`, which drops draftees with no Sleeper id
  (46 of 708 closed 2014+ hit-line rows, all misses), so its rates ran high, and it also showed the
  first cut. A ladder rebuilt from the full DB population would need a new data file and its own
  scoring; none is shown until then.

Rule 6 (independent review): passed 2026-11-24, `experiments/review-m4-2026-11-24.md`; the reviewer
reproduced `M4.json` results, the source hash and `M4-oof.csv` byte for byte. The round 5 review (FF 988ed06) FAILED on the QB and WR withdrawals, and round 7 (FF 7fcf9ab) FAILED the WR withdrawal as a judgment labelled a locked rule; the fixes above (QB restored, then WR restored with a reported regime warning) await re-review.

Owner: ops. Run `python notes/prospect-research/experiments/m4_monitor.py` after each regular-season
outcome refresh. The first new labels are the 2024 RB and WR classes once the 2026 season closes.
The monitor joins displayed draft cards to prospect DB labels by Sleeper ID, position, class and pick.
Score the archived forecast and card snapshots before replacing them. It resolves IDs through
GSIS first, then ESPN. It includes the draft-slot fallback cards even
when a player has no college profile. Separate draft-slot diagnostics retain the original linked
research cohort and its `M4-oof.csv` population check.

Charter rule 5 flags a position with at least 10 hits if observed hits fall outside the 95% interval
of the summed forecasts or the 95% class-bootstrap interval for the slope lies wholly outside
0.75 to 1.25. The slope interval is unavailable with fewer than three closed classes. Exit 1 flags
a position for ops to label and escalate to Trevor. Exit 2 indicates that one or more mature cards
could not be scored. Ops resolves those IDs or labels before judging the position. Only Trevor
withholds a score. A refit needs a new version in the script, ledger, card and registry.

Limits this cannot fix:
- **No validated pre-draft number.** College players with a mock pick show the K0 chance at that pick,
  labelled unvalidated; those without one show none. No population B model on this target has passed the charter.
- **Pick-1 extrapolation.** The hit-line spline reaches 0.9994 (RB24) and 0.9976 (TE12) at pick 1,
  where training support is thin.
- **Historical cards show the final fit,** which saw those players' outcomes; for a one-feature spline
  the effect is small, and the held-out numbers are in `M4-oof.csv`.

## IDP prospect rank (M0), live 2027-01-02

- Shows an order only. Inside DL, LB and DB it is draft pick (mock pick for college players). Across them it is one fitted
  curve per position of three-year yuH points on draft pick, classes 2008 to 2023.
- Inside a position, on 1,412 defenders drafted 2013 to 2023, pick order matched three-year yuH points at 0.615 DL, 0.641 LB
  and 0.592 DB. No richer model passed; gains under about 0.03 could not be detected.
- The order across positions is provisional. On picks 1 to 100 it puts off-ball LBs and safeties too low. Role-aware orders
  did better there on data already seen.
- Uses one information source, draft pick. Families tried and missing are in `experiments/ledger-idp.md`.
- Answers total points over three years, not who starts in a league with two IDP spots. It uses nothing after the NFL pick,
  so landing spot and camp news are missing.
- A mock pick months before the draft has never been tested. 44 of 115 ranked college players were in one mock on 2027-01-02.
- The refresh keeps the last file if fewer than four mocks load or a third of ranked college players lose their rank.

## What it predicts

| Position | Hit | Window | Base rate | Training classes |
|---|---|---|---|---|
| WR | top-24 WR season by PPR points per game, 8+ games | NFL years 1-3 | 16% | 2008-2023 |
| RB | top-24 RB season by PPR points per game, 8+ games | NFL years 1-3 | 28% | 2008-2023 |
| QB | top-12 QB season by PPR points per game, 8+ games | NFL years 1-4 | 20% | 2008-2022 |
| TE | top-12 TE season by PPR points per game, 8+ games | NFL years 1-4 | 20% | 2008-2022 |

A draftee's season is ranked against every player listed at his **draft** position on that season's
nflverse roster (8+ games), whatever he was listed at himself. QB and TE get four years because both
develop later (rb-qb-methodology 4.1, wr-te-models 4). Only classes whose whole window has been
played are used. The continuous check is the best PPR PPG in the window (0 when he never had an
8-game season); the tables report the correlation of each model's out-of-sample logit with it.
Population: every QB/RB/WR/TE drafted since 2008 whose college career could be linked (92.7%, see
data-sources.md). Undrafted players are out, as in the research baselines.

## Features

| Position | Talent features (full model adds a spline in log pick) |
|---|---|
| WR | career receiving yards per team pass attempt; early declare (3 or fewer college seasons with stats); recruiting stars |
| RB | final-season receiving yards per team pass attempt; career scrimmage yards per game; weight; speed score; recruiting stars |
| QB | best-season rushing yards per game in a passing season; final-season completion %; draft age; Power conference |
| TE | best-season receiving yards per team pass attempt; speed score; Power conference |

Breakout age (first qualifying season at a 20% dominator, WR) is still computed and shown, but no
model uses it since 2026-09-28 (see "Review fixes").

Definitions. Team totals are the sum of every player on that team in the same ESPN play-by-play
file, so a game missing from the feed drops out of numerator and denominator alike. Dominator =
mean of yards share and TD share (receiving for WR/TE, scrimmage for RB). A season qualifies at half
the team's games (min 3); the in-progress season must reach 6 games before it counts as a best or
final season. Ages, for drafted and college players alike, are on Sept 1 of the season from the
class-year estimate in data-sources.md; draft age is on April 25. Speed score is
(weight x 200) / forty^4 from the nflverse combine, the same helper `prospect.js` uses. The model's
YPTPA divides by at least 26.5 team passes a game, and a season on a team that threw fewer than 15
a game adds nothing to any YPTPA feature and cannot be a breakout season (see "Low-volume shares");
the card still shows the stat as posted.

## Method

- **Three models per position**, all logistic: draft only (a restricted cubic spline in log pick),
  talent (L2, C = 0.1 on standardized features), full (talent + the same spline). Missing values
  take the training median inside each fold.
- **The capital term** is a 4-knot restricted cubic spline in log(pick): its linear part is
  effectively unpenalized (scaled up after standardizing), its two curvature terms are penalized at
  the same C as a college stat. The draft-only baseline and the full model use the identical term,
  so talent features get credit only for what capital's own curve cannot explain.
- **Validation, three runs.** (1) Leave-one-draft-class-out on the development classes, 2008-2019.
  (2) Forward-chained on the development classes, testing 2013 on, **embargoed by the outcome
  window**: a held-out class trains only on classes whose whole window had been played by its draft
  (WR/RB three years older, QB/TE four). (3) **The holdout, 2020-2023** (QB/TE 2020-2022): each class
  scored by a fit on the classes whose window had closed by its draft. No feature, C, knot or floor
  in this revision was chosen on the holdout classes.
- **Ship rule**: a model replaces the draft-only baseline only if it has lower log loss in all three
  runs and wins in at least 80% of draft-class bootstrap resamples of the development predictions.
- **Challenger**: a monotone-constrained LightGBM (3 leaves, 150 trees) on the full feature set. It
  never passes, so it is not shipped anywhere.
- **Tiers** (our names): Blue Chip >= 90th talent percentile, Plus Starter >= 70, Contributor >= 45,
  Project >= 20, Long Shot below. Percentiles are against every drafted player at the position since
  2008, on out-of-sample talent scores (development leave-one-class-out, holdout walk-forward), so the
  tier hit rates below are honest ones. Tiers stay on this full-pool percentile; the shown profile percentile (ts) is era-relative (2026-12-01).
- **Comps** are examples of similar players, not a forecast. Two rules are live (`experiments/ledger-comps.md`):
  - Drafted players, college RBs and college TEs: nearest draftees since 2008 on build (height, weight, 40), role
    (play-style rates) and merit (talent score, age, draft pick), a third each, with a cutoff. College players have no
    40, and only a mock pick, if they have one. On past classes these matched NFL role better than three random
    draftees at drafted QB, RB and WR and college RB and TE. Drafted TE is unproven.
  - College QBs and WRs: the scoring inputs weighted by coefficient plus the play-style rates. At QB that is production,
    play style, weight, age and conference; at WR production, play style, size, recruiting stars and early entry
    (`experiments/ledger-st.md`).
  - Against guessing the position average for NFL role, the first rule is better only at drafted QB (+1.309) and is
    worse at drafted TE (-0.325, -0.571 to -0.079). The second rule is not separated from the average: college QB
    +1.02 (-0.28 to +2.33), college WR -0.23 (-0.48 to +0.02). The nearest draft picks say as much or more about points
    at most positions.
- **Play style**: 3 or 4 groups at QB, RB and WR with a percent in each. A rough description: the groups shift when
  draft classes change. No label at TE, where one group fits best. Added to the projections it failed the gates at
  every position, so no chance or score uses it.
- **Rebuilding M7**: the college store is revised upstream, so served chances cannot be rebuilt from older commits.
  `experiments/m7-inputs-2027-01-02.csv` freezes the inputs as of that date. Recomputed on current data, QB M7 is worse
  than draft slot alone (0.395 against 0.363). Served chances are frozen.

## Read these before trusting a number

1. **Selection optimism, and what the holdout does and does not cover.** The first feature sets (6-7
   per position, straight from the research) lost to capital alone everywhere. The shipped sets are
   research-backed subsets kept after one leave-one-class-out pruning pass on every class, 2020-2023
   included, and C and the 15-pass floor were settled the same way. The first version of this card
   called the forward run and the class bootstrap the guards against that. They were not: both
   reused the same classes the pruning had already seen, and the forward folds trained on classes
   whose outcome windows were still open. Every choice made in the 2026-09-28 revision (the spline,
   the 26.5 denominator, dropping WR breakout age, the exit scenarios) used 2008-2019 only; on
   2008-2019 alone, C = 0.1 is still within 0.004 of the best of 0.03, 0.1, 0.3 and 1 for every
   talent model. The inherited feature sets can only flatter the talent and full models on the
   holdout, and they still lose there.
2. **Small samples.** 32 QB and 41 TE hits in all; the QB holdout is 30 players with 8 hits and the
   TE holdout 39 with 6. One draft class moves the QB interval by about 0.02 log loss either way.
3. **Ages are estimated for everyone.** ESPN publishes no date of birth for current players, so a
   college player's age is 18.71 plus years since his first season on file (or his recruit class, or
   the class year on the 2025+ rosters, whichever is earliest). The model now trains on the same
   estimate for drafted players, so it never learns from an age sharper than it will be given. On
   drafted players with a real birth date the draft-age error has a 1.24-year SD. For the 2008-2011
   classes the 2004 data floor can make a fifth-year senior look a year young.
4. **College players have no combine.** Speed score is imputed at the median for them, so RB and
   TE talent scores for current players carry no athleticism.
5. **"If drafted" is conditional**, and with every position on the draft-only model every player at
   a position gets the same round numbers (Round 1 = 1-32, Round 2 = 33-64, Round 3 = 65-100,
   Day 3 = 101-257). That is the honest output. The curve is steep where the history is perfect:
   all 12 RBs taken in the top 12 since 2008 hit, so the RB curve reads 96% at pick 10 and rounds
   to 100% at pick 1. Out of sample the top decile runs hot at RB (0.86 predicted, 0.78 observed)
   and QB (0.71, 0.62).
6. **Current players are scored at the more conservative of two exits**: leaving after his third
   college year or his fourth (or now, for a senior). The early flag and the estimated draft age
   follow the exit. `cls` stays his first eligible draft; `ex` says which exit the score assumes.
7. **The in-progress season** counts once it reaches 6 games. Until then a current player's profile
   is his completed seasons (or the live one, if it is all he has).
8. **Historical players on the card show out-of-sample numbers**: development classes from
   leave-one-class-out, holdout classes from the walk-forward fit. Classes after the training window
   use the final fit.

## Review fixes (2026-09-28)

A review found ten wrong outcome labels, a baseline that could be bent, forward folds that peeked,
current players scored on flags that were true by construction, and join gaps. All fixed:

- **Outcome labels (P0).** Seasons were ranked within nflverse's `position`, which is a player's
  CURRENT position. Five fullbacks drafted as RBs (Tony Fiammetta, John Conner, Anthony Sherman,
  Stanley Havili, Tommy Bohanon) were top-24 "hits" among fullbacks; Brandon Wilson and Tony Lippett
  ranked among defensive backs, Jordan Thomas among linebackers and Connor Heyward among fullbacks;
  Jaylen Samuels, drafted a TE, was a missed TE hit. Every season is now ranked against that season's
  roster at the draft position. 12 labels flipped: those 10, plus Roy Helu (24th to 25th) and Torrey
  Smith (25th to 24th) on cleaner pools. The self-check pins a fullback and a TE-listed-at-RB case.
- **Capital curve (P1a).** The baseline was a straight line in log pick. Six curves were scored on the
  development classes only: linear, quadratic, 3- and 4-knot restricted cubic splines, each spline
  with and without a curvature penalty. The rule, fixed before scoring: best mean development log
  loss across positions in both leave-one-class-out and embargoed forward. The 4-knot spline with
  penalized curvature won both (0.3976 and 0.4114 vs linear 0.4043 and 0.4173). Unpenalized, the
  spline lost to the straight line even on development (QB 0.3977 vs 0.3799) by bending to 95%+ at
  the top picks. On the holdout the straight line edges the chosen spline at all four positions
  (by 0.002 to 0.020); the spline stays because it was chosen before the holdout was scored, and
  the ship decisions come out the same against either.
- **Embargo and holdout (P1b).** See Method. The forward folds used to train on the class just
  before the held-out one, which had played one of its three seasons.
- **Current players (P1c).** `early` was 1 for every underclassman, and the draft year pinned
  a 3-year exit (draft age 21.36 for 36% of college WRs). Each player is now scored at the more
  conservative of a 3-year and a 4-year exit. `early` itself survives the spline baseline on
  development (dropping it costs WR 0.013 leave-one-class-out and 0.015 forward). A current player
  with no breakout yet was scored as broken out at "final age + 1", a late breakout; he is now
  treated as missing (the training median, floored at his current age) and shown blank.
- **Training ages (P2a).** The model trained on real birth dates and scored on the class-year
  estimate. It now trains on the estimate. Under estimated ages, WR breakout age stopped earning its
  place: dropping it improved the development talent model (0.3617 to 0.3565), the full model
  (0.3260 to 0.3200) and the bootstrap (92% to 99%), so it left the WR model and is display-only.
  QB draft age is mixed (the talent model is worse without it) and stays.
- **Joins (P2b).** School aliases, a nickname table, any-name matching and the before-the-draft id
  check took the linked count from 1,382 to 1,414 of 1,525 (90.6% to 92.7%), none lost; details in
  data-sources.md. The name join's accuracy on the 691 id-known picks went from 99.8% to 99.9%.
- **Low-volume guard (P3).** It tested 12 passes a game, under the 15 floor, so it could not fail. It
  now tests 16 and failed at first (WR 100, RB 95, TE 99), which is the new denominator in
  "Low-volume shares" below.

**Before and after, per position.** Log loss, lower is better. "Before" is the 2026-09-27 build
(old labels, old join, real birth dates, linear baseline, WR breakout age, no denominator) scored
under this revision's protocol; its own card's numbers (every class leave-one-class-out, forward
without embargo) are in the last column. Baselines: linear before, spline after.

| Pos | Holdout: capital / full, before | Holdout, after | Dev leave-one-class-out, before | Dev, after | Embargoed forward, before | Forward, after | Bootstrap, before / after | Ships, before / after | Old card: LOCO / forward |
|---|---|---|---|---|---|---|---|---|---|
| QB | 0.4539 / 0.4387 | 0.4582 / 0.4430 | 0.3834 / 0.3970 | 0.3745 / 0.3916 | 0.3289 / 0.3379 | 0.3255 / 0.3363 | 16% / 12% | draft / draft | 0.3925 / 0.3931, 0.3810 / 0.3771 |
| RB | 0.4349 / 0.4315 | 0.4314 / 0.4336 | 0.4758 / 0.4686 | 0.4397 / 0.4206 | 0.4796 / 0.4661 | 0.4859 / 0.4670 | 91% / 98% | full / **draft** | 0.4648 / 0.4586, 0.4628 / 0.4548 |
| WR | 0.3207 / 0.3331 | 0.3236 / 0.3386 | 0.3708 / 0.3520 | 0.3459 / 0.3200 | 0.4093 / 0.4011 | 0.3674 / 0.3439 | 86% / 99% | full / **draft** | 0.3548 / 0.3435, 0.3771 / 0.3734 |
| TE | 0.3525 / 0.3513 | 0.2895 / 0.2813 | 0.4406 / 0.4405 | 0.4297 / 0.4288 | 0.4688 / 0.4666 | 0.4524 / 0.4521 | 50% / 54% | draft / draft | 0.4242 / 0.4226, 0.4215 / 0.4174 |

Holdout AUC, capital / full: QB 0.824 / 0.864 before, 0.824 / 0.841 after; RB 0.799 / 0.806 and
0.801 / 0.818; WR 0.875 / 0.855 and 0.877 / 0.853; TE 0.799 / 0.804 and 0.904 / 0.904. The TE
holdout moved most because Connor Heyward, a pick-208 false hit, is gone. Under the old pipeline and
the new protocol RB would still have shipped (holdout 0.4349 to 0.4315 against the straight line);
against the spline, which is 0.0035 better on that holdout, it does not.

## Low-volume shares (2026-09-28)

**The problem.** Army WR Brady Anderson ranked #3 of all college WRs at talent 96 on 13 catches for
336 yards. Army threw 107 passes in 2025 (9 a game), so his 336 yards came to 3.14 yards per team
pass attempt and a 40% dominator, and one qualifying season at 19.7 counted as a young breakout.
A small denominator was doing the work, not the player.

**The fix: a minimum-volume floor.** A season on a team that threw fewer than 15 passes a game
(half the FBS median of 30.4, 2004-2025) adds nothing to any YPTPA feature, best, final or career,
and cannot be the breakout season. It is a volume rule, not a team list: in practice it catches the
triple-option offenses (Army, Navy, Air Force, Georgia Southern, Paul Johnson's Georgia Tech) and
seasons where ESPN's feed carries only part of a team's passes (San Diego State 2005-06, Illinois
2007). A player with no season over the floor gets the training median for YPTPA, the model's answer
for "no information". Among the training draftees it touches 20 players (12 WR, 6 RB, 2 TE), two of them hits (Demaryius Thomas,
Rashard Mendenhall). The 15 was set from the league rate, not tuned: 18 gives the same result, and 12
still catches Army but lets Navy and Air Force (13.5 a game in 2025) through.

**Update, same day: a denominator floor above it.** The guard below used to test 12 passes a game,
which the floor zeroes, so it could not fail. Moved to 16, just over the floor, it failed on the
development fit: WR 100, RB 95, TE 99. A team throwing 16 a game still handed its receivers a
full-strength share of a small passing game. So the model's YPTPA now divides by at least 26.5 team
passes a game, the FBS 25th percentile, 2004-2025; the posted YPTPA on the card is unchanged. The 5th
percentile (19.8) and 10th (22.7) left the guard at 97 and 91 for WR on the development fit. On
2008-2019, log loss moved 0.0013 at most at any position. On the final fit (every class) the guard
reads RB 72.6, WR 89.6, TE 84.7: WR clears the line by 0.4 points, so a new extreme WR season in a
later class could trip it, and the build will fail loudly if it does.

**Before and after the 15 floor** (log loss, lower is better; draft-only baselines do not move;
these are the first build's numbers, before the review fixes above):

| Pos | Talent, leave-one-class-out | Full, leave-one-class-out | Full, forward-chained | Beats capital in bootstrap | Ships |
|---|---|---|---|---|---|
| WR | 0.3842 to 0.3829 | 0.3439 to 0.3435 | 0.3730 to 0.3734 | 85% to 85% | talent + capital, both |
| RB | 0.5326 to 0.5347 | 0.4578 to 0.4586 | 0.4546 to 0.4548 | 91% to 89% | talent + capital, both |
| TE | 0.4699 to 0.4667 | 0.4240 to 0.4226 | 0.4177 to 0.4174 | 51% to 59% | draft only, both |

TE improves everywhere. WR improves leave-one-class-out (it loses Demaryius Thomas, a hit on 11
Georgia Tech passes a game, and gains more back on Stephen Hill and the thin-feed seasons) and gives
back 0.0004 forward. RB is the cost: 0.0021 on the talent model, 0.0008 and 0.0002 on
the shipped full model, most of it Mendenhall, whose final Illinois season the feed covers at 13
passes a game, then Bernard Pierce and Jonathan Dwyer. Every change sits well inside the class
bootstrap interval (about 0.008 either side at RB) and no ship decision moves. The WR Blue Chip
tier's out-of-sample hit rate went from 53% to 56%. QB features use no shares and did not change.

**College WRs, the old top 10** (first build, before the review fixes):

| Old rank | Player | Talent | New rank | Talent |
|---|---|---|---|---|
| 1 | Jeremiah Smith, Ohio State | 100 | 1 | 100 |
| 2 | Malachi Toney, Miami | 99 | 2 | 99 |
| 3 | Brady Anderson, Army | 96 | 34 | 68 |
| 4 | Ryan Coleman-Williams, Alabama | 95 | 3 | 95 |
| 5 | Cam Coleman, Texas | 92 | 4 | 93 |
| 6 | Andrew Marsh, Michigan | 91 | 5 | 92 |
| 7 | KJ Duff, Rutgers | 89 | 6 | 91 |
| 8 | Vernell Brown III, Florida | 89 | 7 | 90 |
| 9 | Griffin Wilde, Northwestern | 88 | 8 | 89 |
| 10 | Nick Marsh, Indiana | 84 | 9 | 86 |

T.J. Moore (Clemson) moved up from 11 to 10. The college RB and TE top 10s were unchanged. What
still held Anderson at 68 was youth and the early-declare flag, which every underclassman carried
by construction, not his shares; the exit scenarios above now fix that.

**Why not empirical-Bayes shrinkage.** Shrinking each YPTPA toward the drafted position mean,
(N x raw + K x mean) / (N + K) with N the team's pass attempts, was the first thing tried. It
preserved the metrics but never fixed the artifact:

| Variant | WR full, LOCO / forward | RB full | TE full | Anderson | Extreme low-volume profile |
|---|---|---|---|---|---|
| none (old build) | 0.3439 / 0.3730 | 0.4578 / 0.4546 | 0.4240 / 0.4177 | #3, 96 | top decile |
| shrink, K = 200 | 0.3439 / 0.3730 | 0.4576 / 0.4543 | 0.4256 / 0.4202 | #8, 87 | top decile |
| shrink, K = 400 | 0.3440 / 0.3731 | 0.4575 / 0.4542 | 0.4262 / 0.4211 | #9, 84 | top decile |
| shrink, K = 600 | 0.3442 / 0.3732 | 0.4574 / 0.4541 | 0.4266 / 0.4216 | #10, 81 | top decile |
| shrink K = 400 + floor | 0.3437 / 0.3734 | 0.4580 / 0.4544 | 0.4256 / 0.4210 | #33, 69 | 42 to 58 |
| **floor only (first build)** | 0.3435 / 0.3734 | 0.4586 / 0.4548 | 0.4226 / 0.4174 | #34, 68 | 42 to 59 |

Shrinkage treats the problem as sampling noise, and it is mostly structure: a team that passes 9
times a game throws play-action shots, so its YPTPA stays inflated year after year (a label-free fit
of K on season-to-season stability came out flat for that reason). Shrinking the dominator as well
broke the breakout test, because a pull toward the drafted mean (22.6%, above the 20% line) makes a
thin season clear the line more easily: Henry Ruggs's breakout age went from 21.6 to 18.6. Adding
shrinkage on top of the floor bought RB 0.0006 and cost TE 0.0030, so it is not in the build.

**The guard.** Every build scores a two-season career on a team throwing 16 passes a game, at the
best YPTPA and dominator any drafted player at the position posted on a normal passing team, with
every other feature at the training median, and fails if that lands in the top decile. The shipped
numbers are in the block below. The `--self-check` pins the mechanism: 12 a game is under the floor,
16 is over it and divided by 26.5.

**Selection.** About 30 variants were scored on the same cross-validation before the 15 floor was
picked by a stated rule (stop the artifact and pass the guard at the smallest cost), on every class,
so those numbers carry the same mild optimism as the feature pruning in item 1 above. The 26.5
denominator was picked on 2008-2019 only.

## Headline numbers

These are rewritten by the builder on every run.

<!-- METRICS:BEGIN (build_prospect_model.py rewrites this block) -->
Linked 1418 of 1524 drafted QB/RB/WR/TE since 2008 to college data (90% of 2008-2016 classes, 96% of 2017-2026).

### Headline: untouched holdout, draft classes 2020-2023

Each class is scored by a fit on the classes whose outcome window had closed by its draft (WR/RB: classes up to three years older; QB/TE: four). QB and TE stop at 2022, the last class with four seasons played. Nothing in the 2026-09-28 revision was chosen on these classes; the feature sets and C inherited from the first build were (model card, "Read these", item 1).

| Pos | Target | n / hits | Model | AUC | Brier | Log loss | r vs best PPG |
|---|---|---|---|---|---|---|---|
| QB | top-12, yrs 1-4 | 30 / 8 | draft only, spline (baseline) | 0.824 | 0.1384 | 0.4582 | 0.64 |
| QB | top-12, yrs 1-4 | 30 / 8 | talent (no capital) | 0.767 | 0.1679 | 0.5016 | 0.63 |
| QB | top-12, yrs 1-4 | 30 / 8 | talent + capital | 0.830 | 0.1406 | 0.4571 | 0.66 |
| QB | top-12, yrs 1-4 | 30 / 8 | monotone LightGBM (challenger) | 0.889 | 0.1158 | 0.3609 | 0.74 |
| QB | top-12, yrs 1-4 | 30 / 8 | draft only, linear (old baseline) | 0.824 | 0.1388 | 0.4384 | 0.65 |
| QB | | | base rate, walk-forward (no model) | 0.500 | 0.2056 | 0.6117 | |
| RB | top-24, yrs 1-3 | 77 / 20 | draft only, spline (baseline) | 0.802 | 0.1354 | 0.4315 | 0.66 |
| RB | top-24, yrs 1-3 | 77 / 20 | talent (no capital) | 0.737 | 0.1623 | 0.4937 | 0.58 |
| RB | top-24, yrs 1-3 | 77 / 20 | talent + capital | 0.812 | 0.1368 | 0.4339 | 0.69 |
| RB | top-24, yrs 1-3 | 77 / 20 | monotone LightGBM (challenger) | 0.818 | 0.1494 | 0.4593 | 0.69 |
| RB | top-24, yrs 1-3 | 77 / 20 | draft only, linear (old baseline) | 0.798 | 0.1347 | 0.4294 | 0.66 |
| RB | | | base rate, walk-forward (no model) | 0.500 | 0.1936 | 0.5761 | |
| WR | top-24, yrs 1-3 | 123 / 22 | draft only, spline (baseline) | 0.883 | 0.0995 | 0.3226 | 0.63 |
| WR | top-24, yrs 1-3 | 123 / 22 | talent (no capital) | 0.745 | 0.1318 | 0.4197 | 0.44 |
| WR | top-24, yrs 1-3 | 123 / 22 | talent + capital | 0.856 | 0.1062 | 0.3392 | 0.63 |
| WR | top-24, yrs 1-3 | 123 / 22 | monotone LightGBM (challenger) | 0.834 | 0.1208 | 0.3787 | 0.57 |
| WR | top-24, yrs 1-3 | 123 / 22 | draft only, linear (old baseline) | 0.882 | 0.0960 | 0.3197 | 0.65 |
| WR | | | base rate, walk-forward (no model) | 0.500 | 0.1475 | 0.4721 | |
| TE | top-12, yrs 1-4 | 39 / 6 | draft only, spline (baseline) | 0.904 | 0.0820 | 0.2895 | 0.54 |
| TE | top-12, yrs 1-4 | 39 / 6 | talent (no capital) | 0.798 | 0.1065 | 0.3592 | 0.60 |
| TE | top-12, yrs 1-4 | 39 / 6 | talent + capital | 0.914 | 0.0782 | 0.2787 | 0.62 |
| TE | top-12, yrs 1-4 | 39 / 6 | monotone LightGBM (challenger) | 0.884 | 0.0921 | 0.3015 | 0.57 |
| TE | top-12, yrs 1-4 | 39 / 6 | draft only, linear (old baseline) | 0.899 | 0.0807 | 0.2869 | 0.52 |
| TE | | | base rate, walk-forward (no model) | 0.500 | 0.1323 | 0.4362 | |

### College profile model (current college players' tp and ts), population B

Every mature FBS exit at the position since 2008 that the college board's filter keeps, drafted or not, undrafted a miss. Walk-forward, embargoed by the outcome window. Before = the drafted-only talent model (the college read until 2026-12-02), refit on drafted rows the same way and scored on these rows.

| Pos | Classes | n / hits | Model | AUC | Brier | Log loss |
|---|---|---|---|---|---|---|
| QB | hold 2020-2022 | 136 / 8 | drafted-only talent (before) | 0.912 | 0.0488 | 0.2034 |
| QB | hold 2020-2022 | 136 / 8 | population B profile (after) | 0.909 | 0.0465 | 0.1630 |
| QB | hold | | base rate, walk-forward | 0.500 | | 0.2328 |
| QB | dev 2013-2019 | 419 / 12 | drafted-only talent (before) | 0.748 | 0.0391 | 0.1949 |
| QB | dev 2013-2019 | 419 / 12 | population B profile (after) | 0.776 | 0.0249 | 0.1074 |
| QB | dev | | base rate, walk-forward | 0.500 | | 0.1293 |
| RB | hold 2020-2023 | 526 / 19 | drafted-only talent (before) | 0.922 | 0.0323 | 0.1379 |
| RB | hold 2020-2023 | 526 / 19 | population B profile (after) | 0.920 | 0.0270 | 0.1012 |
| RB | hold | | base rate, walk-forward | 0.500 | | 0.1558 |
| RB | dev 2013-2019 | 1098 / 48 | drafted-only talent (before) | 0.937 | 0.0382 | 0.1623 |
| RB | dev 2013-2019 | 1098 / 48 | population B profile (after) | 0.944 | 0.0300 | 0.1058 |
| RB | dev | | base rate, walk-forward | 0.500 | | 0.1797 |
| WR | hold 2020-2023 | 864 / 23 | drafted-only talent (before) | 0.909 | 0.0235 | 0.1056 |
| WR | hold 2020-2023 | 864 / 23 | population B profile (after) | 0.937 | 0.0222 | 0.0824 |
| WR | hold | | base rate, walk-forward | 0.500 | | 0.1246 |
| WR | dev 2013-2019 | 1757 / 33 | drafted-only talent (before) | 0.900 | 0.0191 | 0.1040 |
| WR | dev 2013-2019 | 1757 / 33 | population B profile (after) | 0.923 | 0.0146 | 0.0599 |
| WR | dev | | base rate, walk-forward | 0.500 | | 0.0933 |
| TE | hold 2020-2022 | 217 / 6 | drafted-only talent (before) | 0.954 | 0.0308 | 0.1542 |
| TE | hold 2020-2022 | 217 / 6 | population B profile (after) | 0.945 | 0.0224 | 0.0856 |
| TE | hold | | base rate, walk-forward | 0.500 | | 0.1273 |
| TE | dev 2013-2019 | 550 / 20 | drafted-only talent (before) | 0.865 | 0.0429 | 0.1985 |
| TE | dev 2013-2019 | 550 / 20 | population B profile (after) | 0.907 | 0.0279 | 0.1089 |
| TE | dev | | base rate, walk-forward | 0.500 | | 0.1584 |

Holdout calibration by decile of the forecast, predicted / observed (before; after):

- QB before: 0.044/0.000, 0.061/0.000, 0.078/0.000, 0.092/0.000, 0.111/0.000, 0.124/0.071, 0.141/0.000, 0.159/0.000, 0.200/0.077, 0.320/0.429
- QB after: 0.006/0.000, 0.008/0.000, 0.011/0.000, 0.015/0.000, 0.018/0.077, 0.023/0.000, 0.030/0.000, 0.040/0.000, 0.057/0.154, 0.165/0.357
- RB before: 0.015/0.000, 0.022/0.000, 0.029/0.000, 0.037/0.000, 0.047/0.000, 0.061/0.019, 0.085/0.000, 0.114/0.038, 0.179/0.058, 0.384/0.245
- RB after: 0.001/0.000, 0.002/0.000, 0.002/0.000, 0.004/0.000, 0.006/0.000, 0.009/0.000, 0.015/0.019, 0.027/0.038, 0.059/0.096, 0.277/0.208
- WR before: 0.013/0.000, 0.019/0.000, 0.024/0.000, 0.029/0.000, 0.036/0.000, 0.042/0.012, 0.051/0.000, 0.064/0.047, 0.098/0.023, 0.243/0.184
- WR after: 0.001/0.000, 0.002/0.000, 0.002/0.000, 0.003/0.000, 0.004/0.000, 0.005/0.000, 0.006/0.000, 0.010/0.023, 0.022/0.047, 0.138/0.195
- TE before: 0.041/0.000, 0.050/0.000, 0.064/0.000, 0.077/0.000, 0.090/0.000, 0.105/0.000, 0.122/0.000, 0.147/0.000, 0.186/0.045, 0.323/0.227
- TE after: 0.003/0.000, 0.004/0.000, 0.006/0.000, 0.009/0.000, 0.012/0.000, 0.017/0.000, 0.025/0.000, 0.040/0.000, 0.076/0.045, 0.281/0.227

### Development classes 2008-2019: leave-one-draft-class-out

| Pos | Target | n / hits | Model | AUC | Brier | Log loss | r vs best PPG |
|---|---|---|---|---|---|---|---|
| QB | top-12, yrs 1-4 | 128 / 24 | draft only, spline (baseline) | 0.828 | 0.1174 | 0.3745 | 0.73 |
| QB | top-12, yrs 1-4 | 128 / 24 | talent (no capital) | 0.638 | 0.1474 | 0.4676 | 0.36 |
| QB | top-12, yrs 1-4 | 128 / 24 | talent + capital | 0.805 | 0.1230 | 0.3914 | 0.71 |
| QB | top-12, yrs 1-4 | 128 / 24 | monotone LightGBM (challenger) | 0.802 | 0.1251 | 0.4076 | 0.68 |
| QB | top-12, yrs 1-4 | 128 / 24 | draft only, linear (old baseline) | 0.823 | 0.1182 | 0.3799 | 0.72 |
| QB | | | base rate (no model) | 0.500 | 0.1523 | 0.4826 | |
| RB | top-24, yrs 1-3 | 243 / 70 | draft only, spline (baseline) | 0.824 | 0.1388 | 0.4387 | 0.65 |
| RB | top-24, yrs 1-3 | 243 / 70 | talent (no capital) | 0.789 | 0.1582 | 0.4825 | 0.53 |
| RB | top-24, yrs 1-3 | 243 / 70 | talent + capital | 0.843 | 0.1323 | 0.4178 | 0.67 |
| RB | top-24, yrs 1-3 | 243 / 70 | monotone LightGBM (challenger) | 0.821 | 0.1367 | 0.4452 | 0.63 |
| RB | top-24, yrs 1-3 | 243 / 70 | draft only, linear (old baseline) | 0.826 | 0.1390 | 0.4378 | 0.65 |
| RB | | | base rate (no model) | 0.500 | 0.2051 | 0.6004 | |
| WR | top-24, yrs 1-3 | 340 / 52 | draft only, spline (baseline) | 0.804 | 0.1137 | 0.3577 | 0.56 |
| WR | top-24, yrs 1-3 | 340 / 52 | talent (no capital) | 0.779 | 0.1082 | 0.3574 | 0.45 |
| WR | top-24, yrs 1-3 | 340 / 52 | talent + capital | 0.831 | 0.1041 | 0.3311 | 0.59 |
| WR | top-24, yrs 1-3 | 340 / 52 | monotone LightGBM (challenger) | 0.834 | 0.1037 | 0.3332 | 0.60 |
| WR | top-24, yrs 1-3 | 340 / 52 | draft only, linear (old baseline) | 0.806 | 0.1173 | 0.3712 | 0.55 |
| WR | | | base rate (no model) | 0.500 | 0.1296 | 0.4278 | |
| TE | top-12, yrs 1-4 | 164 / 35 | draft only, spline (baseline) | 0.789 | 0.1362 | 0.4297 | 0.60 |
| TE | top-12, yrs 1-4 | 164 / 35 | talent (no capital) | 0.745 | 0.1510 | 0.4661 | 0.38 |
| TE | top-12, yrs 1-4 | 164 / 35 | talent + capital | 0.796 | 0.1346 | 0.4255 | 0.60 |
| TE | top-12, yrs 1-4 | 164 / 35 | monotone LightGBM (challenger) | 0.770 | 0.1359 | 0.4452 | 0.54 |
| TE | top-12, yrs 1-4 | 164 / 35 | draft only, linear (old baseline) | 0.791 | 0.1357 | 0.4329 | 0.58 |
| TE | | | base rate (no model) | 0.500 | 0.1679 | 0.5184 | |

### Embargoed forward check (development classes 2013-2019)

Train only on classes whose whole outcome window had been played by the held-out class's draft.

| Pos | n | draft only, spline | talent + capital | LightGBM | draft only, linear | draft AUC | full AUC | Shipped hit model |
|---|---|---|---|---|---|---|---|---|
| QB | 75 | 0.3255 | 0.3333 | 0.3475 | 0.3281 | 0.857 | 0.857 | **draft only** |
| RB | 146 | 0.4820 | 0.4650 | 0.4473 | 0.4805 | 0.796 | 0.816 | **draft only** |
| WR | 201 | 0.3670 | 0.3453 | 0.3390 | 0.3792 | 0.812 | 0.822 | **draft only** |
| TE | 91 | 0.4524 | 0.4445 | 0.4666 | 0.4572 | 0.811 | 0.822 | **draft only** |

Log loss columns. Ship rule: a model replaces the spline draft-only baseline only if it has lower log loss in ALL THREE runs (development leave-one-class-out, embargoed forward, holdout) AND wins in at least 80% of draft-class bootstrap resamples of the development leave-one-class-out predictions.

### Verdict per position

- **QB**: talent + capital vs the spline baseline, log loss gain +0.0010 on the holdout (AUC 0.824 to 0.830), -0.0170 development leave-one-class-out, -0.0078 embargoed forward. Class bootstrap: positive in 11% of resamples (90% interval -0.0429 to +0.0045). Fails: development, forward, bootstrap under 80%. The hit probability ships from the draft-only model; the talent score still shows, as a profile, not a forecast.
  - LightGBM challenger: 0.3609 holdout, 0.4076 development, 0.3475 forward (not promoted).
- **RB**: talent + capital vs the spline baseline, log loss gain -0.0023 on the holdout (AUC 0.802 to 0.812), +0.0209 development leave-one-class-out, +0.0170 embargoed forward. Class bootstrap: positive in 99% of resamples (90% interval +0.0051 to +0.0377). Fails: holdout. The hit probability ships from the draft-only model; the talent score still shows, as a profile, not a forecast.
  - LightGBM challenger: 0.4593 holdout, 0.4452 development, 0.4473 forward (not promoted).
- **WR**: talent + capital vs the spline baseline, log loss gain -0.0166 on the holdout (AUC 0.883 to 0.856), +0.0266 development leave-one-class-out, +0.0216 embargoed forward. Class bootstrap: positive in 99% of resamples (90% interval +0.0080 to +0.0456). Fails: holdout. The hit probability ships from the draft-only model; the talent score still shows, as a profile, not a forecast.
  - LightGBM challenger: 0.3787 holdout, 0.3332 development, 0.3390 forward (not promoted).
- **TE**: talent + capital vs the spline baseline, log loss gain +0.0108 on the holdout (AUC 0.904 to 0.914), +0.0042 development leave-one-class-out, +0.0079 embargoed forward. Class bootstrap: positive in 68% of resamples (90% interval -0.0116 to +0.0182). Fails: bootstrap under 80%. The hit probability ships from the draft-only model; the talent score still shows, as a profile, not a forecast.
  - LightGBM challenger: 0.3015 holdout, 0.4452 development, 0.4666 forward (not promoted).

### Low-volume check (asserted on every build)

Talent score of a two-season career on a team throwing 16 passes a game (just over the 15 floor, so the shares count), at the best YPTPA and dominator a drafted player at the position posted on a normal passing team, every other feature at the median: RB 71.2, WR 89.0, TE 84.2. The build fails at 90 (top decile).

### Coefficients (final fit on every training class)

- QB draft only (spline in log pick, curvature penalized at C=0.1), hit chance by pick: 1 78%, 10 42%, 32 24%, 64 15%, 100 11%, 150 7%, 250 4%
- QB talent (C=0.1, standardized): `draft_age` -0.432, `comp_final` +0.428, `rush_ypg_best` +0.383, `power` +0.133
- QB full (C=0.1, standardized) + spline in log pick: `rush_ypg_best` +0.319, `comp_final` +0.178, `draft_age` -0.122, `power` -0.008
- RB draft only (spline in log pick, curvature penalized at C=0.1), hit chance by pick: 1 100%, 10 96%, 32 76%, 64 47%, 100 27%, 150 14%, 250 6%
- RB talent (C=0.1, standardized): `scrim_ypg` +0.678, `ryptpa_final` +0.432, `speed_score` +0.383, `stars` +0.369, `weight` +0.237
- RB full (C=0.1, standardized) + spline in log pick: `ryptpa_final` +0.379, `scrim_ypg` +0.269, `weight` +0.140, `stars` +0.107, `speed_score` +0.069
- WR draft only (spline in log pick, curvature penalized at C=0.1), hit chance by pick: 1 92%, 10 60%, 32 35%, 64 20%, 100 12%, 150 6%, 250 1%
- WR talent (C=0.1, standardized): `ryptpa_career` +0.675, `early` +0.440, `stars` +0.304
- WR full (C=0.1, standardized) + spline in log pick: `early` +0.356, `ryptpa_career` +0.343, `stars` +0.120
- TE draft only (spline in log pick, curvature penalized at C=0.1), hit chance by pick: 1 100%, 10 91%, 32 62%, 64 35%, 100 20%, 150 10%, 250 2%
- TE talent (C=0.1, standardized): `ryptpa_best` +0.658, `speed_score` +0.348, `power` +0.316
- TE full (C=0.1, standardized) + spline in log pick: `ryptpa_best` +0.349, `power` +0.173, `speed_score` +0.165

### Calibration by decile of the shipped hit model (out of sample: development leave-one-class-out plus holdout walk-forward)

| Pos | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 |
|---|---|---|---|---|---|---|---|---|---|---|
| QB pred | 0.03 | 0.04 | 0.05 | 0.06 | 0.08 | 0.11 | 0.15 | 0.24 | 0.42 | 0.71 |
| QB obs | 0.06 | 0.00 | 0.06 | 0.00 | 0.25 | 0.00 | 0.07 | 0.38 | 0.56 | 0.62 |
| RB pred | 0.05 | 0.07 | 0.09 | 0.11 | 0.15 | 0.20 | 0.27 | 0.42 | 0.60 | 0.87 |
| RB obs | 0.09 | 0.03 | 0.12 | 0.16 | 0.16 | 0.03 | 0.25 | 0.62 | 0.53 | 0.81 |
| WR pred | 0.02 | 0.03 | 0.04 | 0.06 | 0.09 | 0.13 | 0.17 | 0.22 | 0.31 | 0.48 |
| WR obs | 0.02 | 0.00 | 0.02 | 0.07 | 0.06 | 0.09 | 0.20 | 0.26 | 0.35 | 0.53 |
| TE pred | 0.03 | 0.05 | 0.07 | 0.10 | 0.13 | 0.17 | 0.21 | 0.27 | 0.40 | 0.65 |
| TE obs | 0.00 | 0.05 | 0.05 | 0.10 | 0.10 | 0.25 | 0.25 | 0.20 | 0.30 | 0.71 |

Each decile holds about a tenth of the position's sample (n per cell = n / 10).

### Tier hit rates (tiers cut on the same out-of-sample talent score)

| Pos | Blue Chip (>= 90) | Plus Starter (>= 70) | Contributor (>= 45) | Project (>= 20) | Long Shot (>= 0) |
|---|---|---|---|---|---|
| QB | 44% (n=16) | 31% (n=32) | 18% (n=39) | 10% (n=40) | 13% (n=31) |
| RB | 73% (n=33) | 48% (n=64) | 21% (n=80) | 16% (n=80) | 8% (n=63) |
| WR | 51% (n=47) | 27% (n=92) | 13% (n=116) | 5% (n=116) | 4% (n=92) |
| TE | 48% (n=21) | 30% (n=40) | 25% (n=51) | 8% (n=51) | 5% (n=40) |
<!-- METRICS:END -->
