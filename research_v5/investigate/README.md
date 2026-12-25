# Why DraftKings direction rose from 62-63% to 74-76%

**Verdict.** No leak, matching error or directional bias was found. The forecasts carry real game-level information about where the closing total goes. The *rise*, however, is not better basketball knowledge. V3's correlation with the final score relative to the opener did not change (.098 in 2024, .093 in 2026). What changed is that the closing move absorbed about 95% of V3's signal in 2026 [76, 123] against 48% in 2024 [36, 67]. About 40% of the rise is move size, and most of that is half-point moves that 2026's all-half-point grid cannot record. Nothing here identifies why DraftKings moved this way, and December 2026 live data already shows a much weaker relationship. Do not plan on 74-76% for season 2027.

Accuracy is on changed lines unless stated. Brackets are 95% week-block bootstrap intervals (4,000 draws). Seasons are ending years. All rows are previously inspected development data.

## Explanations tested

| # | Explanation | Status | Deciding number (DraftKings 2024 → 2026) |
|---|---|---|---|
| 1 | Opener methodology | **Confirmed change, cause unresolved** | Half-point openers 57% → 100%; equal juice 79% → 36%. Not a placeholder: correlation with a market-free forecast .936 → .957, and same-day clumping equals the close's. No archive timestamps exist. |
| 2 | Market-wide direction bias | **Ruled out** | Season-majority rule 49.0% → 52.7%. Balanced accuracy equals raw accuracy. Day-level drift is 7% → 2% of move variance. |
| 3 | Half-point grid | **Confirmed, partial** | 17% of 2024 moves were 0.5 points and near coin-flips (52%). Dropping them lifts 2024 V3 from 61.9% to 64.3%. |
| 4 | Provider fields | **No swap or duplication found; definition unresolved** | 0 duplicates, 2 swapped pairs in 4,071. A second provider's labels give V3 73.1% in 2026. Opener = closer 12.7% → 17.2%. ESPN carried ESPN BET until Nov 30 and DraftKings from Nov 24, 2025. |
| 5 | Rating vintage | **Ruled out as far as the data allow** | 2026 rating changes track the previous game (.636), not the game being forecast (−.011). With ratings 14 days old the gap is still 58.7% → 70.2%. Receipt times cannot be proven. |
| 6 | Bigger moves | **Confirmed, partial** | 4.8 of 12.5 points for V3 [3.2, 6.3], 5.4 of 12.6 for V4 [3.8, 6.9]. |
| 7 | Selection | **Ruled out** | Coverage mix explains 0.6 points [−0.7, 4.2]. 2024 from Nov 24 on is still 62.6%. |
| 8 | Wrong games | **Ruled out** | Without the 20 and 26 moves over 8 points: 61.7% → 74.3%. One 2026 opener is 15+ points from the projection; mismatches would produce 25%. |
| 9 | Leakage | **None found** | V3 against final minus close: r .051 → .005. A deliberately leaky control scores .43 → .45. Shuffling labels within days gives 51.7%. Corrupting later data changed no forecast in the weeks and dates tested. |
| 10 | Unstable team terms | **Stable but small** | V4 minus V3 is +1.5 [−0.1, 3.1] and +1.6 [0.5, 2.7] points. 97% of teams are above 50% for V3 in 2026. |

## Decomposition of the rise (points)

| | Move size | of which half-point moves | Direction mix | Coverage | Remaining alignment | Total |
|---|---:|---:|---:|---:|---:|---:|
| V3 | 4.8 | 3.4 | 0.3 | 0.6 | 6.8 [3.0, 9.6] | 12.5 |
| V4 | 5.4 | 4.0 | 0.1 | 0.7 | 6.4 [2.8, 9.0] | 12.6 |

Move size is measured after the fact and partly reflects the same alignment, so its share is an upper bound for a mechanical effect. Matching V4 on move *and* forecast size explains 8.5 points, but V4's forecasts grew because it learned the 2026 slope (average 1.48). That is also why its signals rose from 1,138 to 1,815.

**The rise is partly DraftKings-specific.** On the same 3,884 games in 2026, V3 scores 67.6% on Bovada's opener and 74.7% on DraftKings', a 7.2-point difference [5.2, 9.1]. Ten other books in 2024 range from 58.6% to 62.2%. Bovada is not in the 2024 archive, so the split between book and season is approximate. The earlier mixed-source seasons (2017-21) run 63.6-67.0%, which makes DraftKings 2026 the outlier.

