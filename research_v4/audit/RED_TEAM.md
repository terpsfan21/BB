# Why DraftKings direction rose from 61.9% to 74.4%

**Most of the change follows the test season.** The exact 2024 model reached 72.77% when applied to 2026. Its movement forecasts became more closely aligned with the later market. The relationship to the final score barely changed. The archives do not establish when the displayed opener first became available, whether a trader could see it at that price or why the source changed.

## Independent replication

An independent NumPy solver rebuilt the historical walk-forward using the shared V3 feature snapshots. All 32,902 forecasts, including alternate labels, agreed within 1.81 × 10⁻¹³ points. All mapped explicit strikes and opening prices matched the processed odds table. Each season's coefficients, standardization and tuning used earlier seasons only. The 2024 model used 24,289 mixed warmup rows. The 2026 model used 38,857 rows through 2025.

| Book and season | Up / down / flat | Accuracy on changes, 95% date interval | Majority | Balanced | MCC | MAE vs zero | Gain | Correlation |
|---|---|---|---:|---:|---:|---:|---:|---:|
| DK 2024 | 1,999 / 2,036 / 601 | 61.86% [60.07, 63.65] | 50.46% | 61.91% | .240 | 1.733 vs 1.789 | .056 | .333 |
| DK 2026 | 1,919 / 1,710 / 747 | 74.37% [72.93, 75.78] | 52.88% | 74.17% | .485 | 1.760 vs 2.019 | .259 | .571 |
| ESPN BET 2024 | 1,898 / 1,785 / 967 | 61.25% [59.28, 63.09] | 51.53% | 61.11% | .223 | 1.762 vs 1.760 | −.002 | .296 |
| ESPN BET 2025 | 2,193 / 1,887 / 1,202 | 62.77% [61.31, 64.22] | 53.75% | 62.46% | .250 | 1.515 vs 1.544 | .029 | .310 |
| ESPN BET 2026 | 453 / 567 / 167 | 64.41% [59.65, 69.59] | 55.59% | 63.37% | .272 | 2.401 vs 2.500 | .099 | .290 |

DK got 2,496 of 4,035 and 2,699 of 3,629 changed lines right. Counting flats as misses gives 53.84% and 61.68% of all quotes. The headline gain is 12.51 percentage points, with date and week intervals of 10.06–14.87 and 9.43–15.22. MAE itself rose slightly. The gain over a zero forecast improved by 0.203 points [0.151, 0.255] because zero became less accurate. ESPN BET 2026 covers November 3–30 alone. Its raw year difference of 3.16 points has a date interval of −1.71 to +8.34.

## Tests of competing explanations

- **Updating the model.** Holding 2024 coefficients fixed gives a 10.92-point year difference [8.49, 13.25]. Updating on identical 2026 games adds 1.60 points [0.55, 2.64] and changes MAE gain by −0.002 [−0.011, 0.007]. These two contrasts split the observed change along one specific path. The other controls below overlap.
- **Imbalance and mix.** Balanced accuracy rose by 12.26 points. Over-call precision rose from 60.27% to 74.81%, under from 63.84% to 73.84%. Matching month, total band, neutral status, conference play, team-strength gap and symmetric versus unequal prices leaves an 11.86-point gap across 68 common cells. Excluding dates before November 24 raises 2024 to just 62.60%.
- **Format and movement size.** DK 2024 had 2,646 half-point openings, 2,330 half-point closes and 1,380 pairs with both. All 4,376 DK 2026 pairs had both. Equal opening prices fell from 3,656/4,636 to 1,588/4,376. The 2024 both-half subset reaches 64.41%. Converting all integer strikes and recomputing predictions gives 62.36–64.10% across four ±0.5 combinations, or 63.26% averaged over independent fair ties. Matching realized direction and magnitude leaves 8.67 points. These outcome-based diagnostics cannot define an entry filter.
- **Alignment with the market.** The slope of actual movement on the frozen prediction rose from 0.840 to 1.645. Its correlation with the final score minus opener moved from .098 to .093, and with the final score minus close from .051 to .008. The later market absorbed more of the signal. A separate fixed basketball-only projection had an opening-gap correlation with movement of .202 and .298, rising only from .281 to .306 in December–March. The data support a change in archived price behavior. They cannot identify a sportsbook policy, feed timestamp or causal mechanism.
- **Provider definition.** On 4,071 DK 2026 games shared with CBBD, 3,774 opens, 2,968 later values and only 2,755 complete pairs agreed. Direction was 74.61% on the ESPN archive pair, 73.76% using its opening and CBBD's later field, 74.04% in the reverse swap, and 73.24% on CBBD's pair. The latter reduced accuracy by 1.37 points [0.55, 2.19]. Using Bovada's later value against the DK opening on 3,884 games gave 72.35% versus 74.74% on DK's own pair. No contemporaneous ordering can be inferred.
- **Book and calendar.** On 4,318 shared DK and ESPN BET fixtures in 2024, accuracy was 61.87% and 61.17%. Only 233 games were shared in 2026, November 24–30. DK reached 74.19% and ESPN BET 78.87%, with an ESPN-minus-DK interval of −0.29 to +10.15 points. That short overlap provides little evidence for a DK-specific advantage.
- **Identity and selection.** The processed explicit DK table has 5,055 and 4,757 rows before mapping. The scoring populations retain 4,636 and 4,376. The independently repaired schedule contains 560 unique previously excluded games with both reported fields across books. The 357 DK 2026 repairs reached 71.97% and .216 MAE gain against a CBBD proxy versus 73.24% and .229 on the other 4,072. No explicit opening odds were imputed. Last-field fallbacks remain separate.
- **Leakage.** Two high-volume dates covered 309 fixtures. Altering outcomes after D−4, deleting later ratings and replacing market fields left all 78 cached premarket features unchanged. Later dates changed as expected. Removing external ratings still reached 71.37% in DK 2026. A within-book/year training label shuffle gave 50.02% balanced accuracy, MCC .002 and negative MAE gain. The historical test cannot verify receipt times, revisions to older ratings, the provenance of every provider field or errors shared upstream.

