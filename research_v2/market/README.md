# Execution and bankroll audit

**Decision — stay on paper.** A price advantage appears at theoretical opening quotes. The data do not establish that those quotes could be obtained after the model inputs arrived. The new model's advantage over v1 is statistically unresolved. Both books lose money under the specified combined execution shock.

## Reproduction

Run at the BB repository root using the original 24 December 2026 audit snapshot and the research dependencies. The script never places orders and rejects forward games beyond 23 December 2026. The rebuild option regenerates three intermediate tables in the work directory. Omit that option if the parent research pipeline has already generated them.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest research_v2.market.test_stress -v
python -m research_v2.market.stress --rebuild --data data --work work --out research_v2/market/results
```

The intermediates are ans.parquet, live.parquet and replay.parquet. The script separately reads the historical game and book tables and original forward line and prediction logs. The rebuild needs a directory named data in the snapshot repository. A custom work directory separates this exercise from other runs.

## Which price did the model beat?

All figures below use listed prices. Each strategy has at most one position per event within a book and scenario. Season numbers identify the ending calendar year. Results at the two books overlap and must never be added. Opening totals are historical fields without verified posting or availability times. Ratings dated yesterday may have arrived after those openers were gone. Historical v1 means the rolling refit of its design. V1's known roster and prior limitations remain.

| Opening price archive | Model | Opportunities | W–L–P | ROI | 95% weekly interval | Worst drawdown in units |
|---|---|---:|---:|---:|---:|---:|
| DraftKings 2024 and 2026 | v1 | 9,197 | 859–707–7 | 4.67% | 0.29% to 9.05% | 23.01 |
| DraftKings 2024 and 2026 | v2 | 9,197 | 1,169–945–13 | 5.87% | 2.51% to 8.98% | 19.79 |
| ESPN BET 2024–26 | v1 | 10,718 | 1,018–835–0 | 4.90% | 0.31% to 9.79% | 26.15 |
| ESPN BET 2024–26 | v2 | 10,718 | 1,381–1,163–0 | 4.31% | 1.04% to 7.43% | 21.48 |

The comparison uses common scored events within each book. Every v2 opening probability is recomputed on that book's own opener, using that season's previously trained movement head, closing residual estimate and prior-season probability fit. The code checks that reference scores reproduce before applying book-specific numbers. Book closing-line experiments use the general v2 closing probability without further book adjustment, giving a transfer test. The source must mark the number as a close. V1 uses ±1.5. V2 requires a one-percentage-point cushion above break-even probability on a non-push. A win at −110 earns 100/110 units and a loss costs one unit. Refunds count toward turnover and earn zero. Win rate excludes refunds.

Both prices must be between −120 and −100 for the table above. The broad sensitivity allows absolute American odds from 100 to 500 and a two-way overround of 0–12%. The symmetric sensitivity requires −110 on both sides. Broad v2 ROI is 5.70% at DraftKings and 3.17% at ESPN BET. The 321 ESPN BET selections outside the ordinary range lost 5.84%. Price coverage and stake counts differ from the research-wide −110 simulation.

**The paired test matters.** Counting a pass as zero, v2 gained 0.0056 units per available DraftKings opener over v1. The 95% weekly interval was −0.0040 to +0.0152. ESPN BET's gain was 0.0018 units with an interval from −0.0076 to +0.0114. No comparison survived Holm correction. Better picks are only one explanation for the higher units. The strategy also generated more positions.

**The closing price matters.** Of the v2 selections with same-book close fields, the 2,049 DraftKings picks earned 5.70% at opening prices and lost 2.14% if taken at the close. The 2,481 ESPN BET selections earned 4.32% at opening and 1.29% at close. Signed CLV averaged +1.72 and +0.82 points, respectively. Translating that movement into estimated value after price gives +3.41% and −0.22%. The latter changes sign under plausible scale choices. Regrading the same picks isolates price changes. A fresh decision at the close produces a different ledger.

## Timed evidence and model transfer

- Frozen v1 had 268 flags across 1,448 settled prospective predictions. Of these, 266 had qualifying pre-tip quotes. They went 137–129 for −4.14 units and −1.56% ROI. The day-cluster interval is −12.23% to +9.64%. Positive CLV of 0.74 points equates to about −1.22% after price in the approximation below. Requiring the quote timestamp to be strictly later than the prediction changes profit by less than 0.01 units.
- At least five minutes after first observation, just 238 flags had another qualifying quote. The median gap was **500 minutes**, so this cannot measure fills at five minutes. Those same events returned −1.23% initially and −2.09% later. No subsequent observation does not establish that a bet would have been rejected.
- Each first v1 record used a rating 2–10 days older than the game date. For 1,317 game-day predictions, 73 crossed the threshold in either direction versus the first run. The first valid post-rerun quote was present on 1,256. Against that same set of prices, the original signals earned −0.75% and game-day signals −2.77%. In the subset of 366 games with a prior-day snapshot on game day, the rerun went 30–32, or −7.53% across 62 positions. Snapshot age and game date are confounded. The split cannot establish the causal value of freshness.
- The v2 replay uses 589 December games and boxes reconstructed after the fact. This measures retrospective transfer only. V2 earned −17.86% across 112 hypothetical opener selections. A mechanical shift from the reported opener to the first eligible game-day line at or after 5 a.m. Eastern earned −9.36% on 200 selections, compared to −10.42% on 107 v1 selections at those prices. The v2 day-cluster interval spans −22.07% to +3.82%. Only 168 lines had held their opening number. V2 lost 32.60% over 37 selections there. This small subset cannot determine expected performance.
- Mechanical repricing adds the historical opening calibration slope times opener minus observed number to the original log-odds. This ignores information conveyed by movement, so it is a stress diagnostic. No order fills, limits or actual wagers were inferred.

## Capital simulation

Flat stakes risk 25 from 10,000 initial simulated units on each selection. The capped alternative targets one eighth of the nonnegative Kelly fraction, capped at 0.5% of day-start equity per game and 2% per slate. It uses the quoted conditional win probability and net win payout. Size is consumed in event-ID order on undated opener quotes and in observation order for timestamped replay. A halted variant stops after the first end-of-day drawdown of at least 10%. A shrinkage variant halves the probability deviation from 50%. V1 has no native probability, so only flat stakes are applied to it. All simulations mark positions together on game date. Actual settlement timing, correlated exposures between days and historical intraday liquidity remain unknown.

Moving each v2 selected number one point adversely and worsening −110 to −115, or equivalent on other prices, moves flat ROI from +5.87% to **−0.80%** at DraftKings and +4.31% to **−2.26%** at ESPN BET. Stress holds the chosen side and initial sizing rule fixed. Under the same shock, the 95th percentile peak-to-trough decline across simulated capped Kelly paths rose from 10.73% to 22.71% at DraftKings and from 19.58% to 38.45% at ESPN BET. The fraction with ≥10% drawdown rose from 7.4% to 73.6% and from 54.7% to 99.4%, respectively. These paths resample the observed weeks and pricing regime. They do not estimate future ruin probabilities. The cap clips positions and the fixed ordering can affect results.

## Results files and methods

- **posted.csv** contains raw results by season, book, price filter, stage and strategy. Drawdown uses cumulative net units at each game-day close. Sharpe is the unannualized ratio of mean net units to sample SD over active days with zero cash return.
- **paired.csv** compares strategy profit on the same opportunity set, including passes. Two-sided cluster t tests use centered profit differentials summed within calendar weeks, with a finite-cluster correction and Holm adjustment over 30 estimable comparisons. The adjustment covers this file only. The overall research program remains exploratory.
- **matched.csv** compares identical picks and quotes. Point CLV is side times close minus entry with the difference taken first. The price diagnostic removes vig proportionally from the close, converts the chosen side's probability to a Gaussian quantile, shifts it by signed CLV divided by a fixed 17-point SD and converts back. Multiplying by entry decimal odds and subtracting one approximates closing value after price. This ignores discrete push mass. Scales of 15 and 19 test sensitivity.
- **friction.csv**, **delays.csv**, **snapshots.csv** and **price_tails.csv** separate slippage, observed quote gaps, snapshot aging and asymmetric pricing.
- **risk.csv** and **risk_paths.csv** separate deterministic paths from block simulations. Intervals use 3,000 percentile bootstrap draws of active dates or Monday–Sunday weeks within each season, retaining correlated bets together, with a fixed seed. The risk paths resample active calendar weeks with their original daily sequence. Intervals are left blank for fewer than eight clusters. Cross-season regime change and persistent team dependence can still make the intervals too narrow.

**Next experiment.** Lock a real-time policy before the next untouched cohort. Persist input receipt time, a simultaneous two-sided quote, a later independent quote, displayed limits and final settlement. Count every intended decision and each unavailable price. Keep capital at zero until price-adjusted edge survives realistic timing and independent validation.
