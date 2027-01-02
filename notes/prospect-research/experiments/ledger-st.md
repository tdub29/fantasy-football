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
