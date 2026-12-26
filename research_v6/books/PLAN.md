# Plan: book disagreement and how long opening numbers last

Written 2026-12-26 before any result of this study was computed. Research only, zero stake.

**Already seen when this was written.** The published V3, V4 and V5 reports, including `live_path.csv` (11% of DraftKings
numbers changed after 10 minutes, 40% after 2 hours), `peers.csv` (peer gaps correlate .45 and .53 with DraftKings moves in
2024 and 2026) and `live_nature.csv` (DraftKings listed as first in 99.5% of games). For this study only file schemas, row
counts, poll times and collection gaps were looked at. All historical rows and the December archive up to December 22 were
inspected by earlier work, so nothing here is an untouched test.

## Blind rule

Read only daily files dated 2026-12-09 to 2026-12-24, named one by one, never by wildcard. Drop quotes and polls received at or
after 2026-12-24T12:22:00Z, and drop a game completely if any shown tip is later than that. Asserted at load and tested. No
V3, V4 or V5 forecast for season 2027 is loaded anywhere.

## Definitions (live archive)

- Game: same two teams and same Eastern tip date, so a relisted provider event is not a new opener.
- Opener: the first total a book shows. **Exact launch**: the previous poll was 105 to 135 s earlier, showed no total for that
  book and game, and the book was not out. A book is out in a poll when it shows no totals although its last non-empty board had
  games still to tip. Other openers have an unknown age and are left out of time-since-launch figures, but counted.
- Loss events: (a) the total differs, (b) total or over price differs, (c) total or under price differs, (d) anything differs.
- **Kaplan-Meier (primary)**: time runs from the launch poll in two-minute steps. A loss is dated to the poll that first shows
  it. A game is censored at its last poll before the first gap over 135 s, book outage, missing quote for this game, or tip.
  Collection gaps follow the collector's clock, not the market, but they do depend on the time of day.
- **Turnbull (check)**: interval-censored estimate that also uses the first poll after a gap. A number that changed inside a gap
  was lost somewhere in it. A number that is unchanged after the gap counts as having survived it.
- Sensitivities: a missing quote counts as a loss; quotes with a provider time over 180 s old are treated as not observed.
- Policy retention: total and side price unchanged at the first poll at least 120 s later, no gap over 135 s.
- Close: last quote within 5 minutes before tip. Share of the move done by h: sum of (move at h x sign of final move) over sum
  of |final move|, on games with a poll between h and h + 135 s. No carrying forward across gaps.
- Horizons 2, 4, 10, 30, 60, 120, 240 minutes.

## Questions and pre-chosen tests

Strata are compared at **60 minutes only** (survival of the number).

1. Speed. Strata: launch time in Eastern six-hour blocks; opening juice (no-vig over probability minus one half): equal, up to
   0.8 points of probability, more; another polled book already open or not; |DraftKings minus median open peer| 0-0.5, 1, 1.5+.
   T1 the two largest time blocks. T2 most uneven against equal juice. T3 peer open against none. T4 gap 1.5+ against 0-0.5.
2. Order. For each pair: one book certainly first, same poll, or unknown (both appear in the first poll after a gap).
   T5 slope of the DraftKings open-to-close move on (earlier book's current number minus DraftKings opener). T6 among later
   openers whose earlier book had already moved, is the opener closer to the earlier book's current than to its opening number?
3. Historical disagreement. Walk-forward, Monday refit, 7-day embargo, same shrinkage as V4 (300 pseudo-games):
   move ~ base + b x gap. DraftKings 2024: median of all other archive books (main), ESPN BET alone, MGM alone.
   DraftKings 2026: Bovada (main). Bases V4 (main) and V3. T7-T14: MAE gain of base plus gap over base.
   Leak check on the live archive: the same slope with every peer opener whatever its clock, against only peers that were open
   when DraftKings opened, and against the DraftKings move left after the peer opened.
4. Opening juice. DraftKings 2024 and 2026, ESPN BET 2024 and 2025 for reference, DraftKings December 2026 from the market
   alone. T15-T17 slope of the move on the shift the price already implies (17-point SD), tested against 1, DraftKings 2024,
   2026 and December 2026. T18-T21 MAE gain of V4 plus juice over V4. T22-T23 return at the archived price of picks of one
   point or more, V4 plus juice minus V4, DraftKings 2024 and 2026.
5. Decision. A V6 candidate is justified only if its input is available at the DraftKings opener in at least 20% of live
   openers, its MAE gain over V4 passes Holm in both DraftKings seasons (or, if the archive cannot date the input, the clocked
   December data support it), and neither return nor price-adjusted closing value at one point gets worse. Otherwise the answer
   is no.

## Statistics

Live results resample whole launch days (about 14 blocks, so intervals are rough and probably too narrow). Historical results
resample whole weeks (about 20 per season). 4,000 draws, fixed seeds. P-values are two-sided t tests on block totals with blocks
minus one degrees of freedom. Holm correction over T1-T23. Every variant is counted. Cells under 5 games are blanked.

## Later additions

Written after the first survival and order tables existed. None of them changes a planned test.

- Survival of the "not yet moved toward the final number" state. This uses the close, so it is a description, not a rule.
- Direction of the first change against the opening juice, the open peers and the final number.
- Horizons of 8, 12 and 20 hours for the share of the move, and the same table with the last quote carried over gaps, to check
  `research_v5/investigate/results/live_path.csv`.
- Peer openers more than 8 points from DraftKings are left out of the leak table (one FanDuel listing was 29 points off for two
  polls). This is the existing `board_dispersion` rule. The leak table shows open peers by their opening number and, separately,
  by their number at the DraftKings opener, and it lists each peer.
- The gain over V4 refitted without the extra term, because refitting alone costs accuracy in 2024.
- Intervals need at least 6 blocks.
- No book outage was found, so that censoring rule never applied. No V3 or V4 persistence table exists in `work3/speed`.
