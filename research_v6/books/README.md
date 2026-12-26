# Other books' numbers and how fast openers disappear

**Verdict.** No V6 candidate.

- **Speed is not the bottleneck.** A new DraftKings total usually survives about two hours, and 95% keep both number and side price through the registered two-minute check. After one hour only 7% of the eventual move has happened.
- **Other books' openers look powerful in the season archive, but that power cannot be used.** The archive has no clocks. In the clocked December data most of the apparent signal came from books that opened *after* DraftKings had already moved.
- **What a live user could really see is weaker and not proven.** DraftKings may drift toward a book that was open first, by about half the gap, but the interval includes zero.
- **Opening juice predicts moves on DraftKings, and the price already charges for them.** It adds nothing to V4.

Zero stake. All rows were inspected by earlier research. Live figures use two-minute polls from December 9 to 23, 2026 (Eastern dates): 570 games, 14 launch days, so their intervals are rough. Brackets are 95% intervals from resampling whole days (live) or weeks (archive). Quotes and games after the blind moment are dropped at load (the poll log is one file, so its later timestamps are dropped too), and no V3, V4 or V5 forecast was scored on this season.

## 1. How long a DraftKings opener lasts

434 of 570 openers have a known launch time (a poll two minutes earlier did not show them). Of the rest, 37 were listed before the archive began and 99 appeared after a gap or an irregular poll. Share still showing the original terms:

| Minutes after launch | Total | Total and over price | Total and under price | Share of the final move done |
|---:|---|---|---|---|
| 2 | 97% [96, 99] | 96% [94, 99] | 96% [94, 98] | 1% [0, 1] |
| 4 | 96% [94, 98] | 94% [91, 97] | 94% [91, 97] | 1% [0, 2] |
| 10 | 90% [87, 94] | 85% [81, 90] | 85% [81, 89] | 2% [1, 3] |
| 30 | 76% [72, 80] | 68% [64, 71] | 68% [64, 71] | 4% [2, 7] |
| 60 | 64% [59, 70] | 53% [49, 58] | 53% [49, 58] | 7% [4, 11] |
| 120 | 49% [43, 54] | 37% [32, 41] | 37% [32, 41] | 14% [11, 18] |
| 240 | 36% [25, 46] | 25% [13, 35] | 25% [13, 35] | 22% [12, 32] |

At 12 hours 44% [33, 65] of the move is done and at 20 hours 66% [58, 75]. Openers appear a median 25 hours before tip. Only 12 games are still followed at 240 minutes.

**Registered retention rule:** the total and side price survive in 95.4% [92.7, 98.2] of launches for the over and 95.1% [92.5, 98.0] for the under.

**How gaps are handled.** Kaplan-Meier. A game leaves the sample at its last poll before a gap over 135 seconds, a missing quote or tip. No full book outage occurred. An interval-censored estimate that also uses the first poll after each gap agrees within 3 points (52% at 120 minutes, 35% [31, 41] at 240).

What shortens the life of the total, at 60 minutes:

| Group | Still original | Difference |
|---|---|---|
| Uneven opening juice (over 0.8 points of probability) against equal | 56% against 71% | **−15 points [−22, −8], Holm p .017** |
| 1.5+ points from open books against 0-0.5 (24 games) | 33% against 71% | −39 points [−64, −13], Holm p .19 |
| Another book already open against none | 63% against 68% | −5 points [−16, 5] |
| Launched 12-18 Eastern against 18-24 | 62% against 71% | −10 points [−27, 9] |

The first change goes toward the dearer side 66% [61, 73] of the time and toward the open books 70% [60, 78]. Among games whose total did move, 76% [69, 81] had not yet moved toward the final number after an hour. That last figure uses hindsight.

## 2. Who posts first

| Book | Opens first of the four | Opens before DraftKings | Already open when DraftKings opens |
|---|---|---|---|
| FanDuel | 56% [41, 69] | 55% [40, 69] | 59% [44, 72] |
| DraftKings | 29% [17, 43] | | |
| BetMGM | 15% [5, 26] | 17% [6, 29] | 13% [3, 25] |
| Pinnacle | 0.3% | 1% | 1% |
| Any of the three | | | **71% [55, 84]** |

- FanDuel leads DraftKings by a median 50 minutes when it is first and trails by 56 minutes when it is not. BetMGM follows DraftKings by about 1.5 hours and Pinnacle by about 5.
- **Later books copy the current number, not the opener.** When the earlier book had moved, the later opener was 0.4 points from its current number and 1.3 from its opening number (difference 0.91 [0.78, 1.06]). BetMGM matched DraftKings' current number exactly in 91% of 88 such games.
- **DraftKings toward an earlier book:** 0.49 points per point of gap [−0.04, 0.84], Holm p .53. It moved the right way in 58% [45, 67] of 100 games.

## 3. Disagreement in the season archive

Adding the peer gap to V4, refitted each Monday on games at least seven days old:

