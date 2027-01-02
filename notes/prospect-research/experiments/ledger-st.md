# ST: play-style groups, comps and the prospect projections

Requested 2027-01-02. Locked and committed before any candidate score was read.

**Question.** M7 sends every player at a position through the same coefficients, and comps are nearest on those
same inputs. A run-first QB and a pocket QB, or a gadget receiver and a big outside receiver, are treated as one
kind of player. Does knowing the style change the projection, and does it make comps more alike?

**Style inputs** (`projections/prospect_styles.py`), college career through the last season before the draft, no
pick, no NFL stat, no outcome: QB run share, rush yards a game, yards per completion, completion rate, passes a
game, weight. RB carries a game, catches per touch, yards per carry, explosive rate, weight. WR yards per catch,
share of team receiving yards, TDs per catch, carries per touch, weight, height. TE yards per catch, share of team
receiving yards, TDs per catch, weight, height. Rates are pulled toward the training mean on few plays. Where the
combine weight is missing, and for every height, the college roster listing is used.

**Groups.** Diagonal Gaussian mixture, 2 to 4 groups, BIC on the training rows, every group at least 5% of them.
Each player keeps a probability per group; top probability under 70% is a hybrid. Few plays or missing size is
marked limited.

**Looked at before the lock (no outcome, hit, points or projection was read):** group means and member names on
all drafted players. Two changes came from that look: catches a game dropped at RB and TE (it duplicated other
volume inputs and turned the TE groups into a production ranking), and the minimum group size went from 10% to
5% so RB fullback and receiver types could stand apart. TE groups are weak: BIC prefers two groups to one by only
7. Agreement between groups fit on early classes and on all classes (adjusted Rand): QB about 0.5 (early fits
find two groups, not three), RB 0.2 to 0.9, WR 0.5 to 0.9, TE 0.7 to 1.0.

**Candidates**, all on top of the served M7 variant (QB F2, RB F2, WR F3, TE F1), same offset, same ridge grid,
lambda by inner leave-one-class-out, style fit refit inside every outer and inner training fold:
- S1: a shift per group (centered group probabilities).
- S2: S1 plus group probability x talent score, so talent can matter differently by style.
- S3: no groups; the first two principal axes of the style inputs.

**Baseline.** The served M7 projections (ours), recomputed on `M7-oof.csv`'s rows and compared with that file; the
largest difference is reported. Draft slot alone (K0) is also reported.

**Gates, per position and candidate** (charter v2): lower forward log loss than M7 in at least 90% of 4,000 class
resamples (seed 7); slope 0.75 to 1.25; no worse on 2020 and later classes; no worse leave-one-class-out on 2008 to
2019. Twelve looks (three candidates, four positions); a single pass at 90% is expected about once by chance, so a
pass still needs independent review and is labeled as one of twelve. The 2020 to 2023 classes have been scored
before, so there is no untouched holdout.

**Comps.** Today: nearest draftees on the model's inputs weighted by coefficient size. New: that distance and the
style distance, each divided by its median over the training players, combined as the root of the sum of squares,
equal weight, not tuned. Graded on the forward folds, comps drawn only from training classes:
- role error: gap between his NFL role in his first three seasons and his three comps' average (QB rush yards a
  game, RB catches per touch, WR and TE yards per catch);
- points error: the same for best fantasy points a game;
- share of comps in his own top group.
Style-aware comps ship at a position unless role error is higher than today's rule. They change no projection.

## Result (2027-01-02, `ST.json`, `ST-oof.csv`, `ST-comps.csv`; one run after the lock commit 8e658f3)

**Projections: no candidate passes at any position. The served projections do not change.** Forward log loss, same
players, lower is better; win = share of class resamples where the candidate beats recomputed M7.

| Position (n / hits) | M7 | S1 groups | S2 groups x talent | S3 style axes |
|---|---|---|---|---|
| QB (105 / 20) | 0.3949 | 0.3915 (98%) | 0.4153 (19%) | 0.3720 (100%) |
| RB (223 / 64) | 0.4580 | 0.4613 (30%) | 0.4558 (93%) | 0.4888 (3%) |
| WR (323 / 54) | 0.3448 | 0.3426 (90%) | 0.3436 (69%) | 0.3497 (7%) |
| TE (130 / 25) | 0.3983 | 0.3870 (70%) | 0.3949 (79%) | 0.3957 (86%) |

