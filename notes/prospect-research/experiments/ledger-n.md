# Experiment ledger: N1 to N4, four proposals from the 2026-12-23 critique

Rows 9, 10, 8 and 4 of `../critique-2026-12-23.md`, run in that order. Specs below were committed with the scripts
before any score in this file was computed. One run each, no tuning. The commit that adds this file is the
timestamp; results are appended below the specs, which are not edited afterwards.

**Status of every result here: exploratory.** The 2013 to 2023 classes have been scored many times, and quick
versions of all four were seen before these specs were written (numbers quoted per row). A pass means
"candidate for independent review". Nothing served changes.

## Shared contract

- Rows: population A in `M4-oof.csv` (linked drafted players, classes 2008 on) at the served hit lines. Scored rows
  are the classes 2013 to 2022 (QB, TE) and 2013 to 2023 (RB, WR), the same rows as `M7-oof.csv`.
- K0 and M7 are read from `M4-oof.csv` and `M7-oof.csv`, not refit. M7 is the served variant: QB F2, RB F2, WR F3, TE F1.
- Labels are rebuilt from nflverse season files and must equal `M4-oof.csv` for every player, or the run stops.
- Folds: charter v2. Forward: test class c, trained on classes c minus window or earlier (3 years RB and WR, 4 QB and
  TE). Development check: leave one class out, 2008 to 2019.
- Charter numeric rules: (1) lower forward loss, (2) lower development loss, (3) gain in at least 90% of 4,000
  draft-class resamples, seed 7, (4) no worse on 2020 on, (5) calibration slope 0.75 to 1.25.
- Every script writes a JSON and a row-level prediction CSV. The code was tested before this commit only with
  outcomes shuffled between players (`--smoke`), which prints no score.

## N1 (row 9): top-24 QB chance from draft pick alone, for superflex

- Seen before: quick check, log loss 0.371 against 0.587 base rate, slope 0.89, n 105.
- Hypothesis: draft slot alone gives a calibrated chance of a top-24 season, which the served top-12 chance does not.
- Label: a season of 8 or more games ranked in the top 24 QBs by PPR points per game, NFL years 1 to 4.
- Model: K0 exactly (`bpm.fit_baseline`: 4-knot restricted cubic spline in log pick, C 0.1), refit on this label.
- Baselines: the training classes' top-24 rate, and the top-12 K0 chance read as it stands (what a superflex
  manager has today without this number).
- Gate: charter rules 1 to 5 against both baselines.
- Also reported, not gating: round 1 and later rounds separately; the lowest gain with any one class removed.

## N2 (row 10): year-by-year RB model

- Seen before: quick pick-only check, 0.4548 against K0 0.4640, better in 98% of resamples. M7 at RB is 0.4547 on the
  same rows (`ledger-m7.md`), so a tie with M7 was already the likely outcome when this was written.
- Hypothesis: seasons already final in the two youngest classes sharpen the RB curve enough to beat K0 and M7.
- H1, the candidate: one row per player per NFL year 1 to 3 until his first top-24 season (a year with no qualifying
  season is a miss, and he stays at risk). Logistic on year-2 and year-3 flags plus the K0 spline in log pick, C 0.1
  (`bpm.make_lr(0.1, 2, capital=True)`). Chance = 1 minus the product of the three yearly misses.
- Forward training: every player-year whose NFL season ended before class c was drafted (season c minus 1 or
  earlier), so classes c minus 1 and c minus 2 add their finished seasons. Leave one class out uses all three years.
- Gate: H1 passes charter rules 1 to 5 against K0 AND against M7 on identical rows. M7 has no saved
  leave-one-class-out predictions, so rule 2 is judged against K0 in both cases.
- H2, diagnostic only, cannot pass: H1 log-odds plus M7's own adjustment (M7 log-odds minus K0 log-odds, both out of
  fold). It shows whether the extra seasons add anything on top of the college profile.

## N3 (row 8): expected value above replacement, per league format

- Seen before: mean value per hit WR 176, RB 162, QB 72, TE 63 (superflex QB 185); RB hits fall from 288 to 73 by
  pick; QB and TE totals failed calibration.
- Hypothesis: the chance of a hit times the size of a hit predicts value better than simple averages, and RB hit
  size depends on the pick.
- Value: points above replacement summed over the hit window (years 1 to 3 RB and WR, 1 to 4 QB and TE), counting
  seasons of 8 or more games: max(0, points per game minus replacement) times games.
- Replacement: per season and format, the best per-game player at the position left out when 10 teams fill QB 1,
  RB 2, WR 2, TE 1, then flex (RB, WR, TE), then superflex (any), best per-game mark first.
- Formats: `1QB_4FLEX` (Password is taco, minus 2 per interception), `SF_4FLEX` (The League, minus 1), `1QB_2FLEX`
  (yuH offense, minus 1). PPR, 4 points per passing touchdown.
