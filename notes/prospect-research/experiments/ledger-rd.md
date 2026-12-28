# Experiment ledger: RD1, projected rookie draft order and what each slot usually returns

Written 2026-12-27, before any order was scored. Request: a mock rookie draft view on the prospects page with 1QB,
superflex and tight-end-premium toggles, and beside each player what his rookie slot usually is (example given: a player
scored 95 at the 1.03, "what is the 103 usually").

## What was seen before the lock

Coverage counts only: how many rookies of each class have a KeepTradeCut (KTC) value in June, and which are missing. No
order, error or slot average had been computed. MFL June rookie ADP for 2020 to 2023 was scored against hit rates in N4.

## Question and target

In what order will a rookie class be drafted in each format, given position and NFL pick? The target is the June market
order, not who turns out best. It is a market projection and makes no claim to find value.

## Data

- KTC value, 1QB and superflex, first weekly reading from June 1 to July 1 of the draft year, from
  `site/data/ktc-history.js`. Classes 2023 to 2026. Earlier classes are left out because KTC has dropped many of their
  busts, so the survivors are not the class.
- Every drafted QB, RB, WR and TE from nflverse `draft_picks`, not `prospect-model.js`, which has no row for 88 of the
  players drafted since 2014, among them Kadarius Toney, Rondale Moore and Jermaine Burton. Leaving misses out would
  flatter every slot.
- MFL June rookie ADP 2020 to 2026, a public documented export, all formats mixed. Check only, never an input.

## Rule RD1

Per format: log(KTC June value) = class effect + position intercept + position slope x log(NFL pick), least squares. A
class is ordered by that value, ties to the earlier pick. TE premium multiplies tight ends by KTC's own current
half-point premium ratio, fitted as a straight line in log value over today's tight ends. No history exists to test that.

## Tests

Leave one class out, 2023 to 2026. Error of an order: over the players in the actual top 24 of that class and format, the
mean absolute gap between projected and actual slot. Only players with a June value are ordered.

- B0: NFL pick order. B1: the page's current Score order, ties to the earlier pick.
- RD1 is used only if, in both formats, its mean error over the four classes is lower than B0's and B1's, and it beats B0
  in at least 3 of the 4 classes. If it fails, the view orders by NFL pick and says so.
- Reported, no gate: the same error against MFL ADP by class, using the mean of the two formats' slots.

## Slot history

Order each class 2014 to 2026 with the adopted rule from the final fit, then average by slot over classes:

- Usual score: the draft-slot score (chance at his real NFL pick as a percentile of drafted players at his position). The
  number a college player shows is the same scale, so the two compare directly. All 13 classes.
- Usual starter rate: share of players that hit the page's existing line (QB and TE top 12 in years 1 to 4, RB and WR
  top 24 in years 1 to 3), classes 2014 to 2022, where every window has closed. One slot has 9 players, so each slot pools
  itself and its two neighbours, up to 27 players.
- Reported, no gate: how far the usual score moves if classes 2023 to 2026 are ordered by their real June values instead.

## Limits known before scoring

Four classes. The fit reads real NFL picks and the page feeds it mock picks, whose error is unmeasured. The rule knows
only position and pick, so it cannot see a player the market likes more than the NFL did.
