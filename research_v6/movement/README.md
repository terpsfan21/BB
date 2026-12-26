# Movement size and direction, modelled separately

Historical research, zero stake. Question: does splitting the opening-to-closing move into "does it move", "which way" and "how far" beat V4's single number?

## Verdict

**No. There is no V6 proposal.** Nothing beat V4 on closing error, points gained against the close (CLV) or ROI at the same number of picks once the number of attempts is counted.

- **V4 knows which way a line will go, a little about how far, and almost nothing about whether it will move at all.** The split therefore has nothing to work with in its first step.
- **Staged probabilities are better than a table built around V4, but only in DraftKings 2026.** In 2024 they were slightly worse. The plan required both seasons.
- **DraftKings 2026 was a different market from 2024, and V4 already catches most of it.** Knowing the season's true slope from day one would cut V4's error by only about 1%.
- **Fast reactions are risky.** The first usable reading of the season pointed the wrong way in the three full seasons other than DraftKings 2026.

We fitted 12 models in 22 settings, giving 19 point forecasts and 19 pick rules (15 and 15 planned beforehand). That made 3,682 comparisons, 3,156 of them with a p-value. [PLAN.md](PLAN.md) was written before any of them were scored and marks later additions.

Brackets are 95% week-block intervals. Positive differences favour the new model. `V4` closing error (MAE) is 1.697 in DraftKings 2024 and 1.637 in 2026.

## 1. Two-part models against V4 (DraftKings)

| Model | MAE gain 2024 | MAE gain 2026 | MAE gain, both seasons | CLV per pick at the same count |
|---|---:|---:|---|---|
| Sa: staged, V4 only | −0.009 | +0.010 | 0.000 [−0.015, 0.014] | −0.07 [−0.17, 0.01] |
| Sb: plus V3 gap, opener grid, Nov-Dec flag | −0.012 | +0.011 | −0.001 [−0.015, 0.011] | −0.05 [−0.12, 0.01] |
| Sc: plus opening price | −0.002 | +0.016 | +0.007 [−0.005, 0.017] | −0.06 [−0.13, 0.00] |
| L: literal three parts | −0.018 | +0.005 | −0.007 [−0.015, 0.001] | −0.05 [−0.12, 0.00] |
| E0: table around V4 (control) | −0.004 | −0.046 | −0.024 [−0.043, −0.007] | −0.05 [−0.12, 0.01] |

- V4 made 2,953 picks with CLV of 1.92 points (season-pooled average). The new rules made 2,901 to 3,130.
- Ranking picks by the net chance of a 1-point move instead of the mean was worse: CLV −0.07 to −0.12 against V4, with all seven intervals below zero before correction.
- ROI at archived opening prices ran from 4.2% to 6.1% for the planned rules against 5.7% for V4. No pooled gap could be told from zero. The archive has no release times, so these prices may not have been available.
- The best staged setting chosen with hindsight (Sc, `kappa` 1000) gains 0.011 [0.002, 0.020] in MAE. Its CLV is still not better, and price-adjusted CLV is lower by 0.003 [0.001, 0.006].
- **ESPN BET looks like a win for Sc and is not one.** Uneven opening prices predict its moves: MAE gain 0.078 [0.057, 0.103], CLV +0.32 [0.18, 0.45]. The price already charges for it: price-adjusted CLV is lower by 0.007 [0.004, 0.013] and ROI is unchanged (−0.5 points [−4.0, 3.0]). This repeats the V5K finding.

## 2. Chance of a move of at least 1, 2 or 3 points (DraftKings)

Brier score, lower is better. Base rate is the season-to-date distribution. `gain` is for Sb.

| Event | Season | Happened | Base rate said | E0 said | Sb said | Brier: base, E0, Sb | Sb gain over base rate | Sb gain over E0 |
|---|---|---:|---:|---:|---:|---|---|---|
| 1+ | 2024 | 70% | 71% | 69% | 70% | .210, .209, .210 | .000 [−.003, .003] | −.001 [−.005, .002] |
| 1+ | 2026 | 83% | 77% | 76% | 81% | .146, .144, .140 | .005 [.004, .007] | .004 [.003, .006] |
| 2+ | 2024 | 42% | 42% | 40% | 41% | .242, .240, .239 | .003 [−.001, .006] | .001 [−.003, .004] |
| 2+ | 2026 | 53% | 47% | 46% | 50% | .254, .243, .235 | .019 [.015, .022] | .008 [.005, .012] |
| 3+ | 2024 | 23% | 24% | 21% | 22% | .174, .171, .169 | .005 [.002, .009] | .002 [.000, .005] |
| 3+ | 2026 | 31% | 27% | 26% | 28% | .217, .205, .198 | .019 [.016, .023] | .007 [.004, .011] |

