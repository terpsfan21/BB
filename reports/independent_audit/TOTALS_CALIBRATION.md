# Totals v1 calibration

**This season the signal predicts where the total will move, and nothing after that.** Across 1,318 scored games, the slope of the closing miss on the signal is -0.29 (95% range -1.12 to +0.55). In past seasons it was 0.67, and the gap is larger than chance usually gives (p = 0.02).

| Relationship | Games | Intercept | Slope | 95% range | Pearson | Spearman |
|---|--:|--:|--:|--:|--:|--:|
| Close minus open on signal | 1,318 | -0.04 | +0.53 | +0.37 to +0.69 | +0.222 | +0.223 |
| Result minus close on signal | 1,318 | +0.45 | -0.29 | -1.12 to +0.55 | -0.019 | -0.027 |
| Result minus close on signal, 6+ games played | 968 | +0.15 | -0.55 | -1.59 to +0.49 | -0.035 | -0.042 |
| Result minus close on signal, Dec 1-8 | 359 | -1.53 | -0.35 | -2.59 to +1.89 | -0.024 | -0.002 |
| Result minus close on signal, Dec 9-20 | 438 | +0.91 | -0.83 | -2.06 to +0.39 | -0.053 | -0.063 |
| Result minus close on signal, Nov 19-30 | 521 | +1.48 | +0.24 | -1.12 to +1.61 | +0.016 | -0.007 |
| Result minus close on signal, game-day record | 1,189 | +0.63 | -0.39 | -1.35 to +0.58 | -0.025 | -0.033 |
| Result minus close on signal, under 6 games played | 350 | +1.45 | +0.48 | -1.06 to +2.02 | +0.033 | +0.023 |
| Result minus open on line move | 1,318 | +0.50 | +1.02 | +0.74 to +1.30 | +0.157 | +0.152 |
| Result minus open on signal | 1,318 | +0.41 | +0.24 | -0.62 to +1.10 | +0.016 | +0.009 |

## By size of signal

| Average signal | Games | Line move, open to close | Final minus open | Final minus close | Standard error | Over the close |
|---|--:|--:|--:|--:|--:|--:|
| -2.34 | 53 | -0.89 | -1.71 | -0.82 | 1.99 | 49.1% |
| -1.73 | 90 | -1.27 | -1.32 | -0.06 | 1.69 | 45.6% |
| -1.22 | 163 | -0.74 | +1.85 | +2.59 | 1.36 | 54.6% |
| -0.72 | 213 | -0.54 | +0.42 | +0.96 | 1.10 | 53.1% |
| -0.24 | 226 | -0.14 | +0.03 | +0.17 | 1.04 | 49.6% |
| +0.23 | 206 | +0.28 | +0.36 | +0.08 | 1.22 | 51.0% |
| +0.73 | 172 | +0.37 | +0.92 | +0.55 | 1.32 | 52.9% |
| +1.24 | 98 | +0.60 | +0.45 | -0.15 | 2.00 | 52.0% |
| +1.71 | 60 | +0.85 | +0.78 | -0.07 | 2.35 | 41.7% |
| +2.55 | 37 | +1.05 | -0.39 | -1.45 | 2.86 | 48.6% |

The line-move column rises with the signal. The final-minus-close column does not.

## Is anything wired backward?

No. Recomputing 1,824 logged signals from the logged inputs and frozen weights gives the same numbers (largest difference 5e-04 at logged precision). On the training data the slope is +1.07, so positive does mean over.

## Where the line movement comes from

For flagged bets, the final total landed +1.14 points beyond the opener in the model's direction. The close had already moved +1.05, leaving +0.09 ± 1.06. The market finds the same information by tip. Stale or bad quotes are not the cause: the entry quotes passed validation, and the movement appears across all signal sizes.

## Overs and unders

| Side | Bets | At the opener | At the close |
|---|--:|--:|--:|
| Over | 97 | 44-53 | 43-54 |
| Under | 144 | 82-62 | 77-67 |

The difference has a p-value of 0.09. Unders beat overs by more than three points in only two of eight past seasons, so **an unders-only rule would be fitting noise.**

## Accuracy

| Forecast | Average miss (points) |
|---|--:|
| DraftKings opener | 13.41 |
| Opener plus signal | 13.42 |
| DraftKings close | 13.16 |
| Close plus signal | 13.22 |

Misses against the close average +0.50 with an SD of 16.9 and mild right skew (0.34).

## This season looks different from the training data

11 of the 14 most shifted inputs sit outside the range of every December since 2015: more roster turnover, offensive rebounds, threes and steals. Their combined push on the signal is small (-0.11 points), but a model fit to older seasons may weigh them wrongly now. That is a possible cause, not a finding.

## By season, walk-forward

| Season | Slope | Standard error | Nov-Dec slope | Bets | Win rate | Overs | Unders |
|---|--:|--:|--:|--:|--:|--:|--:|
| 2018-19 | 0.72 | 0.19 | 0.80 | 1,398 | 51.6% | 50.2% | 56.9% |
| 2019-20 | 0.77 | 0.19 | 1.04 | 1,743 | 52.4% | 52.4% | 52.8% |
| 2020-21 | 0.79 | 0.24 | 0.36 | 750 | 56.7% | 56.9% | 56.2% |
| 2021-22 | 1.30 | 0.23 | 1.20 | 990 | 54.8% | 53.8% | 60.9% |
| 2022-23 | 0.95 | 0.21 | 0.88 | 947 | 54.5% | 54.4% | 54.6% |
| 2023-24 | 0.44 | 0.22 | 0.77 | 817 | 53.2% | 53.3% | 53.1% |
| 2024-25 | 0.74 | 0.20 | 1.25 | 913 | 54.2% | 54.5% | 54.0% |
| 2025-26 | 0.41 | 0.21 | 0.66 | 1,005 | 53.6% | 53.6% | 53.6% |

These use the frozen penalty in every fold. The original study chose a penalty per fold, so its bet counts differ.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All tables, the signal recomputation. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | Slopes, ranges and p-values. |
| **Exploratory** | Date splits, over and under, input drift. |
| **Missing data** | Prices for openers before 2023-24. |
| **Unresolved** | Whether the lost calibration is chance or a change in the game. |
