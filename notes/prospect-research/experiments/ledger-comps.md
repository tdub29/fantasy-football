# CP: comps matched on build, speed, role, production and slot

Requested by Trevor 2027-01-02: comps must be better and more appropriate, judged by football experts, live in the site.
Locked before any grade was read. Comps feed no chance, score or rank.

**What was wrong.** Live comps are nearest on the scoring model's own inputs plus style groups. Those inputs leave out
height (and at QB, size almost entirely), so 5'10" Bryce Young was matched to 6'6" Trevor Lawrence. With no draft pick,
the tight end match had two inputs, so five current college tight ends shared one list of three names.

**New rule** (`projections/prospect_comps.py`). Weighted mean squared gap, in standard deviations of drafted players, over
height, weight, 40 time, the play-style rates, talent score, age and log pick. Weights are fixed in the file by judgment
and were not tuned on any result. A trait the player lacks is left out; one the comp lacks costs half a random gap.
Comps past a cutoff (nine in ten draftees' third comp is inside it) are dropped rather than shown. Current college
players use their median mock pick when they have one.

**Grading** (`cp_grade.py`), forward folds, comps drawn only from earlier classes, same players for both rules, no cutoff:
NFL role error, points error, and height and weight gaps. Run twice: with the pick (drafted cards) and with no pick and
no 40 (college cards).

**Ship at a position when both hold:**
1. NFL role error is not clearly worse: the new rule is at least as good in 20% or more of 4,000 class draws (seed 7).
2. Football reviewers who did not build it, shown both lists without knowing which is which, prefer the new one on more
   players than the old at that position.

Anything the reviewers call absurd is traced to its cause. A fix is made in the rule, never by editing one player's list,
and the changed rule is graded and reviewed again. A position that fails keeps the live rule.

## Version 1 grades (`CP1-*.json`): passes drafted QB, RB, WR and college RB only

Role at least as good in: QB 78% drafted, 4% college; RB 96%, 89%; WR 80%, 7%; TE 11%, 4%. Without a pick or a 40 the
role traits were outweighed by the rest.

## Version 2, locked before its grades were read

Build, role and merit each count a third, renormalized over the traits a player has. Trait weights inside a group are
unchanged. Same grades, same ship rule, applied separately to drafted and college cards. This is the second look at these
folds; there is no third. A list that fails keeps the live rule.

## Version 2 grades (`CP-*.json`)

| List | Role at least as good | Role error live / new | Points error live / new | Height gap, in | Weight gap, lb | Role check |
|---|---|---|---|---|---|---|
| Drafted QB | 82% | 8.89 / 8.29 | 4.26 / 4.89 | 1.6 / 0.9 | 7.7 / 5.9 | pass |
| Drafted RB | 89% | 0.087 / 0.081 | 4.61 / 4.90 | 1.6 / 0.9 | 7.8 / 6.3 | pass |
| Drafted WR | 74% | 2.12 / 2.06 | 4.43 / 4.41 | 1.3 / 1.1 | 8.7 / 7.0 | pass |
| Drafted TE | 32% | 1.61 / 1.66 | 3.22 / 3.05 | 1.0 / 0.8 | 6.4 / 5.2 | pass |
| College QB | 1% | 7.26 / 8.20 | 6.01 / 6.85 | 1.5 / 0.8 | 6.9 / 5.3 | fail |
| College RB | 80% | 0.081 / 0.078 | 5.55 / 5.30 | 1.7 / 0.8 | 7.6 / 5.7 | pass |
| College WR | 6% | 2.13 / 2.26 | 5.18 / 5.17 | 1.2 / 0.9 | 8.1 / 6.1 | fail |
| College TE | 7% | 1.53 / 1.79 | 3.91 / 3.55 | 1.6 / 0.7 | 10.4 / 4.5 | fail |

The live college RB list was approximated here by the profile and style distance, without its explosive-rate input.

## Football review, 2027-01-02

Two reviewers, each given two positions, saw both lists in random order with no labels ("no close comp" appears only in
the new rule, so the blinding is partial). Players preferred, new / live / tie:

| List | New | Live | Tie | Role check | Result |
|---|---|---|---|---|---|
| Drafted QB | 12 | 4 | 0 | pass | ships |
| Drafted RB | 9 | 5 | 2 | pass | ships |
| Drafted WR | 6 | 5 | 3 | pass | ships |
| Drafted TE | 9 | 6 | 1 | pass | ships |
| College RB | 7 | 5 | 0 | pass | ships |
| College QB | 9 | 2 | 1 | fail | keeps the live rule |
| College WR | 9 | 1 | 2 | fail | keeps the live rule |
| College TE | 9 | 1 | 2 | fail | keeps the live rule |

Comps the reviewers called absurd: 18 from the live rule, 4 from the new one (Mateer to Robert Griffin III, Harvey to
Robert Turbin, Harrison Jr. and Tyson to Darrius Heyward-Bey). Many college tight end votes were marked low confidence:
without them that list is 3 to 0. Drafted WR is close to even.

Still missing, per the reviewers: slot, in-line and wide alignment, designed runs against scrambles, yards after contact,
and route skill. None is in the store for past classes.
