# Forecast the correction at the first posted total

Run from the V3 repository root using the pinned environment. First build research_v3.identity, basket and speed, and restore work/replicate/ans.parquet from V2. If this file is unavailable, regenerate with python -m research_v2.run --core --out work/replicate using its original snapshot. All new files remain private under work3/openers.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m research_v3.openers.data
python -m research_v3.openers.study
python -m research_v3.openers.families
python -m research_v3.openers.curve
python -m research_v3.openers.transfer
python -m research_v3.openers.report
python -m pytest -q research_v3/openers
```

## Archive scope

The target is later total minus opening total from the same book. Positive is up. Earlier mixed-source historical pairs in 2016–21 serve as warmup only. The comparison uses all explicit same-book ESPN archive closing fields and complete opening quotes in 2024–26. The 2022 and 2023 opener gaps are left empty. Seasons are ending years. The two books overlap in games, so they are analyzed separately. The archived ESPN linkage is inherited, including selection from historical collision exclusions. Verified schedule-to-ESPN crosswalks in the supplied CBBD games archive have no overlapping opener history.

To challenge that linkage, independent_schedule separately scores same-book CBBD reported totals mapped with the repaired team schedule. These are later reported numbers. The last_only rows separately show fallback ESPN fields. Neither proxy is used for fitting or described as an explicit close. source_check.csv counts identical fields on shared games. Provider discrepancies do not determine identity. There is no execution claim for any of these archives. No observation time was supplied.

## Forecasting

The core reconstructs the V2 feature blocks with a four-calendar-day embargo on both ratings and box inputs. A zero-weight query dated D−3 is processed by a strictly lagged daily reducer and therefore uses games through D−4. Ratings are within-season vintages through D−4. Missing early ratings receive 69 tempo and 103 efficiency defaults with a missingness count. The opening total enters only after this basketball information. Book-specific opening prices enter only the secondary same_price test. D−7 tests staler information. V1 is its legacy rolling signal, V2_D1 the original movement estimate at the book's opener. Neither is an operational early benchmark.

The outer test advances one full season at a time. Ridge penalties minimize cumulative squared losses on preceding held-out seasons and are shared with expanded and same-book sensitivity variants. same_book uses only prior explicit rows for that book for its coefficients. The primary fit pools prior available books and mixed-source warmup games. Fixed alternatives apply historical training standardization, shallow boosted trees, additive splines, penalized team intercepts, Lasso and Elastic Net, a three-available-season window and a prior-season prediction stack. All 17 V2 families target movement. Standalone models historical closing levels without opening inputs. The possession variant predicts possessions and closing points per possession from prior-season labels. Neither consumes the target game's possessions or outcome. The blend averages core, elastic and CatBoost. Quantile levels 10, 50 and 90 operate on signed movement. intervals.csv scores their empirical coverage. Win direction excludes unchanged games and zero forecasts. The separate probabilities come from logistic fits on past held-out ridge forecasts for any change, up conditional on a change and movement of at least two points.

The added feature blocks use dated internal opponent and box statistics, lagged Elo, schedule through the embargo, and a campus proxy from earlier-season venues. Recent form, adjusted statistics, defensive profile, shooting, foul proxies, rebound rates, second halves, timing and travel enter the ablations. Removing adjusted, tempo or environment blocks also removes derived gaps that use them. The overlaps mean contributions cannot be added. Confirmed player receipts, clock-level late plays and roster versions spanning the explicit archive are absent. They are excluded. A historical date is only a proxy for availability.

## Evidence and transfer

families.csv gives paired comparisons. ablations.csv reports positive reductions in MAE when the block is included. by_season.csv keeps sources separate. Date-cluster t tests use Holm correction within each file. Intervals resample date or calendar-week blocks within seasons, 2,500 times. Power uses an approximate 2.8 times the clustered standard error. MDE, subgroup and low-count results are exploratory. Historical row-level results are in families.parquet. oof.parquet contains the core results before alternatives are added. V2 comparisons use the intersection of rows. Model search is exploratory and all rows are development data.

Forward box receipts start after the tested PropLine observation period. Transfer therefore fits a reduced D−4 ratings-only historical model plus opener, with nested penalties, and applies it to the earliest archived rating vintage available after the first recorded schedule, before the first observed DraftKings quote. Transfer uses only the quote and input timestamps from the speed panel to forecast. It then scores against the same near-tip proxy. transfer_stats.csv includes all games and a subset with a four-day effective rating lag, a prior poll and recent provider delivery. The ratings-only model has a different feature set and cadence from the complete model.

The curve module compiles the expanded ridge before the opening total arrives. prepare accepts a premarket feature record with the raw simple pace projection and an explicit timezone-aware receipt. reprice accepts only a later timestamp and a strike in range. This implementation preserves clipping and matched direct evaluation on 432 rows to within 1e-9. The caller must verify the source receipts, vintage, market status and freshness. The module has no order or automated execution path. JSON weights are development candidates trained through 2026. Do not use them to score earlier years or the V2 prospective cohort.
