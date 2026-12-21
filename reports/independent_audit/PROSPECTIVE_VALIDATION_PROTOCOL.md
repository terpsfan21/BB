# Prospective validation protocol

Version 1, written December 21, 2026. **It was written after the first live results were seen** (105 spread bets and 239 totals bets), so those results are not part of the test.

## Cohort

- **Included:** games whose earliest prediction is logged at or after **05:00 UTC on December 22, 2026** (midnight ET).
- **Excluded:** everything earlier. It stays on the hub as history and is never pooled with this cohort.
- Nothing about either frozen model, its inputs, threshold or selection rule may change. Any change starts a new version and a new cohort.

## Which bet counts

One bet per game per model: the original record (the earliest eligible prediction), if its signal meets the frozen threshold.

- **Price:** the first verified quote after the prediction, at FanDuel for spreads and DraftKings for totals. One unit per bet.
- **First quote invalid or held:** use the next verified quote and mark the bet.
- **No verified quote:** counted as unbet, reported, never priced.
- **Same-day reruns:** when the morning run is missing or used stale ratings, the run is repeated with fresh ones and both are kept. The original record is still the earliest.
- **Later runs:** a bet stands if the signal later flips, weakens or disappears. The change is recorded.
- **Stale ratings:** the bet still counts, carries its label, and is also reported separately.
- **Missed runs:** reported as coverage, not as results.

## Outcomes

1. **Primary:** flat-stake return at verified entry prices.
2. **Deciding secondary:** value after price against the close, at Pinnacle for spreads and DraftKings for totals. The method is fixed in `src/integrity/clv.py`.
3. **Also reported:** results at the close, calibration slope, share of games predicted, share of bets with a quote, maximum drawdown, and accepted bets if any are documented.

## Why the record alone cannot decide this soon

| True win rate | Return at spread prices | Bets for 80% power | Bets for 90% power |
|---|--:|--:|--:|
| 53.0% | +0.9% | 85,332 | 114,235 |
| 53.6% | +2.1% | 17,446 | 23,356 |
| 54.0% | +2.8% | 9,353 | 12,520 |
| 55.0% | +4.8% | 3,348 | 4,482 |
| 56.0% | +6.7% | 1,699 | 2,274 |
| 57.0% | +8.6% | 1,022 | 1,368 |

The spread model makes about 768 bets a season. Value after price varies far less than results: about 831 spread bets or 729 totals bets can detect a true value of 1%.

## Checkpoints and stopping

Success may be declared only if the z-score of the primary outcome passes the boundary at a checkpoint. Error is held to 2.5% one-sided per model, 5% across both, with O'Brien-Fleming-type spending.

| Bets | z needed | Return needed |
|---|--:|--:|
| 250 | 7.94 | +49.6% |
| 500 | 7.68 | +33.9% |
| 1,000 | 5.37 | +16.7% |
| 2,000 | 3.69 | +8.2% |
| 6,000 | 1.96 | +2.5% |

- **6,000 bets is the formal sample size.** It has about 96% power for a true 55% win rate and 61% for 54%.
- The first two checkpoints cannot declare success. They are for coverage, data health and harm.
- **Case for small real stakes:** at the 1,000, 2,000 or 6,000 checkpoint, value after price has a 95% range entirely above zero and the return is not below -5%.
- **Drop a model:** at the 500 checkpoint or later, the 95% range of value after price is entirely below zero.
- The last two rules look at a 95% range several times, so their error rate is somewhat above 2.5% per side. They guide staking and never count as proof of profit.
- Between checkpoints the hub shows running numbers. They decide nothing.

## Uncertainty

- Ranges resample whole game dates, 10,000 draws.
- In past bets, clustering by date, team or conference changed the variance by a factor of 0.97 to 1.07. Sample sizes above use 1.07.
- The original and game-day records share most games. They are never added together or treated as two confirmations.
- 2026-27 results may not be used to choose inputs, thresholds or filters for either model.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Prices, clustering factors, bets per season. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | Power and boundaries, by simulation. |
| **Exploratory** | None. |
| **Missing data** | Limits. |
| **Unresolved** | None. This document fixes rules, not results. |
