# Experiment ledger: MD1 and MD2, December mock drafts (2026-12-25)

Status: both candidates rejected. Nothing on the site changes. Charters, scripts, matched rows and forward predictions are in `md/`.
Independent review 2026-12-25: both rejections accepted. The live-number section was sent back and is corrected below. The live number is a
research check, not a validated claim for the site.

Data: archived Tankathon and WalterFootball mocks dated Nov 1 to Jan 14, classes 2014 to 2026, one to three mocks a class.
Raw pages are not committed. Some pages timed out and are missing: 2015 is picks 1 to 16 only, 2016 lacks Walt's picks
17 to 64, and 2021 has Tankathon plus Walt's picks 17 to 64. Whether those pages exist in the archive was not checked.

## How far December mocks miss (QB, RB, WR, TE, classes 2014 to 2025)

| Mock pick | n | Median mock | Median real pick | Went in round 1 | Undrafted |
|---|---|---|---|---|---|
| 1-16 | 67 | 6 | 8 | 85% | 0% |
| 17-32 | 39 | 25 | 33 | 49% | 0% |
| 33-64 | 115 | 46.5 | 60 | 25% | 10% |
| 65 on | 166 | 87 | 134.5 | 4% | 27% |

## The live college number (draft-slot curve read at the mock pick)

First check of this number against outcomes. Three players were scored twice under two spellings (Benny Snell, Albert Okwuegbunam, Collin
Johnson); the figures here count each once, so they differ slightly from `MD1-oof.csv`.

| Check | n | Forecast hits | Actual hits | Log loss | Slope (90% class interval) | AUC |
|---|---|---|---|---|---|---|
| Forward, classes 2017 to 2023 | 244 | 78.7 | 78 | 0.511 | 1.11 (0.81 to 1.54), before the spelling fix | 0.77 |
| Leave one class out, 2014 to 2023 | 305 | 105.7 | 100 | 0.549 | 0.83 (0.55 to 1.19), before the spelling fix | 0.74 |

- Always guessing the sample's own hit rate scores about 0.62 forward.
- The near-exact forward total is partly luck: chance alone moves it by about 6.6 hits (one SD), and two misses offset. Picks 1 to 16
  forecast 18.9 against 22; picks 65 on forecast 21.6 against 16.
- Weakest at TE: AUC 0.65 forward, 0.57 leaving one class out.
- Limits: only players a mock listed; fewer mocks per class than the live page uses; labels used many times before.

## MD1: average the curve over where mocked players really went. FAIL

Forward log loss 0.5277 against 0.5114 served, better in 4% of class resamples. Leave one class out 0.5510 against 0.5502. It forecast
65.8 hits against 78. Mocks do miss, but mocked players hit more often than their real slot says (78 against 67.8 by the reviewer's count,
about 1.8 SD: suggestive, not established).

## MD2: use the December mock as an input for drafted players. FAIL

Locked after MD1, with MD1's totals already seen. Forward n 424, 89 hits, classes 2018 to 2023: slot curve 0.3802, with mock 0.3812; served
M7 0.3819, with mock 0.3830. The weight was 0 in four of six classes and the mock
lost in the other two; the script's 8.5% resample win share is rounding noise. Leave one class out 0.3932 against 0.3955. The mock's fitted weight was 0 to 0.2.
Players who slid 1.5 times past their mock hit 16 times against 12.3 (slot) and 13.4 (M7) forecast, n 68: too few to use.

## Notes

- A first MD2 run hit a time limit before printing a score. The same script was rerun split into its two halves.
- Returning players' later draft picks were in MD1's forward training pairs. Without them MD1 scores 0.5281 instead of 0.5277.
- MD2 cut "deepest mock" at the first gap in the pages (96 instead of 127 in 2020, 31 instead of 128 in 2016), a deviation from its charter.
  Corrected by the reviewer it still fails: 0.3806 against 0.3802, and 0.3824 against 0.3819.
- No hidden MD2 gain: the best fixed weight in hindsight (0.1) gains 0.0004 on the slot curve and 0.0001 on M7.
- `join.py` imports the live mock builder as `bmc` (`site/data/build_mock_consensus.py`) and `FF` must point at a checkout with the DB.
- Tre Harris (2025) also appears twice; his window is open, so he is not scored.
