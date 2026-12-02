# Report

One-page report (`report.tex`, built with `tectonic report.tex`) and its two figures, made by `uv run villagedrift report-figures`. Report text is Nikhil's; this directory holds the layout, figures and the rules behind them.

## Figures
- **Fig 1** (four panels): monthly drift and gaming rates with the harness changes (T02); first-flag chance by run day on village goals (T07); what came before each run's first drift, by period (M03); drift and gaming by kind of goal, same mix of models (T06). Numbers are read from those analyses' `results.json`.
- **Fig 2:** timeline of one goal. Agents with a flagged day or a callout get a lane coloured by that day's census verdict; the rest share one summary row. Numbered markers tie points on the lanes to callouts at the selected agent's blocker and drift onset and the goal's gaming findings.
- **Icons:** `report/icons/<lab>.png`, cut from the AI Village site's model icons (AI Digest).

## Case selection rule (frozen before any candidate was listed)
- **Candidates:** M03 items (first drift onset of a goal run) whose final codes are `blocker = yes` and `drift_is_fallback = yes` (both validated in M03); the run is on a village goal (not an individual goal); at least 3 standard-harness agents have a run on that goal; and the goal has at least one gaming-flagged agent-day.
- **Draw:** candidates ordered by `sha256("report-case:" + run_id)`; the first is used. No other candidate is looked at for the figure.
- **Why these criteria:** a blocker followed by a fallback is the most common onset pattern measured (M03); several agents on one goal show models side by side; a gaming day lets one figure show both kinds.
- **Quotes:** every quote in a callout is a finding's evidence quote or an excerpt of the cited record, and is checked by code against the raw record text. Each callout carries its record id.

## Building
- `uv run villagedrift report-figures`, then `cd report && tectonic report.tex`.
- `report.pdf` (the compiled page) is committed; `figures/` is not. Fig 2 quotes raw records. The code holds only record ids and character spans; the text is read from the raw data at build time.
- Labs without an icon file get a lettered badge.
