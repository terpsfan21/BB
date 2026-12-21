# Execution timing

**The profit so far depends on early numbers, not on being fast.** The spread record is about the same 15 minutes after a line appears as it is immediately. By the last line before tip, most of the return is gone.

## Historical simulation: not possible

No past season has time-stamped lines for these games. Openers in the archive carry no time, no limit and often no book name, so no 72-hour to one-hour simulation was built from them.

## How early are the bets?

- The median spread prediction is logged 105 hours before tip, and 73% are logged 72 hours or more ahead.
- **The bets are not placed that early.** FanDuel's first line shows up a median of 23 hours before tip (middle 80%: 6 to 30).
- The mismatch with the backtest is in the inputs. The original record can use statistics three or four days old, where the backtest used the day before.

## Betting at a fixed time before tip (since December 9)

Each row uses the latest prediction and the first verified quote within 30 minutes of that time.

### Spread v1 at FanDuel

| Time | Games | With a prediction | Bets | With a quote | W-L | Return | Points vs close | Value vs close |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| 72 h | 435 | 319 | 77 | 0 | — | — | — | — |
| 48 h | 435 | 384 | 100 | 1 | — | — | — | — |
| 24 h | 435 | 399 | 101 | 50 | 28-22 | +6.5% | +0.60 | -1.3% |
| 6 h | 435 | 400 | 103 | 67 | 34-33 | -3.3% | +0.22 | -3.5% |
| 1 h | 435 | 435 | 113 | 101 | 54-47 | +1.8% | +0.15 | -3.6% |
| game-day 11:00 ET | 434 | 399 | 103 | 0 | — | — | — | — |

### Totals v1 at DraftKings

| Time | Games | With a prediction | Bets | With a quote | W-L | Return | Points vs close | Value vs close |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| 72 h | 435 | 406 | 63 | 0 | — | — | — | — |
| 48 h | 435 | 420 | 66 | 2 | — | — | — | — |
| 24 h | 435 | 435 | 72 | 31 | 11-20 | -32.2% | +0.97 | -0.4% |
| 6 h | 435 | 435 | 72 | 43 | 21-22 | -6.6% | +0.53 | -2.1% |
| 1 h | 435 | 435 | 72 | 66 | 31-35 | -9.9% | +0.15 | -3.6% |
| game-day 11:00 ET | 434 | 434 | 72 | 0 | — | — | — | — |

No line is posted 72 hours out, and almost none at 48. Results are left blank when fewer than 10 bets had a quote. There are no game-day morning quotes because the collector is off then.

## Delay after the first verified line

| Spread v1, original record | Graded | No quote then | W-L | Return | 95% range |
|---|--:|--:|--:|--:|--:|
| Immediately | 105 | 0 | 62-43 | +12.7% | -4.7 to +26.2% |
| 5 minutes | 104 | 1 | 61-43 | +12.0% | -5.4 to +25.8% |
| 15 minutes | 104 | 1 | 61-43 | +12.0% | -5.1 to +25.3% |
| 30 minutes | 89 | 16 | 50-39 | +7.3% | -9.0 to +19.9% |
| 60 minutes | 92 | 13 | 58-34 | +20.5% | +0.9 to +39.3% |
| Last line before tip | 105 | 0 | 57-48 | +3.4% | -13.0 to +16.2% |

The 30- and 60-minute rows leave out bets whose quote fell in a collection gap, so they cover a different set of games. Their differences from the first rows are noise.

| Quote survival, spread v1 | Observed | Same line and price | Same line | Line got worse | Line got better |
|---|--:|--:|--:|--:|--:|
| 5 min | 119 of 121 | 89.9% | 95.8% | 3.4% | 0.8% |
| 15 min | 119 of 121 | 85.7% | 94.1% | 5.0% | 0.8% |
| 30 min | 104 of 121 | 74.0% | 88.5% | 9.6% | 1.9% |
| 60 min | 106 of 121 | 75.5% | 89.6% | 7.5% | 2.8% |

A quote that stays up is not proof that a useful stake would have been taken. No limits are recorded.

## Collection from now on

The archive already polls four books every two minutes while its host is awake. `src/integrity/records.py` computes the fixed-delay entries on every hub refresh, and suspended markets and mismatched opposing spreads are now logged. The remaining need is an always-on host for the collector.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All live tables. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | Return ranges. |
| **Exploratory** | Differences between delay rows and time rows. |
| **Missing data** | Historical time stamps; morning and overnight quotes; limits. |
| **Unresolved** | Whether early lines can be bet at a useful size. |
