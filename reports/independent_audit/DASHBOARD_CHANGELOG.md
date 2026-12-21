# Hub changes

The existing CBB Hub has a new **Audit** tab. The other tabs work as before.

| Section | Shows |
|---|---|
| Models | Version, frozen date, fingerprint, record, average price, break-even, units, return, ranges, line value, value after price, drawdown. Original and game day side by side |
| Execution | First verified entry, 5 to 60 minute delays, last line, DraftKings open and close, and accepted bets kept apart |
| Data health | Alerts, missing runs, stale ratings, bad quotes, missing prices and lines, unmatched games, every grading correction, last updates, and a day-by-day log |
| Diagnostics | Past seasons against this one, early season against the rest, matched controls, totals calibration, signal distribution, input drift |
| Every bet | Prediction time, signal, ratings age, side, original quote, verified quote, closing quote, score, grade, units, line value and corrections, with filters for date, model, record, book, signal strength, side, timing, first-quote status and result |

- Filtered groups are labeled exploratory, and records that share games are never totaled together.
- The Results tab opens with the verified record and keeps the original ledger below it.
- A banner on every tab says when signals use old ratings or odds are more than three hours old.
- Feed games are matched by exact team name, and quotes proven wrong are kept off the slate, the parlay and the price flags. The archive keeps them.
- The page reads an `audit` block from the hub export, or `audit.json` beside the page if the export predates it.

## Corrections shown

31 graded rows differ from the original record: one sign-flipped spread, one spread game that was never matched (it appears in both records at both lines), one totals bet with an earlier quote, and 25 FanDuel totals bets that had aged out of the hub's seven-day window. One final score was revised after settlement (Southern at Oregon, 85 to 84) with no effect on any grade.

## Supporting code

- `src/integrity/`: quote checks, grading, records, prediction store, health checks, closing value and the hub block.
- `src/export_hub.py`: adds the audit block, tracks revised final scores, and logs suspended markets and mismatched opposing spreads.
- `src/forward_log.py`: records failed runs and fills the prediction store after each run.
- `.github/workflows/forward-log.yml`: fails once a day when a prediction run is missing or stale.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Page loaded in a browser at phone and desktop widths, all five sections and all older tabs, no script errors. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | None. |
| **Exploratory** | None. |
| **Missing data** | The full live export was not run here, because Torvik and ESPN cannot be reached from this environment. |
| **Unresolved** | None. |
