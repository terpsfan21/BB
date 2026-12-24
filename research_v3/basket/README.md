# V3A pregame basketball research

From the pinned V2 checkout with all archived ratings present, run

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest research_v3.basket.test_basket
python -m research_v3.basket.early
```

Supply --forward /path/to/pinned/data/forward when rating JSONs are kept elsewhere. Output defaults to work3/basket. No external calls or prospective journal access.

**Forward reconstruction.** forecasts.csv contains the earliest reconstructed signal per ESPN event. forecast_updates.csv adds later vintages. Join only the latest row whose asof is at or before the decision. The first prospective matchup record supplies teams, neutral flag and scheduled tip. Add one minute to its logged run start and require the archived ratings filename minute plus five minutes to have elapsed. Check binary gzip write time against this window and all team efficiencies and tempos against rating_history.csv. A run timestamp cannot certify when the complete slate finished writing. These are availability proxies. No wager, actual forecast receipt or first market listing can be inferred. Keep the first recorded schedule and recheck changes externally. The inventory omits Dec 19–21 ratings, so older inputs persist. Sigma is the November–December 2019–26 walk-forward RMSE, a single scale rather than calibrated conditional uncertainty.

**Historical features.** The primary independent model takes the last available within-season rating dated at most D−4 for each team. Only team game appearances supply historical vintages, so many are older. Dates describe nominal availability. Gaps and historical vendor revisions remain risks. No startup imputation of missing rating pairs. The model combines adjusted tempo, strength, efficiency, matchup interactions and calendar terms with ridge penalties on clipped training-standardized inputs. Net is an explicit contrast of offense and defense, making the penalty asymmetric in the contrast and sum directions. Individual coefficients lack causal meaning. Expanding validation starts in 2018 after two training seasons. Each inner grid chooses the lowest summed prior-season validation squared error. The first fold uses 0.2 times sample size. Reporting starts in 2019.

**Independent boxes.** Internal models use valid prior game boxes through D−4 or D−1, cumulative opponent and team rates with five-game stabilization, exponentially weighted recent form, shooting variability, overtime and close-game foul proxies. Hybrid4 combines internal D−4 and ratings. The complete historical archives lack receipt logs. The December box backfill prevents use of the reconstructed internal variants as live observations. Artifacts in JSON hold final coefficients and penalty paths.

**Tests.** Historical CSVs intersect eligible rows across all listed models. Ablations use pairwise common rows and positive gains mean lower squared error. The 17 ablation comparisons share Holm adjustment of two-sided date-cluster t tests. Weekly intervals resample whole calendar weeks within season 2,000 times. The separate four-test closing diagnostic stacks earlier out-of-fold forecasts and uses the close as a contemporaneous reference only. Results cannot support execution at earlier prices. No hypothesis was evaluated against the prospective journal.

**Late scoring.** Refit the archived 2018–22 play-by-play blocks with the V2 pregame feature design and an independent normal-equation solver. Test final-two-minute and second-half fields separately. Later seasons lack verified clock-level inputs. The 2023–26 extension uses second-half points divided by regulation points from each team's earlier non-OT games with reconciled half totals, at least three per team, shrunk with four games of weight. That proxy cannot confirm or refute a final-two-minute effect. No feature was promoted to production.
