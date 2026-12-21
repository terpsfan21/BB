# How much could choosing have helped?

**Enough that the historical edge is no longer clear.** The frozen recipe returned +2.9%. When each season had to choose its own recipe from earlier seasons, the return was +1.0% (95% range -1.9 to +3.8%).

| Method | W-L-P | Win rate | Return | 95% range |
|---|--:|--:|--:|--:|
| Frozen recipe, no adjustment | 2,966-2,536-46 | 53.9% | +2.9% | +0.5 to +5.3% |
| Penalty and threshold chosen inside each fold, inputs fixed | 3,196-2,742-47 | 53.8% | +2.7% | +0.3 to +5.0% |
| Inputs, penalty and threshold all chosen inside each fold | 2,375-2,115-42 | 52.9% | +1.0% | -1.9 to +3.8% |

| Test of the frozen recipe | Result |
|---|--:|
| p-value as a single test | 0.011 |
| p-value allowing for all 200 recipes | 0.25 |
| Lower bound on return after that allowance | -0.9% |
| Rank among recipes with 500 or more bets | 35 of 150 |

The result does not hang on one lucky recipe: 90% of recipes with 500 or more bets made money (median +2.3%). That is weaker evidence than it sounds, because the recipes share most of their inputs and bets. The better evidence for a real signal is the lead over matched controls in `CONTROL_GROUP_RESULTS.md`. Its size after the vig is what remains in doubt.

## How it was done

The grid was fixed before running: 8 input sets, 5 ridge penalties and 5 thresholds, all in `selection_grid.csv`. For each season, the recipe with the best t-statistic on earlier walk-forward seasons was used. The best-of-many test resamples whole dates for every recipe at once, with each recipe's true edge set to zero.

| Season | Inputs chosen | Penalty | Threshold | Result | Return |
|---|---|--:|--:|--:|--:|
| 2018-19 | no roster | 1,000 | 1.0 | 580-459-12 | +6.5% |
| 2019-20 | no roster | 215 | 1.0 | 540-517-18 | -2.4% |
| 2020-21 | no roster | 1,000 | 1.5 | 57-43-1 | +8.7% |
| 2021-22 | no roster | 1,000 | 1.5 | 48-40-2 | +4.0% |
| 2022-23 | no matchup | 215 | 1.25 | 124-127-4 | -5.6% |
| 2023-24 | no roster | 2,154 | 1.5 | 91-58 | +16.6% |
| 2024-25 | no tempo | 1,000 | 1.0 | 496-428 | +2.5% |
| 2025-26 | all 24 (frozen recipe) | 215 | 1.0 | 439-443-5 | -5.0% |

## Everything that can be recovered about the search

| Research step | What was tried | Chosen after seeing results? |
|---|---|---|
| Totals, phase 1 | 33 factors on 3 targets; 7 betting models at 4 to 7 thresholds each (41 rows) | Yes: threshold 1.5 and the centering |
| Totals, phase 2 | 53 new hypotheses, 8 follow-ups; openers against closes | Discovery and validation seasons split; validation seasons already seen in phase 1 |
| Independent totals | 3 own projections and several betting rules | Not used |
| Spread study | Torvik and own ratings at 3 gaps each, both together at 3, a market-error model at 3 cuts | Not used |
| Spread factors | 3 variants at 3 thresholds; 7 subset checks | Yes: variant C at 1.0 was the best |
| Ridge penalty | 13 values for totals, copied to spreads | Fit on all seasons, including test seasons |
| Shrinkage and early-season constants | 4 games and 6 games | Unknown; no record of alternatives |
| Training window | All earlier seasons | No alternatives recorded |
| Play-by-play factors | 12 hypotheses, written down first | Not in either model |

The choice of factors came from totals research on the same seasons, and ideas dropped before anything was committed left no trace. Allowing for nine combinations, as the earlier report did, does not remove selection bias, and neither does this larger allowance.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Every table except the search inventory. |
| **Previously reported, not rerun** | The inventory, taken from commits and reports. |
| **Statistical inference** | All p-values and ranges. |
| **Exploratory** | None. |
| **Missing data** | Any experiment that was never committed. |
| **Unresolved** | The true size of the search. |
