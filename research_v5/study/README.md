# V5 study: do V3 and V4 work better together?

Historical research only, zero stake. Target: how far the closing total ends up from the opening total, forecast when the opener appears. V3 is column `G`. V4 is the `team` forecast. CLV is points gained against the close. ROI is one unit per pick at the archived opening price.

## Result

**No V5 candidate convincingly beats V3 or V4.** We registered the simplest combination as an exploratory shadow, `v5-shadow-1.0.1`:

- Forecast: the plain average of V3 and V4.
- Pick: only when V3 and V4 are each at least 1 point and point the same way.

If all you want is the best closing-total forecast, use V4. The average is significantly worse than V4 on DraftKings and level with it on ESPN BET.

## Agreement, DraftKings

There is no DraftKings 2025 data. Accuracy leaves out unchanged lines. Brackets are 95% week-block intervals.

| Group | 2024 picks | Accuracy | CLV | ROI | 2026 picks | Accuracy | CLV | ROI |
|---|---:|---:|---:|---|---:|---:|---:|---|
| Both at least 1 point, same way | 864 | 73.8% | 1.48 | +6.6% [0.9, 14.1] | 881 | 91.3% | 2.69 | +9.7% [5.2, 14.8] |
| Both at least 2 points, same way | 129 | 64.2% | 1.37 | +3.5% [−13.8, 28.6] | 59 | 96.6% | 4.73 | +16.2% [−10.0, 43.8] |
| Only V3 qualifies | 426 | 65.9% | 0.87 | +7.8% [−0.6, 16.8] | 5 | too few | too few | too few |
| Only V4 qualifies | 274 | 82.1% | 1.43 | −1.6% [−10.7, 7.4] | 934 | 87.5% | 1.73 | +3.1% [−2.7, 8.1] |
| All V3 picks | 1,290 | 71.3% | 1.28 | +7.0% [2.7, 12.1] | 886 | 90.9% | 2.67 | +9.5% [5.1, 14.5] |
| All V4 picks | 1,138 | 75.8% | 1.47 | +4.6% [−0.3, 10.3] | 1,815 | 89.4% | 2.20 | +6.3% [2.1, 10.2] |

- The two models never both qualified in opposite directions.
- **Agreement mostly means being choosier.** Agreed picks have more CLV than all V4 picks (+0.25 points). Take the same number of V4's largest forecasts instead and agreement is behind by 0.12 points.
- In 2026 agreement removed only 5 of 886 V3 picks, so it was almost the same rule as V3.
- "Same direction" alone does nothing for the average. Every average of at least 1 point already had both models on the same side.
- No ROI difference between agreement, V3 and V4 survives correction for the number of tests.

## Candidates

Closing-total error (MAE, lower is better) and ROI at 1 point:

| Rule | DK 2024 | DK 2026 | ESPN 2024 | ESPN 2025 | ESPN 2026 (4 weeks) | DK ROI, picks |
|---|---:|---:|---:|---:|---:|---|
| V3 | 1.733 | 1.760 | 1.762 | 1.515 | 2.401 | +8.0%, 2,176 |
| V4 | 1.697 | 1.637 | 1.727 | 1.494 | 2.460 | +5.7%, 2,953 |
| V5A average | 1.706 | 1.683 | 1.736 | 1.498 | 2.424 | +6.1%, 2,583 |
| V5B weight from earlier error | 1.698 | 1.648 | 1.728 | 1.494 | 2.444 | +5.4%, 2,838 |
| V5F inverse-variance weights | 1.705 | 1.679 | 1.736 | 1.497 | 2.424 | +6.2%, 2,610 |
| V5G separate up and down models | 1.700 | 1.645 | 1.728 | 1.498 | 2.458 | +4.4%, 2,949 |
| V5H dynamic weight | 1.702 | 1.642 | 1.733 | 1.498 | 2.424 | +6.1%, 2,968 |
| V5J distribution model | 1.707 | 1.722 | 1.728 | 1.506 | 2.435 | +4.2%, 1,891 |
| V5K average plus opener-price skew | 1.706 | 1.673 | 1.667 | 1.418 | 2.407 | +4.9%, 2,679 |
| V5L V3 early, then V4 | 1.702 | 1.640 | 1.734 | 1.494 | 2.460 | +5.7%, 3,002 |
| V5M smaller of the two, if they agree | 1.711 | 1.752 | 1.734 | 1.494 | 2.465 | +8.2%, 1,745 |

V5C, V5D, V5E and V5I only filter picks, so their forecasts match V5A, V3, V4 and V5A. V5C makes the same 1-point picks as V5A. V5D and V5E barely differ from V3 and V4. V5I drops the strongest calls and has clearly worse CLV.

- **V4's lead over V3 on error is the firmest finding:** 0.078 points on DraftKings, with smaller gains on ESPN BET 2024 and 2025. In ESPN BET's four weeks of 2026, V4 was worse.
- **V5K is a lead, not a win.** Uneven opening prices predict ESPN BET line moves well, but ROI did not improve and price-adjusted CLV fell. The price already charges for the move.
- **V5J** scores much better than using no forecast. It understates how often DraftKings 2026 lines move by a point (76% predicted, 83% observed).
- **Losing the number is expensive.** On DraftKings, agreed-pick ROI falls from 8.2% to 6.0% after losing half a point and 3.9% after a full point. V4's falls from 5.7% to 3.4% and 1.0%.

## Leakage checks

- All 93 book-weeks trained only on labels older than Monday minus seven days.
- Replacing all later rows with noise changed no earlier forecast.
- Shuffled targets gave 49.8% balanced accuracy and roughly zero CLV once each week's average move was removed. A plain within-week shuffle keeps that average, so it leaves some CLV (0.13 points on average).

## Limits

- **Nothing here is an untouched test.** V3 and V4 work inspected 2024–2026 many times. We looked at V5A and the agreement groups before writing down the other candidates.
- 13 candidates and 5,332 tests were computed. Holm correction covers those tests, but not the earlier V3/V4 search. On DraftKings pooled, "same direction" filters pass the correction on accuracy only because they skip games. At equal counts V4 is slightly better.
- After seeing first results we made three reporting changes: pooled differences became averages of within-season differences, tests now need 30 picks per season and 8 active weeks, and cells under 5 games are blanked.
- Each season has about 20 weekly blocks, so intervals may be slightly narrow. `agreement.csv` and `comparison.csv` also give independent-pick ROI intervals.
- The archive has no release times, so these prices may not have been available.
- V4 equals V3 until it has same-season results. Early agreement is automatic. The scorer reports this as `v4_identical_to_v3`.
- One season will probably not settle it. A full season like 2026 could detect a CLV gap of about 0.26 points. Past same-count gaps were 0.02 to 0.19.

## Definitions

- **Price-adjusted CLV** (`price_clv`): expected profit per unit at the opening price if the closing price with the margin removed is correct. It uses V4's 17-point score spread. `novig_clv` is the matching change in win probability, with the margin removed from both prices.
- **Pooled**: one book across its seasons. Books are never pooled, because they share games.
- **Same-count tests** rank a whole season with hindsight and cannot be used live.

## Rebuild

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m research_v5.study.run        # about one minute, seeded
.venv/bin/python -m pytest -q research_v5/study
```

Needs `work4/candidates.parquet` and `work4/regime.parquet`. Per-game output stays in `work5/`. `registry.csv` lists every experiment. The run refuses to overwrite a registered rule that differs from the code.
