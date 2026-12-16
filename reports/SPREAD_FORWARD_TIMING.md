# Spread forward testing: which prediction counts, and how it is graded

Review and repair of the forward test of the frozen spread model. The frozen model, its signal, sides and 1.0 threshold are read as logged and not changed. The repaired code is in the audit worktree and has **not** been deployed: the live hub still runs the old logic.

All figures are prospective (logged before tip) and cover predictions logged from December 9, 2026 and games through the evening of December 15, evaluated at 2026-12-16T08:00:00Z. The sample is a week old and far too small to judge the model.

## Summary

- The hub showed the **latest** prediction on the slate while the track record graded the **earliest**. A game could show no lean on the slate and still be counted as a lean in the record, or the reverse. Between December 9 and 15 this happened in **11 of 228 games**.
- The two are now separate, named records built by one shared function: **Original** (earliest eligible prediction, never replaced) and **Game day** (latest eligible prediction logged on the game's Eastern date, locked at tip). They are scored separately and never added together.
- The live track record **loses results as quotes age out of the hub's 7-day window**. As of this audit it is already missing 4 graded leans from December 9, and 5 more leans are graded at the wrong first line because their real first quote has left the window. A **permanent settlement ledger** fixes this; a test rebuilds it with 7, 3 and 1 days of quotes and gets identical results every time.
- **16 of 276 games in the odds feed never match a schedule game** because of spellings such as "uconn" and "ole miss". Every game-day lean with no line but one came from this. An alias table recovers 15 of the 16.
- Prices: grading uses the actual FanDuel price on the backed side. The old silent fall-back to −110 is removed; a lean with no usable price is counted and reported, not graded. No lean in this week lacked a price.
- Record so far (aliases on, full archive): original at the first line **28–17** (+8.32 units), original at the last line **25–20** (+2.77), game day at the first line **30–21** (+6.14), game day at the last line **28–23** (+2.48). Every range comfortably includes a losing record.

## The two records

`src/spread_forward.py`, function `select()`. One function feeds the slate, the results page and the ledger, so they cannot disagree.

A logged row is **eligible** when it is a prospective row of the frozen spread model with a readable log time, a readable tip time, a readable signal, a log time strictly before tip, and a logged side that agrees with its logged signal. Reconstructions and rows logged at or after tip never count. A row whose time cannot be verified is quarantined with a reason.

| Record | Which eligible row | Changes afterwards? |
|---|---|---|
| **Original** | The earliest | Never. Passes are kept too. |
| **Game day** | The latest one logged on the game's Eastern calendar date, as of the time of evaluation | Updates through the day, locked at tip. No game-day row means the game is not in this record. |
| Preview | The latest one, for a game on a future date | Shown on the slate, counted in neither record. |

The row is selected first; the threshold (exactly 1.0, on the logged value, no rounding) is applied to the selected row afterwards. One game counts once per record. If a game's tip moves, the latest logged tip is used; a game moved to another date gets a new id in the schedule and is a new game.

### Regression check, December 9–15

| | Expected | Got |
|---|---|---|
| Unique prospective games | 228 | 228 |
| Original qualifying (before sportsbook filters) | 55 | 55 |
| Latest qualifying | 62 | 62 |
| Qualification changes | 11 | 11 (9 became a lean, 2 stopped being one, 0 switched sides) |
| Clemson at South Carolina, original | −1.158, qualifies | -1.158, qualifies |
| Clemson at South Carolina, latest | −0.974, pass | -0.974, pass |

Quarantined rows: 3 (tip time missing). Games with a game-day prediction: 228 of 399; future previews: 128.

## Grading

For each record, each lean is graded twice, at real FanDuel prices, one unit each:

- **First line:** the first valid FanDuel spread seen at or after the prediction's log time and before tip.
- **Last line:** the last valid FanDuel spread seen after the prediction's log time and before tip.

Details that changed:

- **True poll times.** The hub compresses quotes into runs with a first and last time. Grading now reads the raw private archive, where every two-minute poll is its own row, so the quote time is the real time it was seen.
- **No assumed price.** A missing or impossible price on the backed side excludes the lean from grading and adds one to "No price".
- **Valid line:** a number, in half-point steps, within 60 points.
- **Flags, not exclusions:** a last quote seen 30 or more minutes before tip is flagged as a stale close; a quote whose own book timestamp is 30 or more minutes older than our poll is flagged. This week: none of either.
- **Closing-line value:** the backed team's first number minus its last number, so positive means the first line was the better one.

## The four scorecards

| Record | Graded at | Predictions | Leans | With a line | No line | No price | Settled | Pending | W–L | Win rate | 95% range | Units | Return | 95% range | Line coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Original (earliest prediction) | first FanDuel spread after the prediction | 399 | 95 | 63 | 32 | 0 | 45 | 18 | 28–17 | 62.2% | 47.6 to 74.9 | +8.32 | +18.5% | -29.9 to 34.8 | 66.3% |
| Original (earliest prediction) | last FanDuel spread before tip | 399 | 95 | 63 | 32 | 0 | 45 | 18 | 25–20 | 55.6% | 41.2 to 69.1 | +2.77 | +6.2% | -30.3 to 21.9 | 66.3% |
| Game day (latest prediction on game day) | first FanDuel spread after the prediction | 228 | 62 | 61 | 1 | 0 | 51 | 10 | 30–21 | 58.8% | 45.2 to 71.2 | +6.14 | +12.0% | -28.2 to 25.4 | 98.4% |
| Game day (latest prediction on game day) | last FanDuel spread before tip | 228 | 62 | 61 | 1 | 0 | 51 | 10 | 28–23 | 54.9% | 41.4 to 67.7 | +2.48 | +4.9% | -27.5 to 14.0 | 98.4% |

The original record's coverage is lower only because it includes games on future dates that FanDuel has not posted yet. Win-rate ranges are Wilson intervals; return ranges resample the six playing dates and are very wide.

| Record | Leans with both lines | Avg CLV (points) | Beat the close | Matched | Lost to the close |
|---|---|---|---|---|---|
| Original (earliest prediction) | 54 | +0.56 | 46.3% | 27.8% | 25.9% |
| Game day (latest prediction on game day) | 61 | +0.29 | 39.3% | 37.7% | 23.0% |

The line has moved toward the model's side on balance, as it does in the backtest, and both records do better at the first line than at the last. That pattern is the main thing worth watching as the sample grows.

## First game-day prediction from the previous day's ratings

This is the forward record closest to the backtest, which scores each game once from data through the day before. It takes the first eligible prediction logged on the game's Eastern date whose ratings snapshot is the previous day and is listed in `data/forward/ratings_sources.csv` as a saved morning copy.

| Record | Graded at | Predictions | Leans | With a line | No line | No price | Settled | Pending | W–L | Win rate | 95% range | Units | Return | 95% range | Line coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| First game-day prediction, previous-day ratings | first FanDuel spread after the prediction | 228 | 62 | 61 | 1 | 0 | 51 | 10 | 30–21 | 58.8% | 45.2 to 71.2 | +6.14 | +12.0% | -28.2 to 25.4 | 98.4% |
| First game-day prediction, previous-day ratings | last FanDuel spread before tip | 228 | 62 | 61 | 1 | 0 | 51 | 10 | 28–23 | 54.9% | 41.4 to 67.7 | +2.48 | +4.9% | -27.5 to 14.0 | 98.4% |

So far it is identical to the game-day record, because the log runs once each morning and the single evening run added one row. The two will separate if a later same-day run is added. Of 399 games, 228 have such a prediction.

## The settlement ledger

Private file `data/raw/leans/spread_v1_ledger.csv` (the audit's replayed copy is `data/raw/audit/forward/spread_v1_ledger_replay.csv`). One row per game per record, passes included, holding the selected prediction (log time, ratings snapshot, signal, side), both observed quotes (time seen, line, price, flags), the final score, both results and units, CLV, and when the row was locked and settled.

- The original prediction and its first quote are fixed the moment they are first written.
- At tip the row is **locked**: prediction, quotes and prices are frozen from the archive as it stood and never recomputed.
- When the final score arrives the row is **settled** and never touched again.

Verification: the ledger was built from the full archive, then updated again with only the newest 7, 3 and 1 daily files. All six scorecards were unchanged each time. Rebuilding from scratch with only 7 days (what the live hub effectively does) gives original first-line 25–16 in 41 leans against the ledger's 28–17 in 45; with 3 days it keeps 3 leans. Unit tests cover the same property (`Ledger.test_results_survive_a_shorter_quote_window_and_rebuilds`).

## Does the signal hold at different distances from the close?

Each settled lean graded at the FanDuel spread that stood a given number of hours before tip (only where the prediction already existed and a quote was seen within 3 hours of that mark). The last column of each group is the average number of points better than the closing number.

| Line taken | Original: leans | W–L | Units | Points better than close | Game day: leans | W–L | Units | Points better than close |
|---|---|---|---|---|---|---|---|---|
| 24 hours before tip | 15 | 10–5 | +4.21 | 1.0 | 0 | 0–0 | +0.00 | — |
| 12 hours before tip | 26 | 15–11 | +2.61 | 0.308 | 19 | 11–8 | +1.89 | 0.316 |
| 6 hours before tip | 29 | 16–13 | +1.78 | 0.241 | 34 | 18–16 | +0.60 | 0.206 |
| 3 hours before tip | 34 | 19–15 | +1.97 | 0.294 | 39 | 22–17 | +2.68 | 0.282 |
| 1 hours before tip | 43 | 26–17 | +6.55 | 0.256 | 49 | 29–20 | +6.22 | 0.224 |
| last seen before tip | 45 | 25–20 | +2.77 | 0.0 | 51 | 28–23 | +2.48 | 0.0 |

Earlier lines were better numbers by a quarter to a third of a point, a full point a day out, and the record is weakest at the last line. With 45 to 51 leans none of this is evidence yet; it is here so the same table can be read again in January. The historical version of this question, with thousands of games, is in `SPREAD_BACKTEST_CORRECTED.md`, section 10.

## Hub changes (in the worktree only)

- **Slate.** The spread cell shows the game-day prediction with "game day, updating" or "game day, locked" and its log time; for a future game it shows a preview; the original prediction is listed underneath whenever it differs, with "became a lean", "no longer a lean" or "switched sides".
- **Results.** A three-way switch (Original, Game day, First game-day). Each view has its own two scorecards with predictions, leans, with a line, no line, no price, settled, pending, record, win rate with range, units and return, then CLV, then that record's leans with log time, both lines, prices and results.
- The exporter builds both from `spread_forward.select()` and writes the ledger from the whole archive, not the 7-day page window.

Tested: 30 unit tests in `tests/test_spread_forward.py`; the modified exporter run end to end on an isolated copy of the private data (855 ledger rows, 579 settled); the page loaded in a headless browser with that bundle, both tabs rendered, the record switch clicked, no script errors. The existing totals, parlay and rankings sections rendered as before and the full suite passes.

**Not tested:** phone-width layout; the page inside the published Artifact; a bundle written by the old exporter loaded into the new page beyond the code path that handles it; behaviour across a real tip (locking was tested with fixtures and by replay, not live).

## Remaining discrepancies and open items

- **Not deployed.** Until it is, the live hub's spread record keeps dropping results older than seven days and mislabels some first lines. On deployment the replayed ledger should be copied into place first so the December 9 results are kept.
- Live hub at 04:48 UTC December 16 showed 21–16 (first line) and 19–18 (last line) from 37 settled. The replay with the hub's own name matching gives 24–17 and 22–19 from 41: the same games plus the four the window dropped, with five first lines corrected, and games that finished later. With aliases it is 28–17 and 25–20 from 45.
- One feed game still has no schedule match after aliases, and one game-day lean has no FanDuel spread.
- The quote archive starts at 17:47 UTC on December 9. Nothing earlier can be graded.
- The collector stops when its host session ends, so some closes are older than they should be. None crossed the 30-minute flag this week, but it will happen.
- The alias table is hand-written from this week's misses and will need additions as new spellings appear; unmatched feed games should be printed by the exporter so they are noticed.
- Changed files for this part: new `src/spread_forward.py`, `tests/test_spread_forward.py`, `audit/forward_replay.py`, `audit/forward_distance.py`; modified in the worktree only: `src/export_hub.py`, `reports/cbb_hub/index.html`. `src/track_record.py` is unchanged (its old `spread_leans` is no longer called). The append-only prediction log was read, never written.

## Reproduce

All commands run from the audit worktree (`/home/user/BB_audit`, local branch `audit/spread-v1`, started from commit `1aa9d70cf115ba8ce3d0eebf67512882c3c0cd8d`). They read existing local files only and make no network calls.

```
python3 audit/reproduce_original.py     # rerun the original builder and study, compare with stored and published numbers
python3 src/build_spreads_v2.py         # corrected matching -> private corrected table
python3 audit/match_audit.py            # original matcher traced, compared with corrected, by season
python3 audit/backtest.py               # nine combinations on original and corrected data, with the decomposition
python3 audit/strict.py                 # strict walk-forward (about 11 minutes)
python3 audit/alpha_multi.py            # alpha audit and best-of-nine uncertainty
python3 audit/diagnosis.py              # 2025-26 diagnosis
python3 audit/distance.py               # opening line against closing line
python3 audit/forward_replay.py         # replay the private quote archive through the shared selection and ledger
python3 audit/forward_distance.py       # forward leans graded at lines from different hours before tip
python3 audit/write_reports.py          # these reports
python3 -m pytest tests -q              # 73 passed, 1 expected failure (the test that documents the original defect)
python3 frozen/spread_v1/check.py && python3 frozen/v1/check.py
```

Game-level audit trails are in ignored private storage, `data/raw/audit/` (start manifest with file hashes, original and corrected tables, match and quarantine tables, every scored frame, result files, the replayed ledger). Nothing in this report is game-level.
