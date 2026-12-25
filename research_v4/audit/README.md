# Reproduce the historical audit

Run from the project root with the V3 Python environment. The historical input boundary is seasons ending 2016–2026. The latest fixture in an explicit opening panel is April 6, 2026. Nothing under the prospective or collector directories is needed. These scripts do not access a network, connect to a market, modify V3 or load a forward journal.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
python -m research_v4.audit.fit
python -m research_v4.audit.score
python -m research_v4.audit.controls
python -m research_v4.audit.grid
python -m research_v4.audit.leakage
python -m unittest -v research_v4.audit.test_audit
```

Provide the private V3 opener tables base, x, extra and families in work3/openers as Parquet files. Also supply the processed games, p2_games and odds_books Parquet files under data/processed and the V3 identity lines Parquet file and collision_audit.csv under work3/identity. The upstream V3 README files document how to rebuild these inputs. The independent fit reads only the required columns and rechecks alignment against the schedule. It opens archived forecasts for verification after all predictions have been generated. Only the separate leakage challenge calls the V3 feature code. Two integration tests skip in a source-only environment.

## Output guide

All generated tables live in work4/audit. Treat the row-level historical.parquet as private. Read RED_TEAM.md for conclusions.

| Files | Interpretation |
|---|---|
| penalties.csv, fits.csv, replication.csv | Cumulative prior-season squared losses, fitting samples by source and maximum absolute prediction differences |
| historical.parquet | Game, book, label definition, settlement fields and independently generated forecasts |
| season_sides.csv, months.csv | Explicit same-book results. The two min_move values denote any direction and a predicted magnitude of at least one point |
| year_contrasts.csv | Later minus earlier, including the 2024 model held fixed and updating that model on identical 2026 rows |
| training_pools.csv, pool_minus_refit.csv | Common explicit test samples for each available model, then paired differences relative to the reconstructed V3 fit |
| subsets.csv, standardized.csv, grid.csv | Separate restrictions, common-cell comparisons and the 2024 strike-rounding sensitivity |
| archive_checks.csv, discrepancies.csv | Processed explicit line counts, verified mapped counts and source agreement |
| provider_scores.csv, provider_contrasts.csv | Opening and later-field swaps on shared games, repaired schedule and fallback rows, paired differences |
| fixed_anchor.csv, embargo.csv | Historical score alignment and future-data perturbation diagnostics |

**Metrics.** Positive signed movement equals later minus open. Positive forecasts select over. Accuracy, up/down baselines and balanced accuracy use nonflat moves. Every refit forecast in a scored sample has nonzero sign. The majority is a retrospective oracle. All-hit counts flat moves as misses. TP is an over forecast with an upward move and TN is an under forecast with a downward move. Balanced accuracy averages the two recalls. MCC is the Matthews correlation coefficient, undefined for one-class predictions. Side rows condition on the forecast, so their accuracy is directional precision. Their balanced accuracy is mechanically one half when both observed classes exist. Compare the two-sided rows for discrimination.

MAE, gain versus zero, signed movement in the selected direction and correlation include flats. A one-unit settlement uses the opening American price of the chosen side. Wins earn 100 divided by the absolute negative price or the positive price divided by 100. Losses cost one and pushes return zero net. ROI divides net units by all graded selections, including pushes. No odds means no ROI. A change in a later reference field leaves the settlement at the original entry intact.

**Uncertainty.** Percentile 95% intervals use 2,500 fixed-seed cluster resamples. All games in a calendar date move together. Week checks resample Monday–Sunday blocks. Cross-year samples are drawn independently. Same-fixture comparisons reuse the same draws. Forecasts remain fixed, so these intervals exclude refitting, model search and long-run sampling uncertainty. All variants and subgroups are exploratory. No search-adjusted discovery or future return follows from the nominal intervals.

**Pools.** The refit selects one of six penalties via historical core-model loss and uses it on all 80 expanded covariates. The frozen model holds the 2024 fit and its 0.01 penalty fixed. Pool comparisons use a common 0.05 penalty to isolate training composition. The mixed source covers 2016–21, explicit sources cover DK in 2024 and 2026 and ESPN BET in 2024–26. No explicit book has older records in the 2024 fold. Missing alternatives stay blank. Rolling windows count available seasons, so the 2026 rolling three includes 2021. Recency halves weights every two calendar seasons. One-per-game divides a game's total influence equally among available books. Hierarchy uses global slopes plus book-specific intercept and slope deviations at four times the global ridge penalty. An unseen book uses global terms. A within-book and year training-label shuffle is a negative control.

**Mix controls.** Standardization uses changed rows in cells with at least five per season and weights each cell by the smaller count. Opening cuts are 135, 145 and 155. Strength gap splits at 15. Forecast magnitude cuts are 0.25, 0.5, 1 and 1.5. Realized magnitude cuts are 1, 2, 3, 4 and 6. Only the realized controls condition on outcomes. The independent fair-tie rounding diagnostic divides summed correct counts by summed changed counts in the four nonzero-shift scenarios. No synthetic price is assigned. The market-free anchor regresses later totals in the 2016–21 warmup on the 77 premarket features with a 0.01 penalty. Its gap and the frozen movement model are separate forecasts.