## Training pool comparison

All alternatives below use a common 0.05 penalty on DK 2026. Only one prior explicit DK season exists. The same-game paired MAE-gain difference for hierarchy minus pooled is −.002 [−.009, .005]. DK alone trails by .125 [.099, .151]. Carry the pooled model as a development comparator, with hierarchy as a sensitivity. These results provide no independent model selection sample.

| Prior data or weighting | Changed accuracy | MAE gain | Correlation |
|---|---:|---:|---:|
| All available | 74.37% | .259 | .571 |
| Mixed warmup only | 72.36% | .250 | .542 |
| DK only | 64.45% | .134 | .509 |
| ESPN BET only | 71.53% | .220 | .533 |
| Explicit pooled or last two available seasons | 72.58% | .238 | .538 |
| Warmup and DK | 73.16% | .259 | .557 |
| Warmup and ESPN BET | 74.15% | .254 | .568 |
| Last three available seasons | 72.47% | .236 | .558 |
| Two-year half-life | 73.79% | .247 | .568 |
| Hierarchical by book | 73.79% | .257 | .571 |
| Equal total weight per game | 74.32% | .257 | .569 |

## What the one-point rule actually graded

One hypothetical unit at the posted opening price when the absolute forecast reached one point. Pushes refund the stake. All calls, including unchanged lines, count toward ROI. The 2026 DK directional rate of 90.92% in this subset is 721 correct moves out of 793 changes. The final-score win count was 509 out of 886 selections.

| Book and season | Selections | Wins / losses / pushes | ROI, 95% date interval | Over ROI | Under ROI |
|---|---:|---|---|---:|---:|
| DK 2024 | 1,290 | 719 / 562 / 9 | +6.99% [2.25, 11.91] | +10.85% | +0.95% |
| DK 2026 | 886 | 509 / 377 / 0 | +9.51% [4.00, 15.04] | +10.04% | +8.76% |
| ESPN BET 2024 | 1,287 | 724 / 563 / 0 | +6.21% [1.32, 11.26] | +9.14% | +1.39% |
| ESPN BET 2025 | 1,159 | 632 / 527 / 0 | +2.47% [−2.23, 7.15] | +4.84% | −1.05% |
| ESPN BET 2026 | 425 | 249 / 176 / 0 | +11.70% [7.28, 16.55] | +0.70% | +16.88% |

DK's ROI difference is +2.52 points [−5.09, +9.80]. Taking every forecast gives −0.49% and +0.32% in those two seasons. The observations are retrospective, selected and timestamp-free. No persistence, latency or fill test is possible here. Date intervals are descriptive and exclude model search, archive selection and future regime changes.
