# Closing-line value

**Both models beat the closing number, but not by enough to cover the vig.** Every closing market gives a negative value after price for both models. For the spread model's original record the range includes zero.

## Spread v1, original record

| Closing market | Bets | Coverage | Points gained | 95% range | Better / worse | Value after price | 95% range |
|---|--:|--:|--:|--:|--:|--:|--:|
| BetMGM | 102 | 97% | +0.59 | +0.22 to +0.93 | 47% / 25% | -0.7% | -3.2 to +1.6% |
| Consensus | 105 | 100% | +0.60 | +0.20 to +0.96 | 52% / 24% | -0.7% | -3.2 to +1.5% |
| DraftKings | 105 | 100% | +0.60 | +0.21 to +0.95 | 47% / 24% | -1.0% | -3.4 to +1.3% |
| FanDuel | 105 | 100% | +0.53 | +0.08 to +0.94 | 47% / 25% | -1.1% | -3.6 to +1.1% |
| Pinnacle | 105 | 100% | +0.52 | +0.17 to +0.87 | 58% / 30% | -0.6% | -3.1 to +1.7% |

## Spread v1, game-day record

| Closing market | Bets | Coverage | Points gained | 95% range | Better / worse | Value after price | 95% range |
|---|--:|--:|--:|--:|--:|--:|--:|
| BetMGM | 81 | 96% | +0.31 | +0.01 to +0.53 | 44% / 25% | -2.9% | -5.3 to -1.1% |
| Consensus | 84 | 100% | +0.30 | -0.03 to +0.52 | 48% / 24% | -3.0% | -5.5 to -1.3% |
| DraftKings | 84 | 100% | +0.31 | -0.03 to +0.53 | 49% / 27% | -3.2% | -5.5 to -1.6% |
| FanDuel | 84 | 100% | +0.24 | -0.12 to +0.47 | 39% / 21% | -3.5% | -5.8 to -1.9% |
| Pinnacle | 84 | 100% | +0.12 | -0.21 to +0.43 | 46% / 32% | -2.7% | -5.2 to -0.9% |

The game-day record is worse, and its range is below zero against every book. Later bets give up the early number.

## Totals v1, original record (DraftKings entry)

| Closing market | Bets | Coverage | Points gained | 95% range | Better / worse | Value after price | 95% range |
|---|--:|--:|--:|--:|--:|--:|--:|
| BetMGM | 64 | 27% | +0.39 | +0.00 to +0.69 | 50% / 30% | -2.4% | -3.9 to -1.2% |
| Consensus | 72 | 30% | +0.54 | +0.12 to +0.96 | 51% / 31% | -2.0% | -3.8 to -0.2% |
| DraftKings | 72 | 30% | +0.64 | +0.19 to +1.07 | 53% / 31% | -1.7% | -3.5 to +0.1% |
| DraftKings close (ESPN record) | 239 | 99% | +0.78 | +0.46 to +1.10 | 53% / 26% | -1.1% | -2.4 to +0.3% |
| FanDuel | 72 | 30% | +0.54 | +0.18 to +0.93 | 53% / 29% | -2.2% | -3.8 to -0.6% |
| Pinnacle | 71 | 29% | +0.51 | +0.10 to +0.89 | 54% / 34% | -1.8% | -3.8 to -0.1% |

Only the DraftKings close from ESPN's record covers the whole season. The others start on December 9.

## How value after price is worked out

1. Take the last verified two-way price before tip and remove the vig in proportion.
2. Move that chance from the closing number to the entry number, using how often past games landed in between.
3. Compare it with the price paid.

Step 2 uses 49,660 spreads and 49,634 totals, split by favorite or underdog (over or under) and by size of line. Learned on seasons through 2021-22 and tested on the four after, the average error is 0.58 percentage points for spreads and 0.21 for totals.

| What one point is worth | Win chance gained |
|---|--:|
| Spread, favorite, 0-3 | 3.3 points |
| Spread, favorite, 3.5-6.5 | 4.2 points |
| Spread, favorite, 7-10 | 4.0 points |
| Spread, favorite, 10.5-15 | 3.9 points |
| Spread, favorite, 15.5+ | 3.2 points |
| Spread, underdog, 0-3 | 4.0 points |
| Spread, underdog, 3.5-6.5 | 4.1 points |
| Spread, underdog, 7-10 | 3.9 points |
| Spread, underdog, 10.5-15 | 4.1 points |
| Spread, underdog, 15.5+ | 2.9 points |
| Total, over, under 135 | 2.5 points |
| Total, over, 135-145 | 2.3 points |
| Total, over, 145-155 | 2.3 points |
| Total, over, 155+ | 2.4 points |
| Total, under, under 135 | 2.4 points |
| Total, under, 135-145 | 2.4 points |
| Total, under, 145-155 | 2.2 points |
| Total, under, 155+ | 2.2 points |

**This explains why totals v1 beats the close and still does not profit.** A point on a total is worth about 2.3 percentage points, and break-even at -110 is 2.4 points above a coin flip. Gaining +1.05 points from open to close therefore only gets a totals bettor to about even, which is what the record shows.

## Definitions

- **Closing quote:** the last verified quote before tip. The median is 2 minutes before.
- **Consensus:** the median line and median no-vig chance of the books with a verified quote in the last hour, when there are at least two.
- **Pinnacle** is the sharpest market available. Circa is not in any source this project has.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All tables. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | Ranges, and the value-after-price method, which assumes the close is right on average. |
| **Exploratory** | None. |
| **Missing data** | Circa; closing prices at other books before December 9; limits. |
| **Unresolved** | Whether spread v1's value is slightly above or slightly below zero. |