Every one that reached 90% failed another gate: QB S1 and S3, RB S2 and WR S1 were all worse leave-one-class-out on
2008 to 2019; QB S1 and WR S1 were also worse on 2020 and later classes.

**The M7 baseline did not reproduce.** Recomputed on today's store it moves from the saved file by up to 0.15 in one
probability (QB log loss 0.3949 against 0.3610 saved). K0 is unchanged at QB and TE, so the draft-only part is the
same. The cause, traced in the full review: best rush yards a game was revised upstream for 13 drafted QBs in the 2026-11-30
build and one more on 2026-12-09 (Driskel 44.8 to 56.7, Logan Thomas 49.8 to 57.1), and that tipped
the inner search, which now picks different ridge strengths (QB 2014: 0.3 before, 100 now). So the QB gains above are against a weakened baseline: against the saved M7 file all
three QB candidates are worse (`ST-saved-baseline.json`). Against that file TE S1, S2 and S3 win 91%, 100% and 94%,
are no worse on 2020+ and pass every gate that file allows (leave-one-class-out exists only for recomputed M7, where
all three are no worse). On the locked baseline they win 70% to 86% and are slightly worse on 2020+, so they fail. TE style is the one
idea worth a fresh test when the 2023 TE class matures. This also shows M7's QB chance depends on which classes the
ridge search sees, a weakness older than this work.

**Comps on drafted players' cards: style brings the average role error down at every position, so they ship there.**
The gain is clear at WR only. At QB it is likely (40 players, t interval -0.04 to 3.20 rush yards). At RB and TE the
90% interval includes no change.

| Position | NFL role measured | Players | Error today | Error with style | Win | Points error today / with style | Comps in his own group |
|---|---|---|---|---|---|---|---|
| QB | rush yards a game | 40 | 10.5 | 8.9 | 96% | 4.59 / 4.26 | 67% to 87% |
| RB | catches per touch | 135 | 0.087 | 0.081 | 85% | 4.41 / 4.61 | 72% to 87% |
| WR | yards per catch | 186 | 2.47 | 2.14 | 100% | 4.22 / 4.43 | 46% to 82% |
| TE | yards per catch | 66 | 1.73 | 1.60 | 83% | 3.48 / 3.22 | 63% to 77% |

At RB and WR the comps' average fantasy points are about 5% further from his own: style comps say what kind of
player he is, a little less about how good (the points error rises in about 86% of resamples). They are not a
projection. The QB gain comes from the two rushing inputs, which measure in college what the role measure counts
in the NFL; without them the QB error rises from 10.5 to 11.3.

**Comps on college cards** have no draft pick in the match. The first run did not grade that version; the independent
review did, and `st_college_comps.py` repeats it (`ST-college-comps.json`):

| Position | Players | Error before | Error with style | Win |
|---|---|---|---|---|
| QB | 40 | 8.57 | 7.49 | 96% |
| RB | 144 | 0.082 | 0.077 | 80% |
| WR | 193 | 2.47 | 2.13 | 100% |
| TE | 63 | 1.61 | 1.98 | 2% |

Style makes college TE comps worse, so under the locked rule college TE cards keep the old comps. (Since 2027-01-02
they use the build, role and merit rule in `ledger-comps.md`.) The RB row grades
the general rule; the college RB cards' own rule (`college_rb_comps.py`) improved in 93% of resamples in the review.

**First review, 2027-01-02** (superseded by the full review below)**:** projections unchanged, accepted. Comps accepted with fixes, all made: college TE
comps, this wording, the RB group renamed "Receiving or fullback" (half of it is fullbacks).

The first published file adds comps and styles to the 2026-12-29 card data, so no score moves with this change. A
fresh build on newer stats moves 44 college profile scores and 7 tiers; that is new data, not style.

Served groups are frozen in `projections/prospect-styles.json` (fit on every drafted player with a college link), so
a data refresh cannot rename them. Refit with `python projections/prospect_styles.py --freeze`.