- Model: EV = K0 chance x hit size + (1 - K0 chance) x average value of a miss. Hit size is the training hits'
  average; at RB only it is a straight line in log pick fit on the training hits, floored at 0.
- Baselines: the training average (MEAN); a straight line in log pick fit to value, floored at 0 (LINE); at RB also
  the version with one hit size. The candidate is judged against the one with the lowest forward squared error.
- Gate, per position and format: (1) lower forward squared error, (2) lower in the development check, (3) gain in
  at least 90% of class resamples, (4) no worse on 2020 on, (5) predicted total over actual total 0.80 to 1.25.
  Twelve cells are scored, so one or two isolated passes are weak evidence.

## N4 (row 4): June rookie ADP as a benchmark

- Seen before: WR 2020 to 2023 AUC 0.927 against 0.886 (n 112, 22 hits); M7 ahead in 2013 to 2019 (0.819 against 0.801).
- Terms, read 2026-12-24 at api.myfantasyleague.com/2026/api_info: data is "free to anyone to use in almost any way".
  Forbidden uses include harvesting league or user data and overloading the service. Average draft position is a
  documented public export and holds no league or user data. 40 requests, spaced out, generic client name, no login.
- Question, with no pass gate: does ADP rank hits better than K0 or M7 on the same players? Never a model input.
- Data: `TYPE=adp`, rookie-only drafts (`IS_KEEPER=R`), no mocks, all scoring types. Main block: classes 2020 to 2023,
  `PERIOD=JUNE` (drafts started after June 1, 1,310 to 1,836 drafts a year at most per player). Second block, thin:
  2013 to 2017 and 2019, `PERIOD=ALL`, 11 to 32 drafts a year. June returns nothing before 2020, and 2018 is empty.
  QB and TE stop at class 2022.
- ADP has a timing advantage: it was formed after the NFL draft, and drafts later in the summer are included.
- Join: ESPN id to nflverse id, else name and position within the class. A player with no ADP ranks behind every
  player with one.
- Measure: AUC over the pooled classes. Gap reported with 90% intervals, resampling players within class and
  resampling classes (only 3 or 4 in the main block, so the class interval is coarse). A side is called better only
  when both intervals exclude zero. No log loss: ADP is a rank, and too few closed classes exist to fit a chance.

# Results (2026-12-24, one run each, scored after lock commit 71b2b82)

Log losses, squared errors and AUCs recompute from the row-level CSVs to within 1e-9. All results are exploratory.

## N1: PASS, candidate for independent review

n 105, 29 hits, classes 2013 to 2022. All five rules hold against both baselines.

| | Top-24 K0 | Base rate | Top-12 K0 read as is |
|---|---|---|---|
| Forward log loss | 0.3712 | 0.5879 | 0.4232 |
| Gain in class resamples | | 99.6% | 92.3% |
| Development log loss (n 128) | 0.3610 | 0.5936 | 0.4030 |
| 2020 on (n 30) | 0.5252 | 0.6490 | 0.5690 |

- Calibration slope 0.80, near the 0.75 floor (the quick check said 0.89). Round 1: 77.7% forecast, 75.0% observed
  (n 28). Later rounds: 8.8% forecast, 10.4% observed (n 77, 8 hits).
- Against the top-12 number the 90% interval is -0.008 to 0.110, so that margin is thin. The two rank players
  equally well (AUC 0.88); the gain is the level of the chance, not the order.

## N2: FAIL

n 223, 64 hits. H1 0.4589, K0 0.4640, M7 0.4547.

- Against K0: better in 87.8% of class resamples (bar 90%) and slightly worse on 2020 on (0.4329 against 0.4316, n 77).
- Against M7: worse, better in only 32.5% of resamples.
- The quick check's 0.4548 and 98% were not reproduced by this spec. The quick version's spec is not on file here, so the
  cause is unknown.
- H2 (diagnostic, cannot pass): 0.4489, better than M7 in 95.4% of resamples, slope 1.00, 2020 on 0.4298 against 0.4305.
  The 90% interval against M7 is 0.0001 to 0.0128. M7 was not rescored in the development check, H2 is the better of
  two arms, and these classes are worn out. It would need its own locked spec, best judged on the 2024 class.

## N3: FAIL in all 12 cells

Root mean squared error in points; ratio is predicted total over actual total.

