# Fantasy Football model and engineering evidence

This index links each product capability to its implementation and the evidence behind it. Trevor White maintains the application, data pipeline, and evaluation code. The source credits below identify external data, rankings, models, and strategy references.

## Prospect modeling

| Contribution | Evidence and scope |
| --- | --- |
| **College-to-NFL player database** | Linked college careers, recruiting, draft, combine, and NFL outcomes in SQLite. The data notes describe identifier matching and fallback joins. [Database builder](../projections/prospect_db.py) · [Data sources](../notes/prospect-research/data-sources.md) |
| **Drafted-player hit odds** | Published position-specific forecasts and model cards. The target is a top-12 PPR points-per-game season for QB and TE, or top 24 for RB and WR, with an eight-game minimum. Evaluation uses chronological draft-class folds, an embargo for outcome maturity, baseline log loss, calibration, and class-level bootstrap comparisons. The card records historical results by position. An untouched prospective confirmation window has yet to be scored for M7. [Model card](../notes/prospect-research/model-card.md) · [Validation charter](../notes/prospect-research/validation-charter-v2.md) · [M7 experiment ledger](../notes/prospect-research/experiments/ledger-m7.md) · [Frozen out-of-fold predictions](../notes/prospect-research/experiments/M7-oof.csv) |
| **College profiles and mock-draft scenarios** | Fit the college profile on FBS exits including undrafted players, then show how a prospect grades against drafted peers. Mock-pick odds evaluate the drafted-player curve at a consensus mock slot. The consensus records the source count and date. Historical fit results support the profile study. Pre-draft accuracy for the mock-pick odds remains unestablished. [College profile experiment](../notes/prospect-research/experiments/PB1.json) · [Mock consensus methodology](../notes/prospect-research/mock-consensus.md) |
| **Production grades and draft value** | Built drafted-player reference grades for dominator share, breakout age, and RB yards per carry. Fit position-specific monotone draft-capital curves for three-year value above replacement. [Production grade methodology](../notes/prospect-research/production-grades.md) · [Draft-capital builder](../projections/build_capital_ratings.py) |

## League forecasting and trades

