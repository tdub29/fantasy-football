# MD2 charter: December mock pick as an input for DRAFTED players (locked 2026-12-25, before it is scored)

Why: MD1 failed because players mocked in December hit more often than their real draft slot says (about 66 expected, 78 hit). That total is
already seen, and these classes and labels have been used many times, so a pass here is exploratory until independently reviewed.
Hypothesis: the slot curve should read a blend of real pick and December mock pick; sliders keep some value, risers no one mocked keep less.

## Input
log blend = (1-w) x log(real pick) + w x log(mock pick). Mock pick = live builder's rule, for his own draft class.
A drafted player no mock listed: mock pick = max(real pick, D+1), D = deepest mock that class. So past D it adds nothing.
## Arms
- K0 = slot curve at the real pick. MD2 = the same fitted K0 read at the blend; w shared by all four positions, from {0,.1,...,.7},
  chosen by lowest log loss on earlier classes with closed windows (K0 for each refit without that class), ties to the smaller w.
- M7 = served. M7+MD2 = M7 log-odds + (MD2 log-odds - K0 log-odds). This is what would be shown.
## Rows and folds
All linked drafted QB/RB/WR/TE in M4-oof.csv. Forward test classes 2018 on (needs earlier mock classes with closed windows; QB/TE from 2019
if none earlier). Check: leave one class out, 2014 on, against K0 only (M7 has no saved leave-one-out predictions).
## Gate, all must hold
1 forward log loss lower than K0 (MD2) AND than M7 (M7+MD2); 2 each better in at least 90% of 4,000 class resamples, seed 7;
3 leave-one-class-out lower than K0; 4 no worse on classes 2020 on; 5 slope of M7+MD2 within 0.75 to 1.25;
6 no position worse than M7 by more than 0.005. One run, no tuning.