| DraftKings | Peer | Correlation with the move | MAE gain over V4 | Return at 1 point, V4 → with gap |
|---|---|---:|---|---|
| 2024 | Median of the other books | .45 | 0.051 [0.026, 0.081] | 4.6% → 2.0% |
| 2024 | MGM | .52 | 0.105 [0.073, 0.140] | 4.6% → 2.2% |
| 2024 | ESPN BET | .27 | −0.001 [−0.023, 0.021] | 4.5% → 0.6% |
| 2026 | Bovada | .53 | 0.112 [0.072, 0.161] | 5.3% → 5.4% |

**These gains are not evidence of a usable signal.** December shows why:

| DraftKings move to the close, December 2026 | Games | Correlation | Slope |
|---|---:|---:|---|
| On every peer opener, ignoring clocks (what the archive sees) | 383 | .55 | 1.22 [1.09, 1.36] |
| On books open by the DraftKings opener, current number (what a live user sees) | 265 | .16 | 0.49 [−0.04, 0.84] |
| Games where no other book was open yet | 118 | .65 | 1.17 [0.96, 1.34] |

When a peer opened later, its distance from the DraftKings *opener* mostly measured the move that had already happened (correlation .92).

**Can be concluded:** archive peer openers are strongly related to the DraftKings move, and a source without clocks shows the same strength even when nothing was knowable in advance. **Cannot be concluded:** whether any archive gap was visible at the DraftKings opener, which book was first in 2024 or 2026, or how much of the V4 gain is real. December order may not match earlier seasons. Bovada and ESPN BET are not in the live feed.

## 4. Opening juice

Implied shift is the move the price already pays for (17-point score spread). A slope of 1 means fairly charged.

| Set | Unequal prices | Moves toward the dearer side | Slope per implied point | Return betting that side | MAE gain over V4 |
|---|---:|---|---|---|---|
| DraftKings 2024 | 21% | 58% [55, 62] | 0.59 [0.28, 0.86] | −2.7% [−8.4, 1.8] | −0.024 [−0.036, −0.014] |
| DraftKings 2026 | 64% | 58% [56, 61] | 1.07 [0.79, 1.34] | −5.1% [−8.6, −1.4] | 0.008 [−0.020, 0.032] |
| DraftKings December 2026 | 76% | 59% [49, 66] | 1.61 [0.66, 2.24] | not computed | not computed |
| ESPN BET 2024 | 61% | 63% [61, 64] | 1.02 [0.96, 1.06] | −0.3% [−3.5, 3.4] | 0.026 [0.010, 0.043] |
| ESPN BET 2025 | 62% | 64% [63, 66] | 0.94 [0.88, 1.00] | −1.6% [−4.3, 0.9] | 0.007 [−0.012, 0.029] |

This confirms the earlier ESPN BET finding on DraftKings. Judged by the closing price, betting the dearer side is worth −4.4% to −4.9%, the bookmaker's margin. Adding juice to V4 changed the return at one point by −2.7 [−7.5, 1.5] and −1.5 [−3.3, 0.7] points. In 2024 the loss comes from refitting. Juice itself added nothing.

## 5. Is a V6 candidate justified? No

The rule was written before the results: available in 20% of live openers, better than V4 after Holm in both DraftKings seasons (or supported by clocked December data), and no loss of return.

- **Undated peer gap:** fails, because its timing cannot be shown.
- **Gap to books already open:** available in 71% of openers, but only 32% of openers have a gap of one point or more and the December slope does not pass (Holm p .53). It explains about 2.5% of move variance.
- **Opening juice:** always available, adds nothing after V4.

No new collection is needed. The raw polls already hold the current number of every open book at each DraftKings opener. After the April release, one test is worth making: does that gap explain the DraftKings move once V4 is accounted for? With 2,000 such games a slope of about 0.23 would be detectable, against 0.63 now.

## Problems found in earlier work

- `research_v5/investigate/results/live_nature.csv` says DraftKings was "first seen before the three other polled books" in 99.5% of games. **That label is wrong.** The column (`before_all` in `research_v3/speed.py`) says the *basketball forecast* existed before the first quote anywhere. DraftKings was first in 29%. No model or registered rule uses it.
- `live_path.csv` carries the last quote across collection gaps. The effect is small in the first four hours and unclear later: at 12 hours it lists 32% of the move as done, against 44% [33, 65] on the 103 games actually polled then.
- FanDuel once listed a total 29 points off for two polls. Any live peer feature would need the existing 8-point sanity check.

## Limits

- 23 planned tests, Holm-corrected, and 109 variants computed. Intervals from 14 days are probably too narrow.
- Collection ran about 05:23-07:22 and 11:48-00:48 Eastern, with holes. Few openers seem to be missed overnight: only 5 were first seen between midnight and noon, all at a restart.
- "First" means first in this one feed, among four books, to two minutes. Pinnacle's feed is slow.
- A displayed number is not a filled bet. Bet limits are unknown.
- Not tested: V3 or V4 on this season, persistence of V3/V4-qualified picks (no such table exists in `work3/speed`), openers of books other than the four, and spreads or moneylines.

## Rebuild

From the repository root, about 20 seconds on one core:

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m research_v6.books.run
.venv/bin/python -m pytest -q research_v6/books
```

Needs `work3/`, `work4/`, `data/processed/` and the private quote archive (`feed.RAW`). Tables are in `results/`, all tests in `results/tests.csv`, and the plan with its later additions in `PLAN.md`. Per-game rows stay in `work6/books/`.