- **"1+" is not the same event in the two seasons.** In 2024 half-point moves exist (20% of changed lines). In 2026 every open and close ends in .5, so any change is at least 1 point.
- **Whether the line moves at all is close to unpredictable.** Sb's Brier gain over the base rate is .001 [.000, .002], and it was negative in 2024.
- **Signed events are far more predictable,** because V4 carries direction. Over the base rate, "up 1+" gains .038 [.031, .044] and "down 1+" gains .039 [.033, .045], about 16% of the Brier score. For unsigned 1+ it is 1.5%.
- Log loss tells the same story: Sb gains .009 [.004, .014], .022 [.017, .027] and .029 [.023, .036] for 1+, 2+ and 3+ over the base rate.
- **Calibration flips between seasons.** When Sb said 60-70% for 2+ points, 52% happened in 2024 (84 games) and 76% in 2026 (412 games). Any probability shown live should be expected to be off by this much until the season's own data arrive.
- **One lead.** Sb's gain on 3+ moves comes from the November-December flag: moves are larger early (32% of 3+ in the first six weeks of 2024 against 19% later, 37% against 28% in 2026). Adding only that flag (Sd, added later) does as well as Sb. It changes no pick and is not a proposal.

## 3. What changed between 2024 and 2026 (DraftKings)

| Feature | 2024 | 2026 | Change |
|---|---:|---:|---|
| Slope of the move on V3 | 0.84 | 1.93 | +1.10 [0.84, 1.36] |
| Same, November 24 on in both seasons | 0.97 | 1.93 | +0.96 [0.74, 1.20] |
| Moves of 3+ points | 23% | 31% | +8 points [4, 13] |
| Unchanged lines | 13% | 17% | +4 points [2, 6] |
| Half-point moves, share of changed lines | 20% | 0% | −20 points [−22, −17] |
| Half-point openers | 57% | 100% | +43 points [41, 45] |
| Equal opening juice | 79% | 36% | −43 points [−51, −34] |
| SD of moves | 2.41 | 2.67 | +0.26 [−0.04, 0.57] |

- Within both seasons moves shrink after week six (average size −0.56 [−0.87, −0.23] in 2024, −0.40 [−0.64, −0.19] in 2026). In 2024 equal juice also fell from 95% to 72%. The 2026 slope was high from its first weeks.
- DraftKings 2026 starts on November 24. In the other seasons V3 was weakest before that date (slopes 0.26 to 0.75), so part of its quick start is the calendar.

**How early could it be seen?** The opener format is visible at once: the trigger fired from week two of 2026. The slope needs closing lines, so the first reading comes in week three, after about 11% of the season's games.

| Season | First reading of the slope | Slope after week six |
|---|---:|---:|
| DraftKings 2024 | 0.00 | 0.94 |
| DraftKings 2026 | 1.40 | 2.01 |
| ESPN BET 2024 | −0.24 | 0.89 |
| ESPN BET 2025 | 0.30 | 0.82 |

All four first readings clearly differed from 1, so a fast rule would have acted. Three times it would have cut V3 just before it recovered. In DraftKings 2024 the trailing slope went from 0 to 1.3 and back to 0.5.

| Adaptive version of V4 | MAE gain 2024 | MAE gain 2026 | Both | ESPN BET |
|---|---:|---:|---|---|
| R1: shrinkage picked weekly from past error | −0.003 | +0.011 | +0.004 [−0.001, 0.009] | −0.007 [−0.016, −0.001] |
| R2: 28-day half-life | −0.003 | −0.012 | −0.007 [−0.011, −0.004] | 0.000 [−0.003, 0.004] |
| R3: format trigger, lighter shrinkage | 0.000 | +0.011 | +0.005 [0.003, 0.009] | −0.005 [−0.011, −0.001] |
| R4: reset when the slope shifts | 0.000 | −0.004 | −0.002 [−0.005, 0.001] | +0.001 [−0.004, 0.007] |
| Hindsight bound: season slope known on day one | +0.011 | +0.023 | +0.017 [0.003, 0.030] | +0.019 [0.010, 0.030] |

