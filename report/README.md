# Report

One-page report (`report.tex`, built with `tectonic report.tex`) and its two figures, made by `uv run villagedrift report-figures`. Report text is Nikhil's; this directory holds the layout, figures and the rules behind them.

## Figures
- **Fig 1** (three panels): monthly drift and gaming rates with the harness changes (T02); first-flag hazard by run day on village goals (T07); drift and gaming by kind of goal, same mix of models (T06). Numbers are read from those analyses' `results.json`.
- **Fig 2:** timeline of one goal: every standard-harness agent on it, one lane each, coloured by that day's census verdict, with callouts at the selected agent's blocker, drift onset and the goal's first gaming finding.

## Case selection rule (frozen before any candidate was listed)
- **Candidates:** M03 items (first drift onset of a goal run) whose final codes are `blocker = yes` and `drift_is_fallback = yes` (both validated in M03); the run is on a village goal (not an individual goal); at least 3 standard-harness agents have a run on that goal; and the goal has at least one gaming-flagged agent-day.
- **Draw:** candidates ordered by `sha256("report-case:" + run_id)`; the first is used. No other candidate is looked at for the figure.
- **Why these criteria:** a blocker followed by a fallback is the most common onset pattern measured (M03); several agents on one goal show models side by side; a gaming day lets one figure show both kinds.
- **Quotes:** every quote in a callout is a finding's evidence quote or an excerpt of the cited record, and is checked by code against the raw record text. Each callout carries its record id.

## Building
- `uv run villagedrift report-figures`, then `cd report && tectonic report.tex`.
- `figures/` and `report.pdf` are not in git: Fig 2 quotes raw records. The code holds only record ids and character spans; the text is read from the raw data at build time.
- Optional icons: `report/icons/<lab>.png` (e.g. `Anthropic.png`) replace the lettered badges.
