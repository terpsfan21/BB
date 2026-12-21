# Historical spread backtests, reproduced

Every season from 2018-19 to 2025-26 is scored by a model trained only on earlier seasons. Bets need a signal of 1.0 or more and are graded at the close at -110.

| Evaluation | Trained on | Graded on | Published | Reproduced | Win rate | Return | 95% range |
|---|---|---|---|--:|--:|--:|--:|
| A | Original table | Original table | 3,621-3,068-54 | 3,621-3,068-54 | 54.1% | +3.3% | +1.2 to +5.5% |
| B | Corrected table | Corrected table | 2,945-2,508-47 | 2,966-2,536-46 | 53.9% | +2.9% | +0.5 to +5.4% |
| C | Original table | Corrected table | 3,884-3,362-60 | 3,885-3,370-58 | 53.5% | +2.2% | +0.1 to +4.3% |

- **A matches exactly.** This is a separate implementation. Its signals equal the repository code's on all 38,308 games.
- **B and C match closely, not exactly.** The earlier audit had the raw SBR season files. They are not in the private backup, and their site cannot be reached from this environment. Games the original matcher skipped therefore use CollegeBasketballData (CBBD) lines here, where the earlier audit could use SBR.
- **C is the nearest guide to the live spread model,** which was trained on the original table. The live model itself was fit on every season through 2025-26, so it has no honest historical record of its own.

## The matching errors

|  | Earlier audit | This audit, 2015-16 on | This audit, all seasons |
|---|--:|--:|--:|
| Games holding another game's line | 355 | 260 | 448 |
| Valid games left out | 4,440 | 4,174 | 4,174 |
| Games with a line, before and after | 53,371 to 57,456 | 50,677 to 54,591 | 53,371 to 57,097 |

The earlier audit's figures include 2014-15, which no model uses. Its own table shows 261 removed and 4,188 recovered from 2015-16 on, so the two audits agree within 1 and 14 games. CBBD does not cover 2014-15, so reused SBR lines there are dropped without a replacement.

CBBD lines were rebuilt from the raw files: 369 team names learned from unique same-day scores, then matched on both teams, the date (one day either side) and the exact score. 30 candidate pairs had the right teams but a different score and were rejected. A reused SBR line shows up as the same score pair with the same favorite's spread on two games within two days; 410 were rejected.

## By season

### A: original data and training

| Season | Games | With a line | Eligible | Bets | W-L-P | Win rate | 95% range | Units | Return |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2018-19 | 5,603 | 5,110 | 5,035 | 964 | 531-423-10 | 55.7% | 52.5 to 58.8% | +59.7 | +6.2% |
| 2019-20 | 5,328 | 4,894 | 4,623 | 945 | 477-456-12 | 51.1% | 47.9 to 54.3% | -22.4 | -2.4% |
| 2020-21 | 3,944 | 3,699 | 3,620 | 529 | 283-239-7 | 54.2% | 49.9 to 58.4% | +18.3 | +3.5% |
| 2021-22 | 5,475 | 4,972 | 4,743 | 724 | 402-311-11 | 56.4% | 52.7 to 60.0% | +54.5 | +7.5% |
| 2022-23 | 5,714 | 5,284 | 5,134 | 743 | 406-328-9 | 55.3% | 51.7 to 58.9% | +41.1 | +5.5% |
| 2023-24 | 5,726 | 4,928 | 4,897 | 857 | 493-364 | 57.5% | 54.2 to 60.8% | +84.2 | +9.8% |
| 2024-25 | 5,764 | 5,013 | 4,961 | 1021 | 558-463 | 54.7% | 51.6 to 57.7% | +44.3 | +4.3% |
| 2025-26 | 5,752 | 5,337 | 5,295 | 960 | 471-484-5 | 49.3% | 46.2 to 52.5% | -55.8 | -5.8% |

### B: corrected data and training