## Full pipeline review, 2027-01-02: failed 15 of 24 checks

Rejecting all 12 projection candidates stands, and no chance, score, rank or tier reads style. These statements above were
wrong or missing:

- **No simple reference was scored.** Against the position average on the same players, style comps were worse at RB
  (-0.0116, 90% -0.0193 to -0.0040), WR (-0.204, -0.407 to -0.002) and TE (-0.272, -0.445 to -0.099), and unproven at QB
  (+0.49, -0.80 to 1.78). Comps are examples of similar players. They do not estimate his NFL role.
- **Coverage.** 427 of 782 players were graded (QB 40, RB 135, WR 186, TE 66). The rest had no NFL role (100 passes,
  50 touches or 20 catches) or comps without one.
- **Groups are not firm types.** Over 60 class resamples, agreement with the served groups (adjusted Rand, median / 5th
  percentile) is QB 0.67 / 0.50, RB 0.68 / 0.29, WR 0.57 / 0.29, TE 0.68 / 0.25. New random starts change the group count
  at WR, RB and TE. At TE one group fits better in all 10 folds, and the code never allowed one. The page drops the TE
  label and calls the others a rough description. QB serves 3 groups and WR 4; folds mostly used 2 and 3.
- **Group names** claimed alignment and route depth, which are not inputs. Renamed: Big, Small longer gains, Small shorter
  gains, Fewer big plays. A trait under 0.25 standard deviations is no longer listed.
- **"Comps in his own group"** is circular: distance and groups share inputs. The role measures also overlap an input at
  every position, not only QB.
- **Input choice was not fold-local.** Style inputs were revised after looking at all drafted players, and each position's
  M7 version was chosen on these same folds. Early folds are thin: the first QB fold has 19 players and 3 hits.
- **Looks.** 12 projection looks, 8 comp comparisons, one college RB rule and one ablation. With 10 or 11 classes a 90%
  resample rule passes a no-gain candidate 12% to 27% of the time.
- **Budget.** Hits allow about 2 added terms at QB, 3 at TE, 5 at WR and 6 at RB. QB S2 used 6.
- **No TE style retest is planned.** One more class cannot settle it; about 57 are needed at the observed gain.
- **Rookie ADP** was on file from 2020. AUC, ADP / M7: QB 0.804 / 0.824 (30), RB 0.841 / 0.808 (77), WR 0.911 / 0.878
  (123), TE 0.889 / 0.919 (39). No reliable gap.

**M7 on current data.** Log loss saved / current data with the saved penalties / recomputed: QB 0.3610 / 0.3627 / 0.3949,
RB 0.4547 / 0.4543 / 0.4580, WR 0.3433 / 0.3435 / 0.3448, TE 0.4008 / 0.3994 / 0.3983. Recomputed QB M7 is worse than
draft slot alone (0.3634). Served chances are frozen and did not move, but a rebuild would move them by up to 0.046 at QB
and TE, 0.043 at RB and 0.008 at WR. `m7-inputs-2027-01-02.csv` (sha256 `d367657a2afeb2a1`) now freezes the inputs as of today.
The next refit must score from a frozen table with downloads off, use a penalty rule that does not jump on small input
changes, and serve draft slot alone at QB unless the college adjustment beats it there.

Players, hits and saved M7 forecast hits by group. Small groups were handled as shifts inside one pooled model:

| Group | n | Hits | Forecast |
|---|---|---|---|
| QB Pocket / Mixed / Run-first | 55 / 31 / 19 | 6 / 7 / 7 | 7.5 / 7.1 / 3.9 |
| RB Fewer big plays / Explosive / Receiving or fullback | 152 / 60 / 11 | 42 / 20 / 2 | 35.5 / 18.1 / 1.5 |
| WR Big / Small shorter / Small longer / Gadget | 150 / 102 / 58 / 13 | 26 / 14 / 13 / 1 | 23.4 / 13.5 / 13.8 / 1.2 |
| TE Big-bodied / Receiving | 76 / 54 | 11 / 14 | 15.2 / 16.2 |

`ST-college-rb-rows.csv` holds the rows behind the college RB card rule.