R3 is the best of these and still fails: it fired in one DraftKings season only, corrected p is .064, and where it fired in ESPN BET 2024 it did harm (−0.011).

## 4. Validation

Every candidate went through the same path: weekly walk-forward, 7-day embargo, tuning on earlier seasons only, paired week-block tests, Holm correction over the 45 planned main tests and over all 3,156 p-values.

| Check | Result |
|---|---|
| V4 gate | 1.697 and 1.637 reproduced, 1,138 and 1,815 signals |
| Embargo | Newest label is at least 8 days before each forecast week |
| Altered future | Later labels, forecasts, openers and prices replaced with noise in five book-seasons. Change in earlier forecasts, probabilities and picks: exactly 0 |
| Shuffled targets, 8 shuffles | Balanced accuracy 50.0% on average. No CRPS gain on average. CLV of picks within 0.12 points of zero |
| Chosen on DraftKings 2024, tested on 2026 | By CRPS: Sc, beats E0 by 0.046 [0.038, 0.057]. By MAE: Sc median, beats V4 by 0.016 [0.005, 0.027]. By CLV: R4, −0.006 [−0.042, 0.028] against V4 |
| Reverse (descriptive) | All three 2026 winners lose in 2024 |

**Main tests that survive correction:** CRPS for E1, Sa, Sb and Sc, Brier for 2+ and 3+ for Sb and Sc, direction log loss for E1, and R2 being worse than V4. None is a gain over V4 on error or CLV. Over all 3,156 tests, the DraftKings pooled results that survive are E1's small gains over E0, the "up 3+" Brier score for Sb and Sc, R2's loss, and the comparisons against the base rate and V3.

The MAE transfer from 2024 to 2026 is positive but rests on one season, is uncorrected (p = .010), and used a setting the walk-forward tuning had not picked for 2024. With the tuned setting Sc gained nothing that season.

## 5. Why no V6

| Condition set in advance | Best case |
|---|---|
| Corrected p below .05 | Met by Sb and Sc on probabilities, by no model on MAE or CLV |
| Same sign in both DraftKings seasons | **Failed**: Sb and Sc CRPS was −0.006 and −0.004 in 2024 |
| ESPN BET not worse | Met |
| At least 0.01 gain in MAE or CRPS | Met on CRPS only (0.018 and 0.020 against E0) |
| CLV at the same count not clearly worse | Met when ranking by the mean, though every staged estimate is below zero. **Failed** when ranking by net probability |

The honest expected gain of a V6 built from these parts is zero on picks.

## Limits

- **No untouched test exists.** All these seasons were inspected many times before, and corrections here do not cover that earlier work. DraftKings has two seasons, so "holds in both" is a weak check and one regime change is one event.
- "Same number of picks" uses a cut-off learned from past weeks, so counts differ by up to 6% overall and 10% in 2026. More picks slightly lowers average CLV.
- Week blocks number about 20 per season. ESPN BET 2026 has four, so it gets no intervals.
- V4 here is the archived version, whose 1,100-game cap breaks same-day ties by an unstable sort. The operational version sorts by game id. [operational](../operational/README.md) shows that the difference is negligible.
- The altered-future test covers every model. The shuffled-target test uses 8 shuffles, enough to catch a leak but not a bias under about 0.05 CLV points.
- Slope readings in week three rest on about 230 to 300 games and treat games as independent.
- Two planned details were not delivered: the monthly reliability table has no intervals (a month is four or five weeks), and the count of distinct opening prices was replaced by the SD of the price skew.
- Not tested: tree or neural models, team-level "this line tends to move" terms, prices at other books, time to tip-off, and anything from season 2027.

## Rebuild

From the repository root, about two minutes on one core. Needs `work4/`. Per-game forecasts stay in `work6/movement/`.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m research_v6.movement.run
.venv/bin/python -m pytest -q research_v6/movement      # 45 seconds
```

Main tables in `results/`: `tests` (every comparison), `picks`, `events` and `reliability*` (question 2), `regime_*` and `adaptive_*` (question 3), `transfer`, `settings`, `altered_future`, `shuffled_target`, `gate`, `tuning`, `folds` (question 4). In `tests`, `diff` above zero always favours the candidate.
