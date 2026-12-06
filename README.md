# Fantasy Football Dynasty Hub

I built a web app and data pipeline for dynasty fantasy football. It brings roster planning, weekly lineup decisions, playoff paths, trades, and college scouting into one place, using each league's lineup slots, scoring, and supported playoff rules.

[Run the demo](#run-the-demo) · [Model and engineering evidence](docs/PROJECT-EVIDENCE.md) · [Data pipeline](docs/PIPELINE.md)

![Fantasy Football Dynasty Hub screenshot showing league standings and roster analytics](docs/images/fantasy-football-01.webp)

## What you can do

| Decision | What the app gives you |
| --- | --- |
| **Set a lineup** | Compare Sleeper, market-derived projections, and analyst ranks. The weekly check surfaces injuries, legal swaps, and close calls with each source's points. |
| **Work out a playoff path** | See projected records, playoff and bye odds, and late-season scenarios tied to actual matchups and league tiebreakers. |
| **Evaluate a trade** | Compare both teams' legal lineups and title odds before and after a proposed deal, alongside dynasty market value, age, and future picks. |
| **Scout a prospect** | Review college production grades, position-specific NFL hit odds, historical comparisons, and draft-slot scenarios based on dated mock drafts. |
| **Investigate a matchup** | Explore expected fantasy points, opponent strength, coverage and alignment splits, game logs, and kickoff weather. |

The app also includes a live Sleeper draft room and a waiver bidding tool that draws on historical claims. The [evidence index](docs/PROJECT-EVIDENCE.md) links each major feature to its code, validation, and limits.

## What I built

- **League-aware simulation.** The browser simulator carries forward completed results and uses live points where available. Trade comparisons reuse the same random draws before and after the deal so the two outcomes are easier to compare. [Browser simulation](site/js/app.js) · [Simulation CLI](site/js/trade-sim.js) · [Forecast evidence](docs/PROJECT-EVIDENCE.md#league-forecasting-and-trades)
- **Prospect research and scoring.** I joined college, recruiting, draft, and NFL outcomes in SQLite, tested models on chronological draft classes, and published the baseline comparisons and calibration results. The app distinguishes a college profile from hit odds evaluated at a projected draft slot. [Model card](notes/prospect-research/model-card.md) · [Validation charter](notes/prospect-research/validation-charter-v2.md)
- **Football data engineering.** Python builders reconcile player IDs across feeds and publish compact static bundles for the JavaScript app. I audited individual-defender scoring against recorded matchup totals and traced a double count to overlapping team-defense weights. [Pipeline](docs/PIPELINE.md) · [Scoring audit](notes/idp-scoring-audit-2026-11-26/VERDICT.md)

## Run the demo

From the repository root, with Python 3:

```bash
python -m http.server 8000 --directory site
```

Open [localhost:8000/?demo](http://localhost:8000/?demo). The checked-in demo uses real NFL players in a fictional league with its own browser storage. It needs no login, API keys, or npm build. Full feed refreshes have separate source requirements. [Refresh instructions](docs/PIPELINE.md)

## Sources and credits

I maintain the app, data integration, decision tools, and evaluation code. Sleeper and supported ESPN leagues supply league data. KeepTradeCut supplies dynasty market values. BettingPros, PrizePicks, FantasyPros, and credited analysts provide market lines and rankings where available. nflverse and ffopportunity provide football data and expected-points inputs. See the [source and method details](docs/PROJECT-EVIDENCE.md#data-and-source-credit).

[MIT License](LICENSE) · [Trevor White's portfolio](https://twhite.dev)
