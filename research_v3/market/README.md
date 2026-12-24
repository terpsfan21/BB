# V3D | Four-book observation study

Run from repository root after the V3 store is built.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m research_v3.market.study
python -m pytest -q research_v3/market
```

The script reads only local development totals and results under work3 and writes private CSV files under work3/market. No API calls. All results are exploratory and all amounts are hypothetical.

## Data and timing

Use mapped events, fresh valid main totals, points in [95,220], same observed snapshot and same provider tip across all four books, no wider than eight points apart. Synchronous local receipt does not imply synchronous update at the books. The collector truncates local time to seconds. A refreshed timestamp need not indicate changed terms. No quote interpolation. Collector suspensions and missing quotes both prevent confirmation.

- coverage.csv counts any book present, eligible panels and a later closing proxy. Select the most recent observation within 135 seconds before the horizon and check all four ages again at decision (0–180s). Do not revert to an earlier favorable snapshot. Changed starts keep only the earliest candidate decision.
- The proxy is the final observed four-way valid panel within five minutes of the same scheduled tip, strictly later than the decision. Close-dependent summaries have separate denominators. Requiring all four excludes many games. The actual last trade and true tip are unobserved.
- leadership.csv, response_lag.csv and price_first.csv assess consecutive four-way polls 105–135s apart. A solo move precedes a response when the other book first moves within five subsequent contiguous polls. A gap before a response means unknown. Shared moves cannot be ordered. The from_equal subset begins with identical totals. Price shocks change normalized over probability by at least half a percentage point with unchanged total. Columns compare the later net direction, including no move. Counts overlap within games and pairs.
- disagreements.csv measures at least one point between books, or identical totals with at least .05 difference in profit per unit risk on either side. An episode must follow an observed non-discrepant panel. Continuous detection only checks the condition at each valid poll. Direction and exact terms may change. The simulation separately requires the original side and terms.

## Pricing and evidence

- Invert proportional no-vig prices conditional on non-push under a rounded Normal total with fixed 17-point SD. This distribution is an assumption. Integer strikes include refunds. Forecasts are in fair points. forecast.csv and paired.csv compare each book, three-book leave-one-out and four-book consensus. The all-book mean close mechanically favors a pooled estimator. Separate target-specific and other-three targets isolate the comparison. Weighted estimates use inverse MSE with 20 unit-error pseudo-observations and only closes from earlier UTC days at that horizon. Only the historical weighting learns parameters.
- execution.csv and v3d_games.csv compare one highest positive model EV per game per horizon, excluding each target from its own fair estimate. Shop and single-book simulations use identical four-way visibility requirements. SD 15 and 19 are sensitivities. Rows at different horizons must never be pooled. A positive edge screen here differs from a 2% screen elsewhere.
- stream.csv and stream_games.csv use the first positive cross-book signal from 360 through 15 minutes before scheduled tip, once per game. Never retry on a miss. Non-signals retain the first valid panel for coverage. This exploratory extension followed fixed-horizon analysis. stream_sensitivity.csv changes initial age or requires above 2% EV, retaining the original latency and close filters. attrition.csv splits signals by two-minute re-observation.
- Zero delay is optimistic displayed pricing. Positive delay requires the first observation at or after the requested time within 135s, unchanged side price and line at every recorded target poll, valid and no gaps over 135s. Entry must precede both available schedules for grading. Sub-two-minute availability cannot be established. Observability never guarantees acceptance. The simulation uses provider event IDs, so the ESPN map is required only to validate and grade.
- Unit ROI includes pushes. Per-selection and per-panel results retain missed signals at zero. Drawdown is measured on daily net units by Eastern tip date. Raw CLV is signed same-book total movement. Price CLV is expected net profit at entry terms using three independent books' near-tip fair mean in the rounded model. These can have opposite signs. Stress cases regrade a hypothetical worse strike or American price. Brier is omitted on changed strikes because the original probability applies to the original strike only.
- validation.csv covers 18 exploratory contrasts. Percentile intervals resample Eastern dates and circular seven-date blocks 10,000 times with nonempty ratios. Exact two-sided day sign flips assume symmetric independent day contributions. Holm adjusts within this family only. Sparse samples and fewer than two full weeks make all intervals fragile. Other diagnostics are descriptive. No promotion or capital decision is supported.

