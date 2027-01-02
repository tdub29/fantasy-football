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
| College RB | 72% | 0.081 / 0.078 | 5.54 / 5.43 | 1.6 / 0.8 | 7.5 / 5.7 | pass |
| College WR | 6% | 2.13 / 2.26 | 5.18 / 5.17 | 1.2 / 0.9 | 8.1 / 6.1 | fail |
| College TE | 53% | 1.71 / 1.68 | 3.76 / 3.60 | 1.5 / 0.7 | 10.6 / 4.5 | pass |

The live college RB list was approximated here by the profile and style distance, without its explosive-rate input.

**Grading error, corrected 2027-01-02.** The college grades used each test player's `speed_score`, which is built from
his combine 40, a number no current college player has. An independent reviewer found it. With it blanked, college TE
went from 7% (fail) to 53% (pass) and college RB from 80% to 72%; QB and WR do not use it. The comps rule, its weights
and the ship rule did not change. By the locked rule college TE ships the new comps. Its role gain over the earlier rule
is about zero (+0.026, -0.402 to +0.455): no harm shown, no gain shown.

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
| College TE | 9 | 1 | 2 | pass (corrected) | ships |

Comps the reviewers called absurd: 18 from the live rule, 4 from the new one (Mateer to Robert Griffin III, Harvey to
Robert Turbin, Harrison Jr. and Tyson to Darrius Heyward-Bey). Many college tight end votes were marked low confidence:
without them that list is 3 to 0. Drafted WR is close to even.

This is one reviewer per position, so it is thin evidence. Two-sided sign tests: drafted QB 0.08, RB 0.42, WR 1.0, TE
0.61, college RB 0.77. Reviewers could also see height and weight, which the new rule matches on directly.

Still missing, per the reviewers: slot, in-line and wide alignment, designed runs against scrambles, yards after contact,
and route skill. None is in the store for past classes.

## Against simple references, 2027-01-02, after the play-style review

Scored with `cp_refs.py` once the rule was live, on every player the new comps can grade. It chose nothing. Cells are the
new rule's gain in error, with a 90% class-level t interval; above zero is better.

Each cell ends with its number of players.

| List | Role vs three random draftees | Role vs position average | Role vs earlier rule | Points vs three nearest picks |
|---|---|---|---|---|
| Drafted QB | +4.027 (+3.202 to +4.852), 47 | +1.309 (+0.201 to +2.418), 47 | +0.594 (-0.640 to +1.828), 39 | -0.540 (-1.547 to +0.467), 105 |
| Drafted RB | +0.012 (+0.002 to +0.023), 143 | -0.008 (-0.021 to +0.005), 143 | +0.007 (-0.004 to +0.017), 137 | -0.285 (-0.701 to +0.131), 223 |
| Drafted WR | +0.403 (+0.307 to +0.498), 200 | -0.111 (-0.256 to +0.034), 200 | +0.064 (-0.119 to +0.246), 191 | -0.332 (-0.582 to -0.081), 324 |
| Drafted TE | +0.123 (-0.135 to +0.380), 77 | -0.325 (-0.571 to -0.079), 77 | -0.054 (-0.326 to +0.218), 66 | +0.160 (-0.185 to +0.505), 130 |
| College RB | +0.014 (+0.008 to +0.019), 146 | -0.006 (-0.013 to +0.000), 146 | +0.003 (-0.006 to +0.011), 143 | -0.816 (-1.431 to -0.200), 223 |
| College TE | +0.279 (+0.007 to +0.550), 77 | -0.165 (-0.422 to +0.092), 77 | +0.026 (-0.402 to +0.455), 63 | -0.389 (-1.016 to +0.237), 130 |
| College QB | +3.620 (+2.695 to +4.545), 51 | +0.668 (-0.535 to +1.871), 51 | -0.941 (-1.863 to -0.020), 44 | -2.502 (-3.444 to -1.560), 105 |
| College WR | +0.220 (+0.011 to +0.430), 202 | -0.312 (-0.551 to -0.073), 202 | -0.128 (-0.279 to +0.022), 192 | -1.096 (-1.513 to -0.679), 324 |

- Better than random on NFL role: every list but drafted TE, which is unproven.
- Better than simply guessing the position average: drafted QB only. Worse at drafted TE and college WR. The earlier
  rule, which college QB and WR still use, is not separated from the average: QB +1.02 (-0.28 to +2.33), WR -0.23
  (-0.48 to +0.02).
- The three nearest picks use the real NFL pick, which a college player does not have yet, so for the college lists that
  column is a harder reference than anything available at the time.
- The earlier rule is separated from the new one only at college QB, where the earlier rule is better.
- On points, the three nearest draft picks are closer at drafted WR and at college QB, RB and WR. Comps are examples, not
  a forecast, and the page says so.
- The ship rule asked only for "at least as good in 20% of draws" against the earlier rule. That shows no clear harm, not
  a gain. The football review leans to the new rule at most positions but settles none of them.
