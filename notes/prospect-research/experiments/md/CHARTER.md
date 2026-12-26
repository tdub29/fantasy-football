# MD1 charter: college hit chance from a December mock (locked 2026-12-25, before any mock is joined to a draft pick or outcome)

Served today: a college player's hit chance is K0 (draft-slot curve) read AT his mock pick, as if the mock were his draft pick.
Hypothesis: December mocks miss often (slides, returns to school, undrafted), so the served chance is too high, most of all early.
Nothing about mock accuracy has been scored in this project before. K0 and the hit labels have been used many times.

## Data
Archived pages (Wayback Machine) nearest December 22 of the year before each draft, classes 2014 on: Tankathon, WalterFootball (Walt, all
archived rounds), WalterFootball (Charlie Campbell). Kept only if dated November 1 to January 14. QB, RB, WR, TE only.
Mock pick = the live builder's own rule (`censored_median` with omissions, else listed median) over that class's pages.
Actual pick = his real pick in that draft or a later one; never drafted = undrafted. Hit = the served label (QB/TE top 12 within 4 years,
RB/WR top 24 within 3), from M4-oof.csv, else rebuilt from the prospect DB; undrafted = rebuilt the same way.
Rows whose hit window is still open are not scored.

## Arms
- SERVED: K0(mock pick), K0 refit on each fold's training classes.
- MD1, the only candidate: sum over training mock players j of w_j x K0(actual pick of j), w_j a normal kernel on log mock pick, sd 0.35,
  position-pooled weights, position's own K0; undrafted j counts as chance 0; then made non-increasing in mock pick (isotonic).
- Reported only: a two-number fit, log-odds(hit) = a + b x log-odds(SERVED).

## Folds
Forward (primary): class c, mock-to-pick pairs from classes before c (at least 3), K0 from classes c minus window or earlier.
Leave one class out (check): both parts from every other class.

## Gate, all must hold (QB, RB, WR, TE pooled, because each alone is small)
1 lower forward log loss; 2 better in at least 90% of 4,000 class resamples (seed 7); 3 lower leave-one-class-out log loss;
4 forward predicted hits over actual hits within 0.75 to 1.33 and closer to 1 than SERVED; 5 no position worse by more than 0.01 log loss.
One run, no tuning. A pass still needs an independent review before it is shown. A fail leaves the site as it is.