| Contribution | Evidence and scope |
| --- | --- |
| **Season and playoff simulator** | Starts from league standings and the remaining schedule. Uses applicable divisions, median games, tiebreakers, byes, and in-progress matchup inputs. Late-season clinch and elimination paths enumerate supported results and identify where final points can change a tied result. Simulation odds depend on the projection inputs and scenario rules. [Application](../site/js/app.js) · [Standings examples](../site/js/title-odds.test.js) · [Scenario examples](../site/js/playoff-scenarios.test.js) |
| **Trade Lab and Trade Finder** | Rebuild both teams' legal lineups after a hypothetical trade and simulate the championship impact. Paired random draws reduce noise in the comparison. The uncertainty band measures simulation noise. Weekly projection error and future roster decisions can also affect real outcomes. [Browser simulation](../site/js/app.js) · [Simulation CLI](../site/js/trade-sim.js) · [Paired comparison examples](../site/js/trade-title-odds.test.js) |
| **Roster Blueprint and draft picks** | Combine league-specific lineup scarcity and value over replacement with KTC values, positional aging, and pick ownership. Known pick slots take precedence. Unknown slots use roster-strength estimates, with modeled Max PF or lottery outcomes in supported standings views. Aging and future pick prices are planning assumptions. [Dynasty methodology](FRAMEWORKS.md) · [Application](../site/js/app.js) |
| **Draft and waiver tools** | Reuse league lineup and scoring logic in the Sleeper draft room. Model waiver bid ranges and win odds with comparable historical claims, and solve for competing bids under a shared budget. Historical winning bids proxy what a manager must beat. [Draft architecture](ARCHITECTURE.md#draft-room-draft-the-one-live-polling-view) · [Waiver method examples](../site/js/waiver-board.test.js) · [FAAB research](../notes/faab-bid-archetypes-2026-09-16.md) |

## Weekly projections and advanced NFL stats

| Contribution | Evidence and scope |
| --- | --- |
| **Multi-source PPR projections** | Build player estimates from price-adjusted BettingPros consensus props, compatible PrizePicks lines, and Sleeper fills. Store provenance by stat so market-derived figures can be read alongside borrowed inputs and separate analyst rankings. [Weekly projection builder](../projections/build_weekly_rankings.py) · [Odds conversion](../projections/devig.py) · [Lineup check](../projections/lineup_check.py) |
| **Stats Lab and game detail** | Build browser-filterable split data from public play-by-play, participation, Next Gen Stats, and FTN charting. Encode sparse stat buckets so the browser can reaggregate without refetching raw plays. Serve game pages with plays and drives. Show measured and estimated route counts according to source coverage, and label the lookup fallback for ffopportunity xFP. [NFL builders](../projections/build_nflverse_suite.py) · [Split cube](../projections/build_split_cube.py) · [Game pages](../projections/build_game_pages.py) · [xFP comparison](../notes/xfp-methodology.md) |
| **Schedule and weather** | Compute position-specific opponent strength against a leave-one-out baseline. Join kickoff-time forecasts to stadiums and roof status. [Schedule strength](../projections/build_sos_grid.py) · [Game weather](../projections/build_game_weather.py) |
| **IDP scoring audit** | Found that a prior mapping applied team-defense weights to individual defenders. In the published Weeks 9 to 11, 2026 audit, the Sleeper-stat scoring path matched within 0.01 points on 98.2% of 167 scored player-weeks. For 131 matched nflverse rows, correcting the mapping raised agreement within 0.01 points from 55.7% to 87.0%. The verdict documents rounding and remaining cross-feed differences. [Audit verdict and per-player receipts](../notes/idp-scoring-audit-2026-11-26/) · [IDP matchup builder](../projections/build_idp_dvp.py) |
| **Kickers, team defense, and research boundaries** | The kicker board uses a simple implied-team-total reference. Team-defense context uses market totals and observed rates alongside Sleeper projections. The IDP expected-stats and RB fumble-risk forecasts were withdrawn from the app, with observed stats and diagnostics retained where shown. [Kicker board metadata](../site/data/kickers.js) · [Defense inputs](../projections/build_defense_model.py) · [Withdrawal review](../notes/reviews/gemini-model-fixes-2026-11-27.md) |

## Application and pipeline engineering

- **Static delivery.** Build data in dependency order with Python, publish timestamped JavaScript bundles, and serve the vanilla JavaScript app on Cloudflare Pages. The refresh adapter records each step and exits nonzero when steps fail. [Build orchestration](../projections/build_all.py) · [Refresh adapter](../projections/analysis_refresh.py)
- **Account isolation.** Use separate local storage for the fictional demo. The hosted profile function verifies Cloudflare Access identity and stores linked-account preferences per user in D1. Sleeper and supported public ESPN integrations have different coverage. [Demo implementation](../site/js/demo.js) · [Account implementation](../site/js/account.js) · [Profile endpoint](../cloudflare/functions/ff/api/profile.js)

## Data and source credit

Sleeper supplies league and player data. ESPN supplies supported public league data and college statistics used in the prospect pipeline. KeepTradeCut supplies dynasty market values. BettingPros and PrizePicks supply eligible market inputs, and FantasyPros carries consensus and individual analyst rankings. Jacob Gibbs's original boards retain attribution. Full-PPR derivatives are labeled separately.

The Stats Lab uses nflverse feeds, including FTN charting where available, and integrates ffopportunity's expected-points model. The project builds the joins, fallback logic, filters, and comparisons around those inputs. Open-Meteo supplies weather forecasts. The dynasty framework notes credit Jeremiah Smith and Dynasty Domain for strategy concepts used in the trade views. [Data pipeline](PIPELINE.md) · [College data sources](../notes/prospect-research/data-sources.md) · [Dynasty methodology](FRAMEWORKS.md)

## Keeping project evidence current

Update the relevant entry when a feature ships or a model's serving status changes. Record the contribution, the merge or release link, the source path, and the validation scope. For a numeric result, record the cohort, date range, metric, and comparison. Use the latest model card or verdict to check whether a historical result still describes the currently served model.

For a portfolio, resume, or interview, use the contribution column for the claim and the linked artifact for the evidence. Cite a commit permalink when a result needs to stay tied to a specific implementation.
