# IDP prospect ranking: pre-score record

Model id `yuh-idp-prospect-rank-v1`. Committed before any held-out score was computed; the commit that
adds this file is the timestamp. Code, inputs and this record are in the same commit. A change after
the first `score` run is an addendum below and is labelled exploratory.

## Decision

Trevor drafts and trades for defenders in yuH (Sleeper 1312276370583220224, 10 teams, two IDP_FLEX
slots, no DL, LB or DB slot). He needs an order of incoming defenders, inside DL, LB and DB and across
them. Without a model he would use NFL draft pick. The output is a rank. No points or odds are shown.

## Contract

| Item | Value |
|---|---|
| Target | total yuH points in NFL seasons 1 to 3, regular season, zero for a player who never played. Fit on its square root |
| Why three seasons | rookie contracts and the offense charter's RB/WR window; points missed through injury or a bench role count against him, as they do on a roster |
| Scoring | `Leagues/yuH/league.json`. Official solo tackles = nflverse solo + tackle-with-assist (matches Sleeper's 2012, 2019 and 2024 totals to 0.1 to 0.3 tackles a player). 2025 differs from Sleeper by 1.2 tackles a player. Blocked kicks are missing before 2025, special-teams tackles are as nflverse records them |
| Grain, time T | one drafted defender, the moment after his pick |
| Population | every DL, LB and DB drafted 2008 to 2023: nflverse has no defensive TFL or QB hits for 2003 to 2007. Undrafted players are outside it |
| Maturity | 2023 is the last class with three closed seasons. 2024, 2025 and 2026 are open and cannot be scored |
| Position | as listed at the draft. LB therefore mixes stand-up rushers and off-ball players; DL mixes edge and interior |
| Role | EDGE or IDL; off-ball or rush LB; CB or S. From combine and draft listing, college roster listing and weight. A linebacker is a rusher when the combine listed him DE, EDGE or DL, or at 235+ lb with sacks at 7% or more of his college tackles |
| Folds | test classes 2013 to 2023, each trained on classes at least three years older (first fold trains on 2008 to 2010). 11 folds |
| Inside the training classes | medians, scales, curves, and the ridge penalty from {1, 10, 30, 100, 300, 1000} by leave-one-class-out |
| Independent unit | the draft class. 11 classes, so an interval is a bootstrap over classes (4,000 draws, seed 7) |

## Inputs and what exists

| Input | Source | Coverage of drafted defenders |
|---|---|---|
| Draft pick, listing | nflverse draft_picks | 100% |
| College id | repo linker (ESPN id, else name + school + final season) | 84 to 91% of 2008 to 2014, 91 to 100% after; misses are mostly non-FBS |
| College tackles, sacks, INT, forced fumbles | ESPN public career line | 79 to 93% of 2008 to 2019, 91 to 99% after |
| College passes defended | same | reads zero for everyone before the 2016 season, so it is missing there. Shown, never fitted |
| College TFL, hurries | ESPN box scores | 2016 on, and only 4 to 16% of game rows until 2023. Not fitted |
| Pressures, coverage snaps, slot or box alignment | none public for college | none |
| Age on draft day | nflverse birth date | 95 to 100% |
| Recruiting stars | sportsdataverse recruits | 36% in 2008, 64 to 92% after |
| Weight, forty | combine, else college roster weight | weight 92 to 100%; forty falls from 90% to 46% |
| Mock-draft picks, past classes | none archived here | so pre-draft use of a mock pick cannot be back-tested |

A missing value is the training median at his position, with a missing flag for the college line and the
forty. 149 of 984 DBs are split into CB or S by their later NFL listing because nothing earlier did; that
is a small look-ahead in the role split and is disclosed. Sources are revised files, not first prints.
While checking inputs, the to-date 2026 totals of 25 open-class rookies were printed. They are in no fit.

## Models

| Id | Order |
|---|---|
| M0, the one to beat | pick alone: a log-pick curve per position, which is pick order inside a position |
| M1 | separate log-pick curves for each role |
| M2 | M1 plus the college line (best and final season tackles a game, best season sacks a game, career INT and forced-fumble rates), slopes shared inside a position |
| M2r | M2 with separate slopes for each role |
| M3 | M2 plus age, years since high school, stars, power conference, weight, forty |
| C0, reported only | the college line with no pick |

M1 and M2r are the test of whether edge and interior, off-ball and rush, corner and safety need separate
fits. Box against deep safety and slot against outside corner cannot be tested: no public college source
records alignment.

## Pass rule, per position

Start at M0. Take M1, M2, M2r, M3 in that order. A candidate replaces the current model only if all hold
against it:

1. the mean over test classes of the within-class Spearman correlation with the target is higher in at least 90% of class bootstrap draws;
2. squared error on the square-root scale is no higher;
3. the mean gain over classes 2018 to 2023 is not negative;
4. the mean three-year points of its top three players per class are at least 97% of the current model's.

The last model standing is served at that position. If none passes, pick order is served and the page says
so. Twelve comparisons are made, so about one could pass rule 1 by luck alone; rules 2 to 4 are the guard.
With 11 classes and an assumed class-to-class spread of 0.08 in the gain, a true gain near 0.05 is
detectable; anything smaller should be expected to fail.

Reported without gating: every model against M0, Spearman against best season PPG (8+ games), each role's
own correlation, all defenders ranked together, and C0.

## Serving

- Drafted classes 2024 to 2026: the served model fit on classes 2008 to 2023, labelled as a draft-day rank,
  beside what each has scored so far.
- College players: the same model at the mock-consensus pick when mocks name him, labelled unvalidated before
  the draft. Players no mock names get a college production order in yuH scoring, never a projection.
- The 2024 to 2026 orders are frozen with a hash in `experiments/idp-prospective-2024-2026.json` before those
  windows close. The 2024 class closes after Week 18 of 2026 and is the first untouched test. (Superseded: see
  addendum 2, its points to date were already in the inputs.)

## Addendum, 2027-01-02, after independent review. Exploratory

- The pass rule covered the order inside each position. The order across positions was never gated, and yuH
  has only IDP_FLEX slots, so it matters.
- The reviewer's check, made after the scores were seen with cutoffs they chose: on held-out picks 1 to 64,
  off-ball linebackers averaged 304 yuH points over three seasons (n 47) and edge rushers listed as LB 194 (n 36),
  against 209 and 252 on the M0 curve. Putting edge LBs on the DL curve moved the all-defender within-class
  Spearman from 0.404 to 0.451 on picks 1 to 64 (100% of draws) and 0.623 to 0.624 on all picks (68%).
- Decision: M0 stays. The all-picks result misses the 90% bar. The page marks these players and says their overall
  rank likely runs high. "Edge LB on the DL curve" is the named challenger, scored after Week 18 of 2026
  on classes 2013 to 2024 together, all-defender Spearman, all picks, under rule 1. The 2024 class alone and picks
  1 to 64 are reported beside it. It was picked after 2024 points were visible, so 2024 alone cannot confirm it.
- Serving fix: position is now the draft listing, as the contract says, and ranks are set before players who left
  the league are dropped. The first build used Sleeper's current listing.
- The 2024 class is not blind: its points to date were in the committed inputs when the orders were frozen. Its
  order was fixed before the window closed. 2025 is the first mostly unseen class.
- The branch was pushed to the public remote, scores included, before this review. That broke the reviewer contract.

## Addendum 2, 2027-01-02, after the full pipeline review. Written before `M1p` was scored

Corrections to the text above:

- The challenger was misnamed. "Edge LB on the DL curve" alone gives 0.426 on picks 1 to 64 and 52% of draws on all picks.
  The 0.451 and 68% above come from a second change made with it: off-ball LBs get a curve fit without the edge LBs.
  That two-curve order is `C2` in `projections/idp_role_curves.py`, and it is the challenger from here on.
- Edge LBs averaged 193 yuH points on picks 1 to 64, not 194.
- "Nothing beat pick" meant no gain of about 0.03 or more was detected inside a position. It is not evidence that pick is
  as good. The bootstrap over 11 classes is also lenient: with no true gain it passes 12 to 20% of the time, not 10%.
- M2r and M3 need about 930 and 960 training rows. The 2013 to 2017 folds have 377 to 890, so those two were
  tested short of data.
- 2024 is not an untouched test. Its points to date were in the inputs when the orders were frozen.
- Dated public lists existed and were left out of the ladder. FantasyPros dynasty lists from late July 2021 to 2023 trailed
  pick inside positions by 0.081 rank correlation [-0.018, 0.181], three classes, with edge rushers listed as LB missing.

The gate missed the order that matters. yuH starts two IDP_FLEX, so the pick is made across positions, and M0's only
modeling choice is how positions interleave. On held-out picks 1 to 100 M0 is too low on off-ball LBs by 2.77 on the
square-root scale [2.01, 3.52] and on safeties by 2.43 [1.61, 3.26], and too high on edge LBs by 1.16 [-0.36, 2.68].
M1 gains 0.026 [0.013, 0.038] and M3 0.032 [0.015, 0.049] on that order. That slice was chosen after scores were seen.

Of the five candidates below only `M1p` was new. M1, M2 and M3 had been scored on this slice by the pipeline review, and
`C2` on picks 1 to 64 and all picks by the first reviewer.

Next comparison, all defenders together. Descriptive: the primary moved from all picks to picks 1 to 100 after results
were seen, so there is no pass rule and no candidate can pass.

- Primary: mean within-class Spearman with three-year yuH points on picks 1 to 100, against M0. Interval: t with one degree
  of freedom fewer than the number of classes, 90% two-sided. All picks and picks 1 to 64 are reported beside it.
- Candidates: M1, M2, M3, `C2`, and `M1p`, which shrinks each role's pick curve toward its position's curve. Five looks.
  Partial pooling was not considered in the first charter. Edge LBs are the small group: 89 held-out, 36 in the top 64.
- Classes 2013 to 2023 are development data for all of them. They can choose a candidate, never confirm one.
- Forward classes cannot confirm one soon. Two can detect a gain of about 0.07 to 0.10; five or six are needed, closing after
  the 2031 or 2032 season. A switch before then is a judgment on development data, is Trevor's call, and is registered
  `live-unvalidated`.
- `C2` and `M1p` orders for 2024 to 2026 are frozen in `experiments/idp-role-prospective-2024-2026.json` before the 2024
  window closes. The other models are in `experiments/idp-prospective-2024-2026.json`.
- Not covered: startable value. Only 13% of picks 1 to 100 ever beat the 40th-best IDP season, and most of the role-aware
  gain is below that line. The top-24 season test is a separate charter.
- Not verified: that each DL, LB or DB listing was visible on draft day. Sources are revised files without retrieval dates.

## Addendum 3, 2027-01-02: role-aware orders scored, independent review accepted as development evidence only

`experiments/IDP3.json`, held-out rows in `experiments/idp-role-heldout.csv`. Gain over M0 in mean within-class Spearman,
all defenders together, classes 2013 to 2023, 90% t interval:

| Order | Picks 1-100 | Classes ahead | Picks 1-64 | All picks |
|---|---|---|---|---|
| `C2` | +0.022 [0.011, 0.033] | 8 of 11 | +0.047 | +0.002 |
| `M1p` | +0.025 [0.016, 0.035] | 11 of 11 | +0.048 | -0.003 |
| M1 | +0.026 [0.013, 0.038] | 9 of 11 | +0.048 | -0.008 |
| M3 | +0.032 [0.015, 0.049] | 10 of 11 | +0.066 | +0.002 |

- All four hold after correcting for five looks. M2 (+0.027) does not. None is separated from another.
- The gain is the linebacker split. With every LB treated as off-ball it is gone (`C2` -0.005, `M1p` 0.000). The college page
  treats them all that way today, so a role-aware order there needs a rusher rule first. Weight, listing and career
  college sack rate keep it (+0.026, +0.028).
- Startable value moves little. AUC for ever posting a top-24 season on picks 1 to 100 goes from 0.749 to 0.775 (`C2`) and
  0.773 (`M1p`). Points above the 24th-best defender in each class's top 5, 10 or 20 show no reliable gain.
- Past pick 100 the gain is gone. Safeties stay too low under every order (2.2 to 2.4). Edge LBs go from too high (1.2)
  to too low (1.1 `M1p`, 1.5 `C2`).
- M0 stays live. Any switch is Trevor's call and is registered `live-unvalidated`.
- The definitions, frozen orders and slice numbers reached the public remote in PR #108 before this review. The scores did not.
