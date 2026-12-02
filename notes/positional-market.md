# What these leagues pay by position

Generated 2026-12-01 by `projections/analyze_positional_market.py`. Each ratio is what managers pay per KTC point for the first position against the second; 1.00 means the league prices them the way KTC does. Ranges are the 10th to 90th percentile over bootstrap resamples of trades. A ratio resting on fewer than 8 trades at either position is suppressed.

Two estimators. The symmetric fit balances every trade with a per-position multiplier and a per-piece term; trade counts are trades containing the position. The best-asset regression is model-free: for whoever received the single most valuable asset, how much more KTC they sent, by that asset's position; trade counts are trades headlined by it. It is attenuated toward 1.00 when KTC misprices the headline asset: in the self-check, lognormal KTC error of sd 0.45 on the star turns a planted 0.50 into about 0.65 while the symmetric fit still reads 0.50. Read its gaps from 1.00 as a lower bound.

Trades with a player KTC has no history for at the trade date (nearly always a player since off the board) cannot be priced and are dropped, which leans the sample toward trades between established starters.

## Password is taco (1QB, 83 trades, 2022-2026)

Dropped: 33 with an unpriceable player, 14 with a pick more than two drafts out.

### Symmetric fit

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | 0.96 | 0.76 to 1.14 | 13 QB, 36 WR |
| QB vs RB | 0.98 | 0.80 to 1.15 | 13 QB, 21 RB |
| TE vs WR | 1.06 | 0.83 to 1.38 | 17 TE, 36 WR |
| PICK vs WR | 1.17 | 1.00 to 1.40 | 75 PICK, 36 WR |

Extra-piece multiplier: x1.88 (80% range 1.61 to 2.19). The side taking one more piece hands over that much more KTC per extra piece.

### Best-asset regression

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | 1.00 | 0.89 to 1.12 | 10 QB, 15 WR |
| QB vs RB | 0.90 | 0.80 to 1.02 | 10 QB, 10 RB |
| TE vs WR | 0.94 | 0.83 to 1.05 | 8 TE, 15 WR |
| PICK vs WR | 1.09 | 1.02 to 1.16 | 37 PICK, 15 WR |

Extra-piece multiplier: x1.55 (80% range 1.49 to 1.61). The side taking one more piece hands over that much more KTC per extra piece.

## Phi Kap Fantasy (1QB, 3 trades, 2024-2026)

Dropped: 0 with an unpriceable player, 0 with a pick more than two drafts out.

Only 3 priceable trades; at least 15 are needed to fit.

## The League (superflex, 50 trades, 2023-2026)

Dropped: 9 with an unpriceable player, 11 with a pick more than two drafts out.

### Symmetric fit

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | suppressed | QB in only 5 trades, need 8 | 5 QB, 22 WR |
| QB vs RB | suppressed | QB in only 5 trades, need 8 | 5 QB, 16 RB |
| TE vs WR | 0.87 | 0.60 to 1.12 | 11 TE, 22 WR |
| PICK vs WR | 1.27 | 0.93 to 1.94 | 47 PICK, 22 WR |

Extra-piece multiplier: x1.87 (80% range 1.36 to 2.78). The side taking one more piece hands over that much more KTC per extra piece.

### Best-asset regression

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | suppressed | QB in only 4 trades, need 8 | 4 QB, 12 WR |
| QB vs RB | suppressed | QB in only 4 trades, need 8 | 4 QB, 5 RB |
| TE vs WR | suppressed | TE in only 6 trades, need 8 | 6 TE, 12 WR |
| PICK vs WR | 0.91 | 0.81 to 1.04 | 20 PICK, 12 WR |

Extra-piece multiplier: x1.36 (80% range 1.27 to 1.46). The side taking one more piece hands over that much more KTC per extra piece.

## yuH (1QB, 26 trades, 2023-2026)

Dropped: 2 with an unpriceable player, 0 with a pick more than two drafts out.

### Symmetric fit

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | suppressed | QB in only 3 trades, need 8 | 3 QB, 19 WR |
| QB vs RB | suppressed | QB in only 3 trades, need 8 | 3 QB, 18 RB |
| TE vs WR | suppressed | TE in only 4 trades, need 8 | 4 TE, 19 WR |
| PICK vs WR | 1.18 | 1.01 to 1.49 | 21 PICK, 19 WR |

Extra-piece multiplier: x1.29 (80% range 1.18 to 1.44). The side taking one more piece hands over that much more KTC per extra piece.

### Best-asset regression

| Price ratio | Central | 80% range | Trades |
|---|---|---|---|
| QB vs WR | suppressed | QB in only 2 trades, need 8 | 2 QB, 9 WR |
| QB vs RB | suppressed | QB in only 2 trades, need 8 | 2 QB, 7 RB |
| TE vs WR | suppressed | TE in only 0 trades, need 8 | 0 TE, 9 WR |
| PICK vs WR | 1.22 | 1.05 to 1.45 | 8 PICK, 9 WR |

Extra-piece multiplier: x1.42 (80% range 1.31 to 1.54). The side taking one more piece hands over that much more KTC per extra piece.

