# The V4 that actually runs, on past seasons

**Verdict.** The live tie-break changes 42 of 9,012 one-point decisions and nothing that matters. V5's agreement rule adds no value over an
equally selective V4: it picks lines slightly worse. Its higher return belongs to V3, not to agreement.

Zero stake, archived DraftKings openers of 2024 and 2026 only, no game of this season. Both seasons have been inspected many times, so
these are descriptions, not an untouched test. Brackets are 95% intervals from resampling weeks.

## 1. The 42 changed decisions

V4 trains each week on the latest 1,100 eligible games. When that limit falls inside a day, some games of the day must be left out. The
historical code left the choice to an unstable sort. The live code keeps the highest ESPN game ids. Replaying the live code itself
(`v4_weekly.fit` and the engine's own formula) gives:

| | 2024 | 2026 | Both |
|---|---:|---:|---:|
| Games | 4,636 | 4,376 | 9,012 |
| Weeks where the limit applies | 17 of 23 | 13 of 20 | 30 of 43 |
| Forecasts that differ at all | 3,241 | 2,338 | 5,579 |
| Average difference, points | 0.014 | 0.005 | 0.010 |
| **One-point decisions changed** | **30** | **12** | **42** |
| Added / dropped / side reversed | 10 / 20 / 0 | 8 / 4 / 0 | 18 / 24 / 0 |
| V5 agreement decisions changed | 19 | 0 | 19 |

This confirms ChatGPT's count. No changed forecast was larger than 1.17 points.

## 2. Exact historical performance of the live rule

| DraftKings | Picks | Right direction, changed lines | Closing value, points | Return at the archived opener |
|---|---:|---|---|---|
| 2024 V4 as published | 1,138 | 75.8% | 1.47 | 4.6% |
| **2024 V4 as it runs** | **1,128** | **76.0% [69.1, 82.9]** | **1.48 [1.16, 1.85]** | **4.9% [0.2, 10.3]** |
| 2026 V4 as published | 1,815 | 89.4% | 2.20 | 6.3% |
| **2026 V4 as it runs** | **1,819** | **89.3% [87.8, 90.9]** | **2.20 [2.03, 2.39]** | **6.6% [2.5, 10.4]** |
| 2024 V5 agreement | 859 | 73.9% [66.7, 82.2] | 1.49 [1.12, 1.94] | 7.0% [1.6, 14.4] |
| 2026 V5 agreement | 881 | 91.3% [88.9, 93.6] | 2.69 [2.46, 2.97] | 9.7% [5.2, 14.8] |

Over all games: average error 1.698 (published 1.697) and 1.638 (1.637); direction 63.3% and 76.0%, as before. The live rule's error is
0.001 points larger [0.0001, 0.002]. A hundred random orders inside the day give errors of 1.6965-1.6983 and 1.6365-1.6381 and change 20-36
and 6-20 decisions, so the choice is arbitrary. In 2024 the live order is just outside the unlucky end of that range.

## 3. What this season's conditions cost

This season V4 can train only on games since December 8. The same restriction on past seasons, graded December 28 to April 14:

| Both seasons | Average error, all games | Right direction, one-point picks | Closing value | Picks |
|---|---|---|---|---:|
| V3 | 1.600 | 81.5% | 1.92 | 1,378 |
| V4, full season of training | 1.507 | 86.0% | 1.92 | 2,241 |
| **V4, training from December 8** | **1.517** | **85.4% [82.9, 87.6]** | **1.88 [1.72, 2.04]** | **2,277** |
| V5 agreement, training from December 8 | | 85.4% [82.2, 88.3] | 2.16 [1.94, 2.38] | 1,167 |

The late start costs 0.010 points of average error [0.003, 0.019]. V4 stays ahead of V3. These are archive openers without release times;
the live record starts at first observed quotes and can differ.

## 4. Does agreement with V3 add anything to an equally selective V4?

Agreement minus V4, both seasons. Nine tests, Holm-corrected.

| V4 picks it is compared with | Direction | Closing value, points | Return |
|---|---|---|---|
| a. Largest V4 forecasts of the season, same count | **−2.1 [−3.3, −0.6]**, Holm .04 | −0.10 [−0.21, 0.01] | +3.2 [0.2, 6.4], Holm .21 |
| b. V4 above a limit set from past weeks only | −0.7 [−1.6, 0.4] | 0.01 [−0.13, 0.14] | **+6.4 [3.0, 9.8]**, Holm .006 |
| c. Largest V4 forecasts of the same week, same count | −1.2 [−2.4, −0.2], Holm .21 | **−0.10 [−0.17, −0.04]**, Holm .02 | +2.9 [0.4, 5.7], Holm .21 |

- **Direction and closing value: no gain.** With the size of V4's forecast held fixed, V3 agreement *lowers* the odds of a right direction
  (log odds −0.33 [−0.59, −0.08]).
- **Return: higher, but it is V3's.** V3's own largest forecasts, same count each week, return 8.3% against 8.4% for agreement and 5.5% for V4.
  V3 leans on games whose final score went its way in both seasons. The closing line does not confirm that edge, and returns rest on
  1,740 noisy game results, so this is a question for the April release, not a finding.
- V4 above a limit set from past weeks picked 22% more games than agreement, because its forecasts grew during 2026.

V5 stays registered unchanged. The April evaluation should include V4 and V3 at V5's weekly count as fixed comparisons.

## Rebuild

`.venv/bin/python -m research_v6.operational.run` (30 seconds, needs the private `work3`, `work4` and `data/processed`) and
`.venv/bin/python -m pytest -q research_v6/operational` (6 tests: published numbers, the 42 decisions, equality with the running engine's
formula, later games changed at random, the past-only limit, equal weekly counts). `PLAN.md` was written first; additions are marked there.
