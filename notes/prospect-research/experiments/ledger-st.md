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
same. The store has changed since (college links were corrected on 2026-12-26; which QB input moved was not traced), and
the inner search now picks different ridge strengths (QB 2014: 0.3 before, 100 now). So the QB gains above are against a weakened baseline: against the saved M7 file all
three QB candidates are worse (`ST-saved-baseline.json`). Against that file TE S1, S2 and S3 win 91%, 100% and 94%,
are no worse on 2020+ and pass every gate that file allows (leave-one-class-out exists only for recomputed M7, where
all three are no worse). On the locked baseline they win 70% to 86% and are slightly worse on 2020+, so they fail. TE style is the one
idea worth a fresh test when the 2023 TE class matures. This also shows M7's QB chance depends on which classes the
ridge search sees, a weakness older than this work.

**Comps on drafted players' cards: style brings the average role error down at every position, so they ship there.**
The gain is clear at QB and WR. At RB and TE the 90% interval includes no change.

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

Style makes college TE comps worse, so under the locked rule college TE cards keep the old comps. The RB row grades
the general rule; the college RB cards' own rule (`college_rb_comps.py`) improved in 93% of resamples in the review.

**Independent review, 2027-01-02:** projections unchanged, accepted. Comps accepted with fixes, all made: college TE
comps, this wording, the RB group renamed "Receiving or fullback" (half of it is fullbacks).

The first published file adds comps and styles to the 2026-12-29 card data, so no score moves with this change. A
fresh build on newer stats moves 44 college profile scores and 7 tiers; that is new data, not style.

Served groups are frozen in `projections/prospect-styles.json` (fit on every drafted player with a college link), so
a data refresh cannot rename them. Refit with `python projections/prospect_styles.py --freeze`.