## Against non-basketball baselines (same games)

`persist` uses the opening number, juice, in-season drift and team drift, with no basketball data and a 7-day embargo. It is the most accurate baseline in both DraftKings seasons.

| DraftKings | 2024 accuracy | 2024 MAE | 2024 ROI | 2026 accuracy | 2026 MAE | 2026 ROI |
|---|---:|---:|---:|---:|---:|---:|
| Unchanged line | | 1.789 | | | 2.019 | |
| Always up | 49.5% | 1.858 | −2.2% | 52.9% | 2.081 | −5.8% |
| Majority this season | 49.0% | 1.863 | −6.1% | 52.7% | 2.082 | −6.0% |
| Opener and juice, earlier seasons | 52.4% | 1.807 | −4.4% | 58.5% | 1.995 | −4.1% |
| Market-free gap | 54.7% | 1.807 | −4.6% | 59.2% | 1.991 | −2.9% |
| `persist` | 56.0% | 1.789 | −3.5% | 64.9% | 1.902 | −3.8% |
| V3 | 61.9% | 1.733 | −0.5% | 74.4% | 1.760 | +0.3% |
| V4 | 63.3% | 1.697 | +0.4% | 75.9% | 1.637 | +0.4% |
| Mean of V3 and V4 | 63.2% | 1.706 | 0.0% | 75.2% | 1.683 | +0.4% |

- **Most of the rise also appears without basketball data.** `persist` gained 8.9 points. V3's lead over it went from 5.9 [3.2, 8.7] to 9.5 [7.0, 12.2], and V4's from 7.3 to 11.1.
- **The rest is real and game-level.** V3's within-day rank correlation, which cancels any daily drift, is .30 → .55. After removing `persist` it is .25 [.19, .31] → .45 [.42, .49]. Accuracy after demeaning by week is 61.8% → 73.1%. V3's log-loss gain over `persist` is .027 → .086.
- **ESPN BET is much weaker.** In 2025 V3 leads `persist` by 1.2 points [−0.5, 2.8] with no MAE gain.
- **Direction is not value.** `persist` calls of one point or more in 2026 are right 85% of the time and still return −3.3% [−15, 8]. V3 at one point returns 7.0% → 9.5% and V4 4.6% → 6.3%, with heavily overlapping intervals.

## What this means for paper trading in 2027

1. **The opener is real now.** The first live DraftKings total equals ESPN's `open` field in 92% of 436 games (97% when polls bracket the launch), a median 24 hours before tip. This was only checked for 2027.
2. **It is not fleeting.** Ten minutes after launch 11% of lines have changed, after two hours 40%. Only 12% of the eventual movement is done after two hours.
3. **The signal looks weaker.** The market-free gap correlates .08 with ESPN open-to-close movement on December 9-22, 2026, against .29 in the same 2026 window and a minimum of .12 across all 14-day DraftKings 2026 windows. Such lows did occur in 2024 (23% of windows). This is two weeks and a simpler projection; V3 and V4 were not scored live.
4. **Monitor alignment, not accuracy alone.** Track the slope of actual on predicted movement, the lead over `persist`, and the share of 0.5-point moves. Judge results on price and MAE.
5. **Juice formats changed again.** Live prices take 13 distinct values against 5 in the same 2026 window, so do not carry juice coefficients over.

## Caveats

- V4 breaks ties at its 1,100-game cap by an unstable sort. A stable order moves accuracy by at most 0.25 points and 2024 DraftKings signals from 1,138 to 1,129.
- DraftKings 2026 has 20 weeks and ESPN BET 2026 only four, so those intervals are rough. Peer openers have no clocks.
- Tempo ratings do correlate slightly with the game being forecast (.065 in 2026). They correlate about as much with the game after it (.043), at a similar size every season since 2021, which fits slow rating updates rather than a leak.
- `persist` learns team drift from market moves, which may itself reflect basketball. The baseline is therefore demanding.
- `persist` has no juice history before 2024, which slightly handicaps it that season.

## Reproduce

From the repository root, with `work3/`, `work4/` and `data/` in place (about two minutes):

```bash
python -m research_v5.investigate.run
python -m pytest -q research_v5/investigate
```

The run stops if the published accuracies, the 886 and 1,815 signals, or V4 itself (tolerance 1e-9) fail to reproduce. Per-game files stay in `work5/investigate/`. Tables in `results/` are aggregates. `registry_rows.csv` is ready to append.
