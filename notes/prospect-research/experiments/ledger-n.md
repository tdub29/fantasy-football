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