| Cell | n / hits | EV | Stronger baseline | Resamples won | Ratio | Rules failed |
|---|---|---|---|---|---|---|
| QB 1QB_4FLEX | 105 / 20 | 42.4 | line 41.9 | 27% | 0.65 | 1 2 3 4 5 |
| QB SF_4FLEX | 105 / 20 | 78.5 | line 76.9 | 18% | 0.75 | 1 2 3 4 5 |
| QB 1QB_2FLEX | 105 / 20 | 40.5 | line 40.2 | 39% | 0.70 | 1 2 3 4 5 |
| RB 1QB_4FLEX | 223 / 64 | 81.1 | line 81.5 | 75% | 0.71 | 2 3 5 |
| RB SF_4FLEX | 223 / 64 | 81.1 | line 81.5 | 75% | 0.71 | 2 3 5 |
| RB 1QB_2FLEX | 223 / 64 | 67.3 | line 68.1 | 95% | 0.73 | 2 5 |
| WR 1QB_4FLEX | 323 / 54 | 70.1 | line 69.4 | 19% | 0.89 | 1 2 3 4 |
| WR SF_4FLEX | 323 / 54 | 70.1 | line 69.4 | 19% | 0.89 | 1 2 3 4 |
| WR 1QB_2FLEX | 323 / 54 | 54.1 | line 53.9 | 34% | 0.91 | 1 2 3 4 |
| TE 1QB_4FLEX | 130 / 25 | 42.0 | average 41.6 | 43% | 1.41 | 1 3 5 |
| TE SF_4FLEX | 130 / 25 | 42.0 | average 41.6 | 43% | 1.41 | 1 3 5 |
| TE 1QB_2FLEX | 130 / 25 | 38.4 | line 38.2 | 26% | 1.16 | 1 2 3 |

- A straight line in log pick fit directly to value is as good or better at QB and WR. The RB pick slope beats one hit
  size (81.1 against 85.6), but RB totals run about 28% low and the development check is worse than the line.
- QB totals run 25% to 35% low and TE runs high in two of three formats, as the quick version warned.
- Expected value beats the plain training average clearly at RB and WR (at least 98% of resamples) and in superflex QB.

## N4: benchmark only, no reliable gap anywhere

AUC on identical rows. A gap counts only when the player and class intervals both exclude zero; none does.

| Position, classes | n / hits | ADP | K0 | M7 | ADP minus K0, player 90% | ADP minus M7, player 90% |
|---|---|---|---|---|---|---|
| QB 2020-2022 | 30 / 8 | 0.804 | 0.824 | 0.824 | -0.077 to 0.025 | -0.077 to 0.025 |
| RB 2020-2023 | 77 / 20 | 0.841 | 0.801 | 0.808 | -0.011 to 0.099 | -0.019 to 0.090 |
| WR 2020-2023 | 123 / 22 | 0.911 | 0.882 | 0.878 | 0.0000 to 0.065 | -0.004 to 0.075 |
| TE 2020-2022 | 39 / 6 | 0.889 | 0.904 | 0.919 | -0.086 to 0.045 | -0.086 to 0.000 |

- WR is the closest to a gap, in ADP's favor. This run keeps the 10 WRs without an ADP (none hit) by ranking them last.
- Thin block, 2013 to 2017 and 2019: ADP trails at RB (0.679 against M7 0.817, n 127, 40 hits), WR (0.631 against 0.812,
  n 169, 28 hits) and QB (0.770 against 0.862, n 63, 10 hits), and leads at TE (0.920 against 0.849, n 77, 15 hits). The
  class intervals include zero in every case. Average picks in this block rest on 11 to 32 drafts, and their scale
  differs by year, which hurts ADP when classes are pooled. Do not read it as a real ADP weakness.

# N1 review and serving, 2026-12-26

An independent reviewer rebuilt the labels, folds and scores. Every N1 number above reproduced and all five rules
hold. N2 to N4 were not reviewed.
Accepted for showing on drafted QBs with a linked college record, in superflex leagues only.

- **Unlinked QBs are excluded.** Scored on all 113 drafted QBs, the gain over the top-12 number falls to 78.9% of
  resamples and 2020 on turns worse (0.581 against 0.565). Removing Trey Lance alone reverses both. Their cards show nothing.
- **It is a level, not a better curve.** The top-12 number read as a top-24 chance is too low by construction. A smoothed
  round 1 and later table scores 0.3930 (N1 better in 70% of resamples) and beats N1 on 2020 on. A straight line in log
  pick scores 0.3635. No claim that this spline is the best version.
- **Calibration is loose.** The slope's 90% interval is 0.57 to 1.16. Picks 1 to 3 ran hot: 96% forecast, 9 of 11 hit.
  So the card rounds to 5 points, says "about", stops at 90% and says "under 5%" at the bottom.
- **Served values** (`n1_freeze.py`, `site/data/prospect-sf-qb.js`): classes 2013 to 2022 show their own forward
  out-of-fold chance. Classes 2023 on read the spline fitted on 2008 to 2022 (n 158, 45 hits). Hidden when the served
  top-12 chance is higher: that number is M7, which also uses the college profile. N1 against M7's top-12 number read as it
  stands: 0.3712 against 0.4186, better in 91.9% of resamples (reviewer's check).
- First fresh test: the 2023 class, after the 2026 season closes.
