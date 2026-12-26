# Plan: movement size and direction, modelled separately

Written 2026-12-26 before any candidate below was fitted or scored. Later additions go in the last section and are marked "added later".

**What was already seen when this was written.** All earlier study tables, including that a season-level hurdle, split and ordinal model lost to V3 in the V4 work. From this data I looked only at row counts and formats: DraftKings 2024 has 43% integer openers and 50% integer closes; every ESPN BET season and DraftKings 2026 have none; equal juice is 79% in DraftKings 2024 and 36% in 2026. So I knew which seasons the R3 trigger below would fire in. Every season here has been inspected many times by earlier work.

## Data

`work4/candidates.parquet` through `research_v5.study.data.load`. Test sets: DraftKings 2024 and 2026 (primary), ESPN BET 2024, 2025, 2026 (secondary, four weeks in 2026). Mixed-source 2018-2021 is history and tuning only. Move `y` = close minus open. V3 = `G`, V4 = `attach_v4`. Nothing from season 2027.

## Protocol for every candidate

1. Forecasts are made week by week (Monday to Sunday). Labels allowed: all rows of earlier seasons (2018 on), and same-book same-season rows dated before Monday minus 7 days, latest 1,100.
2. Hyperparameters are chosen per test season on seasons before it only (walk-forward forecasts for 2019 onward, lowest CRPS).
3. Differences are paired by game or by week. Intervals: 4,000 week-block draws inside each book-season. p-values: week-block t test. Pooled = within-season differences weighted by games. Books are never pooled.
4. Holm correction twice: over the primary family (DraftKings pooled) and over every test written to `tests.csv`.
5. Altered-future test: replace every later label, forecast, price and opener with noise. Earlier forecasts, probabilities and picks must not change at all.
6. Shuffled-target test: permute moves among games of the same book and week with the weekly mean removed, rebuild V4 and all models. Skill must vanish.
7. Transfer: choose the best setting on DraftKings 2024, score it on DraftKings 2026. The reverse is descriptive only.
8. Gate: published V4 DraftKings MAE 1.697 and 1.637 (and signal counts 1,138 and 1,815) must reproduce or the run stops.

**Same number of selections, live-feasible.** V4 picks |V4| >= 1. A candidate's cut-off for a week is the value that would have selected the same share of past forecasts as V4 did on the same games (this season's embargoed games once there are 150, earlier seasons' walk-forward forecasts before that). Counts therefore match closely, not exactly. No season-end ranking.

## Baselines

- **V4** and **V3** point forecasts.
- **Base rate**: season-to-date distribution of moves, earlier seasons counted as at most 1,100 games (question 2a).
- **E0**: empirical distribution of moves around V4 (question 2b). Same kernel table as V5J but centred on V4.

## Candidates

All probability models output one distribution on the half-point grid, so P(>=3) <= P(>=2) <= P(>=1) holds by construction. Each gives a median (for closing error) and a mean (for ranking picks and squared error).

| Id | Model | Inputs |
|---|---|---|
| E1 | E0 with a grid correction: mass on unchanged, half-point and whole-point moves rescaled to this season's embargoed shares (50 pseudo-games) | V4 |
| Sa | Staged logits: P(moves), P(up given moves), then P(at least 1, 2, 3, 5 given the previous step and direction) | V4 |
| Sb | Sa plus V3 minus V4, integer opener, November-December flag | V4, V3, opener |
| Sc | Sb plus opening price skew and equal-juice flag | plus price |
| L | Literal three parts: P(moves), P(up given moves), ridge for size given direction. Inputs of Sb. Mean only | V4, V3, opener |

Staged logits: coefficients start from a fit on all earlier seasons and are updated each Monday on embargoed games. The earlier fit counts as `kappa` games of information. `kappa` in {100, 300, 1000}, tuned by rule 2. The "at least 1 given moved" step and the shape inside each size bin use 30, fixed now, because the grid is mechanical and quick to learn. Interest in E0's median is as a control: if it gains as much as Sa-Sc, the gain comes from using a median, not from two parts.

| Id | Adaptive version of the V4 formula (point forecast) |
|---|---|
| R1 | Shrinkage strength picked weekly from {75, 150, 300, 600, 1200} by lowest error on embargoed past games; 300 until 200 such games |
| R2 | Past games weighted by a 28-day half-life |
| R3 | Format trigger: if this season's earlier openers (100+) differ from the book's earlier seasons by more than .25 in half-point share or equal-juice share, use strength 75, else 300. Needs no closing lines, so no delay |
| R4 | Reset: if the slope of the last 21 embargoed days differs from the older games by more than 2 standard errors (100+ games each), drop the older games |

A hindsight "oracle" (whole-season slope and intercept known on day one) is computed only to bound what early detection could be worth. It is not a candidate.

Selection scores: the forecast mean for all; for the five distributions also net probability P(up >= 1) - P(down >= 1).

## Tests

- Q1: MAE against V4 and V3; squared error against V4; log loss of P(up given moved) and CRPS against E0; CLV, price-adjusted CLV and accuracy at the same count against V4. ROI secondary.
- Q2: Brier and log loss for |y| >= 1, 2, 3 and signed versions against the base rate and E0. Reliability by forecast bin and by month, week-block intervals.
- Q3: slope on V3, half-point move share, equal juice, distinct prices, unchanged share, move SD, by season with 2026 minus 2024; first six weeks against the rest; first Monday on which embargoed data exclude a slope of 1; gain of R1-R4 and the oracle in the first six weeks and later.
- Q4: rules 5 to 8 above.

**Primary family (Holm):** DraftKings pooled; every candidate; MAE vs V4 (median, or the mean for L and R1-R4), CLV at the same count vs V4, and for distributions CRPS, direction log loss and Brier of |y| >= 1, 2, 3 vs E0.

## What would justify a V6

All of: Holm p < .05 in the primary family; same sign in DraftKings 2024 and 2026; ESPN BET pooled not significantly worse; point gain of at least 0.01 in MAE or CRPS; CLV at the same count not worse (interval not wholly below zero); altered-future and shuffled-target tests pass; the setting chosen on DraftKings 2024 also gains on 2026. At most two proposals. Otherwise the answer is "nothing justified".

## Added later

Added 2026-12-26 after the first full run. Nothing above was changed. Both models are counted in the variant total and in the Holm correction over all tests, but not in the primary family.

- **Sd**: Sa plus only the November-December flag. Asked because Sb beat E0 on moves of 3 or more in both DraftKings seasons, and I wanted to know which input did it.
- **E2**: E0 with earlier seasons counted as 300 games, the weight V4 itself uses, not 1,100. E0 lagged badly in DraftKings 2026, so it was a soft baseline. Staged models are now also tested against E2.
- **Settings table** (`settings.csv`): every `kappa` with the choice fixed in hindsight, to show how much tuning matters. Not a test.
- **Calendar split** of the regime features at November 24, because DraftKings 2026 starts on that date and skips the weakest weeks of the other seasons.
- Shuffled moves are rounded back to half points at random. Ordinary rounding left each shuffled week a small common offset (up to a quarter point), which gave V4 a false 0.06 points of CLV in DraftKings 2024.
- Shuffles raised from 5 to 8. Shuffled accuracy is blank when a forecast makes under 30 calls either way.
