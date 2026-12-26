# Plan, written before the results below the first line of the reconciliation

Already seen when this was written: the count of changed decisions (42), MAE and direction of both V4 versions, and the V5 study
(agreement against V4 with the historical rule, E01 and `agreement_tests.csv`). Both seasons have been inspected many times.

1. **Reconcile.** Replay `v4_weekly.fit` and the engine's scoring formula on the 9,012 DraftKings games. Count changed one-point decisions.
2. **Exact performance** of the operational V4 and of V5 built on it: MAE, direction, one-point picks, closing value, return, by season, 95% week-block intervals, paired against the historical V4.
3. **Does the order matter at all?** 200 random orders inside the day where the 1,100-game cap falls. Where do both rules sit?
4. **This season's conditions.** Training records only from December 8 on, graded on games from December 28 to April 14 of 2024 and 2026.
5. **Does agreement add value over an equally selective V4?** Same number of picks, three ways:
   a. hindsight: the largest V4 forecasts of the season, as many as agreement picks (primary);
   b. feasible live: each Monday a V4 threshold from the last 1,100 embargoed games that would have given agreement's share of picks; weeks with at least 300 past games only (primary);
   c. fixed V4 thresholds 1.25, 1.5, 1.75, 2 (descriptive).
   Endpoints: direction, closing value in points, return at the archived opening price. Holm over a and b, pooled, three endpoints: six tests.
   d. Among V4 picks: does V3 agreement predict a right direction after the V4 forecast size is held fixed (logistic, week-block bootstrap)?

## Added after seeing the results of 1 to 5

- 5c'. Same count within each week. The past-only threshold of 5b gave V4 22% more picks than agreement because V4's forecasts grew during 2026, so
  it was not equally selective. Reported as test c; the Holm correction now covers nine tests instead of six.
- 100 random orders instead of 200, to keep the run short.
