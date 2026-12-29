# Data pipeline

## Preview the checked-in app

Run from the repository root:

```bash
python -m http.server 8000 --directory site
```

Open http://localhost:8000/?demo. The checked-in fictional league needs no login or API keys.

## Refresh data

```bash
python projections/analysis_refresh.py --quiet
```

The pipeline runs builders in dependency order and writes static bundles to
`site/data/`. It uses Sleeper, KeepTradeCut, FantasyPros, nflverse, and other
public feeds. External availability, schema changes, and optional credentials
can prevent individual steps from completing. Inspect the per-step results.

`players-nfl.json`, `Leagues/`, `historical/`, FAAB inputs under `notes/`, and
curated source inputs under `site/data/` are retained because builders read them.
See [historical data setup](../historical/README.md) for source acquisition.
The account-free preview uses the checked-in demo league and separate browser storage.

### IDP play context

Each data refresh builds `projections/idp-play-context.json` from cached
[nflverse play-by-play and rosters](https://nflverse.com/dictionary/).
It keeps erased pass breakups, erased sacks and quarterback hits, and defensive
pass interference, holding, and illegal contact at play level. A pass target
and a penalized defender are separate observations. Holding or illegal contact
can involve a different receiver from the one the quarterback targeted.
Named sacks and hits cover only documented pressures. Unknown player identities
and source coverage are retained. This file supplies research evidence.
Official fantasy scoring and projection inputs use their existing sources.

Rebuild just this file from the local cache with
`python projections/build_idp_play_context.py --offline`.

### IDP role opportunities

The refresh builds `projections/idp-role-context.json` from dated depth
charts, defensive snaps, and the current OverTheCap contract snapshot. It
records the incumbent and younger players in the same depth-chart role,
scheduled contract timing, and observed defensive usage when the incumbent
was absent. Other depth-chart players are possible competitors.

A scheduled expiry creates a scenario worth tracking. A team can extend
the incumbent, add another defender, or split early-down and passing-down
duties. Defensive snap totals show playing time. Package-level roles require
more detailed observations. The collector preserves unknowns and supplies
conditional evidence for dynasty analysis.

Rebuild the evidence from current local sources with
`python projections/build_idp_role_context.py`.

The next step writes `projections/idp-pass-context.json`. Full player
participation supports observed passing-down usage and personnel counts
when available. Otherwise, named late-down play credits document specific
plays and on-field shares remain unknown. Formation and personnel describe
team context. Player alignment requires its own evidence.

Pressure totals and defensive snaps are matched by player and game and
kept distinct from any documented pressure rate per pass rush. The same
file records known absences and sourced in-game injury limitations
separately. Rebuild it with `python projections/build_idp_pass_context.py`.

## Optional inputs and integrations

- `site/data/build_jacob_gibbs.py` needs a manually supplied analyst-board CSV.
  Run `build_gibbs_fullppr.py` for the derived full-PPR board, and
  `site/data/_sources/build_gibbs_brief.py` for its presentation. Derived rankings
  must remain labeled separately from the analyst's original half-PPR board.
- `site/data/build_expert_rankings.py` reads curated `_expert_sources.json` inputs.
- Source-capture refresh helpers may use local X tooling outside this repository.
  Saved source captures remain available for the checks that read them.
- Kicker integration can use a sibling `kicker-analysis` checkout. It is optional
  and is not required for static preview.
- Optional API keys appear in `.env.example`. Set them in your shell; do not
  commit credentials. Some browser-based imports require an interactive session.
- `cloudflare/` contains an optional profile API. Hosting and account setup are
  separate from running the static preview.

## Offline checks

```bash
node --check site/js/app.js
node --test "site/js/*.test.js"
```

Tests cover lineup selection, trade simulation, draft-pick assumptions, player
identity, and data-source handling. Some statistical tests can be slow.