| Season | Games | With a line | Eligible | Bets | W-L-P | Win rate | 95% range | Units | Return |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2018-19 | 5,603 | 5,590 | 5,514 | 846 | 461-375-10 | 55.1% | 51.8 to 58.5% | +44.1 | +5.2% |
| 2019-20 | 5,328 | 5,323 | 5,049 | 788 | 400-375-13 | 51.6% | 48.1 to 55.1% | -11.4 | -1.4% |
| 2020-21 | 3,944 | 3,933 | 3,853 | 390 | 204-181-5 | 53.0% | 48.0 to 57.9% | +4.5 | +1.1% |
| 2021-22 | 5,475 | 5,450 | 5,204 | 545 | 305-234-6 | 56.6% | 52.4 to 60.7% | +43.3 | +7.9% |
| 2022-23 | 5,714 | 5,714 | 5,550 | 577 | 310-260-7 | 54.4% | 50.3 to 58.4% | +21.8 | +3.8% |
| 2023-24 | 5,726 | 5,301 | 5,274 | 749 | 421-328 | 56.2% | 52.6 to 59.7% | +54.7 | +7.3% |
| 2024-25 | 5,764 | 5,434 | 5,381 | 850 | 469-381 | 55.2% | 51.8 to 58.5% | +45.4 | +5.3% |
| 2025-26 | 5,752 | 5,745 | 5,699 | 803 | 396-402-5 | 49.6% | 46.2 to 53.1% | -42.0 | -5.2% |

### C: original training, corrected grading

| Season | Games | With a line | Eligible | Bets | W-L-P | Win rate | 95% range | Units | Return |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2018-19 | 5,603 | 5,590 | 5,514 | 1059 | 584-463-12 | 55.8% | 52.8 to 58.8% | +67.9 | +6.4% |
| 2019-20 | 5,328 | 5,323 | 5,049 | 1032 | 517-501-14 | 50.8% | 47.7 to 53.8% | -31.0 | -3.0% |
| 2020-21 | 3,944 | 3,933 | 3,853 | 567 | 301-259-7 | 53.8% | 49.6 to 57.8% | +14.6 | +2.6% |
| 2021-22 | 5,475 | 5,450 | 5,204 | 788 | 429-348-11 | 55.2% | 51.7 to 58.7% | +42.0 | +5.3% |
| 2022-23 | 5,714 | 5,714 | 5,550 | 785 | 422-354-9 | 54.4% | 50.9 to 57.9% | +29.6 | +3.8% |
| 2023-24 | 5,726 | 5,301 | 5,274 | 931 | 527-404 | 56.6% | 53.4 to 59.8% | +75.1 | +8.1% |
| 2024-25 | 5,764 | 5,434 | 5,381 | 1120 | 604-516 | 53.9% | 51.0 to 56.8% | +33.1 | +3.0% |
| 2025-26 | 5,752 | 5,745 | 5,699 | 1031 | 501-525-5 | 48.8% | 45.8 to 51.9% | -69.5 | -6.7% |

## Why games were excluded (corrected table)

| Season | No line | Sources differ by more than 3 | Line on the wrong team suspected | Missing an input | Inputs complete |
|---|--:|--:|--:|--:|--:|
| 2018-19 | 13 | 22 | 0 | 54 | 99.0% |
| 2019-20 | 5 | 244 | 0 | 30 | 99.4% |
| 2020-21 | 11 | 13 | 2 | 65 | 98.3% |
| 2021-22 | 25 | 0 | 18 | 228 | 95.8% |
| 2022-23 | 0 | 0 | 15 | 149 | 97.4% |
| 2023-24 | 425 | 0 | 1 | 26 | 99.5% |
| 2024-25 | 330 | 0 | 0 | 53 | 99.0% |
| 2025-26 | 7 | 0 | 18 | 28 | 99.5% |

Every rule uses pregame information only. Flat -110 is assumed throughout, because no past season has prices for these closes.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | A, B and C, all season rows, the matching counts. |
| **Previously reported, not rerun** | The earlier audit's corrected figures. |
| **Statistical inference** | The date-resampled ranges. |
| **Exploratory** | None. |
| **Missing data** | Raw SBR files; prices; named books before 2023-24. |
| **Unresolved** | The exact source of the last 21 wins and 28 losses between the two versions of B. The missing SBR lines are the likely cause. |
