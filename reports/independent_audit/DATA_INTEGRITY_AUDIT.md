# Data integrity audit

1,260,524 spread and total quotes from 515 feed games were checked. 1,246,190 are valid, 6,572 are held for review and 7,762 are invalid.

Code: `src/integrity/quotes.py`, rules version `quotes-1`. Original quotes are never changed. Every status carries its reason, file and row.

## How a quote is judged

| Status | Meaning |
|---|---|
| VALID | Usable. A line that only differs from other books stays valid and is flagged, because it may be real value. |
| QUARANTINED | Suspicious, not proven wrong. Not used for grading. |
| INVALID | Shown to be wrong, or not a pregame price. |

When the first quote after a prediction is not valid, the entry becomes the next valid one and the bet is marked `SUBSTITUTED_NEXT_VALID`. If there is none, the bet is ungradable at entry.

## What was found

| Status | Reason | Quotes |
|---|---|--:|
| INVALID | event not matched | 7,478 |
| INVALID | spread sign reversed | 3 |
| INVALID | wrong market period | 281 |
| QUARANTINED | extreme outlier | 2 |
| QUARANTINED | stale market | 6,348 |
| QUARANTINED | tip time conflict | 222 |

Flags that do not affect status: 8,582 market outliers, 5,876 quotes 30 to 60 minutes old at the book, 29 abnormal moves.

### Proven or likely wrong lines

| Feed game | Book | Market | Line | Other books | Status | Polls | First seen (UTC) |
|---|---|---|---|---|---|---|--:|
| prairie view a m at pepperdine | Pinnacle | total | 124.5 | 144.5 | QUARANTINED | 2 | 2026-12-10T02:24:00Z |
| louisiana at oral roberts | Pinnacle | total | 62.5 | 133.5 | INVALID | 8 | 2026-12-12T16:48:21Z |
| ul monroe at louisiana | Pinnacle | total | 71.5 | 134.5 | INVALID | 99 | 2026-12-16T16:48:32Z |
| ul monroe at louisiana | Pinnacle | total | 70.5 | 132.5 | INVALID | 13 | 2026-12-16T23:50:00Z |
| georgia tech at butler | FanDuel | spread | +9.5 | none up yet | INVALID | 1 | 2026-12-18T21:12:00Z |
| marshall at louisiana | Pinnacle | total | 65.5 | 132.5 | INVALID | 161 | 2026-12-19T02:30:01Z |
| george washington at utah state | FanDuel | spread | +9.5 | none up yet | INVALID | 2 | 2026-12-20T20:50:00Z |

- **Butler vs Georgia Tech (December 19) and George Washington vs Utah State (December 21).** FanDuel was the first book up, and its spread and moneyline both arrived with the teams reversed. The feed corrected itself within 6 and 14 minutes. Both games were at neutral sites. The live check now holds an opener whose sign clashes with Torvik's projection.
- **Pinnacle totals between 62.5 and 71.5** are almost certainly first-half totals filed as full-game totals: they sit at about half of every other book's number. All three games involve Louisiana. No graded bet used them, but they would distort a Pinnacle benchmark.

### Wrong game matching

The live code matches games by name similarity and accepted Alabama State at West Florida as Alabama at South Florida. It also missed Southeastern Louisiana at Hawaii, which dropped a winning bet. The new matcher needs exact team names or a listed alias. Four feed games stay unmatched, all involving West Florida, which the prediction log does not cover.

### DraftKings log from ESPN

5,337 pregame rows: 3 were seen after tip and 31 had a price missing. 16 of those prices were confirmed from a DraftKings quote for the same number in the PropLine archive within 10 minutes. The other 15 are treated as unpriced.

## Prediction runs

| Period | What happened | Root cause | Status |
|---|---|---|---|
| Nov 20-25 | Ratings stuck at November 17 | Torvik's archive returned an error page that was saved as if it were ratings and never fetched again | Fixed November 25 in the existing code |
| Nov 19, Nov 26 to Dec 1 | Ratings one day older than intended | The archive publishes a day late | Labeled; the morning copy used since December 9 avoids it |
| Dec 2-9 | Ratings stuck at November 29 | Torvik's archive stopped publishing after that date (HTTP 410) | Fixed December 9 by saving a morning copy |
| Dec 19-20 | No predictions, 115 known games not rescored | Most likely the prediction step failed in a fresh container because last season's Torvik files are now behind a captcha. The odds jobs ran at 10:24 UTC both days, and the December 21 fix describes this failure. No error log was kept. | Fixed December 21. The run also downloaded last season's files before saving that day's ratings, so one failed download lost the ratings too. Ratings are now saved first, and failures leave a row in `run_log.csv` |
| Dec 21 | Ratings from December 17 | No morning copy was saved on December 19 to 21, and the late run came after the 16:00 UTC cutoff for saving one | Labeled stale. From December 22 a late copy is allowed until the day's first tip, and a missed or stale run is retried every hour |

Stale runs are never hidden now. Each stored prediction carries `data_freshness` and the snapshot's age, a banner on every hub page says when signals use old ratings, and the hourly GitHub job fails once a day, which notifies the repository owner, when a run is missing or stale. A captcha or error page can no longer be saved as data. Coverage is reported apart from profit, on the hub's Data health page.

## Collection gaps

The odds collector runs only while its host session is awake. It is off for about 4.4 hours every morning (roughly 7:20 to 11:50 AM ET) and 4 to 6 hours overnight. Any test that needs a morning price cannot be run until it has an always-on host.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All counts, both sign flips, the matching error, run and freshness history. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | None. |
| **Exploratory** | None. |
| **Missing data** | Suspended markets and the away side's own spread were not stored before this audit; both are now logged. Sportsbook limits. |
| **Unresolved** | The December 19-20 cause is inferred from timing and the later fix. |
