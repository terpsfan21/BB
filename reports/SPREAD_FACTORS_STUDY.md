# Frozen v1 totals factors tested on spreads

**49,616** games with a closing spread and every v1 input, seasons ending 2016–2026; out-of-sample seasons start at 2018–19. Each season is scored by a ridge fit on earlier seasons only, with the frozen model's alpha (2154) and no tuning. Spreads recorded on the wrong team are removed as in SPREAD_STUDY.md. Graded against the closing spread at −110; break-even is 52.4%. This is research only: frozen v1 is unchanged and still a totals signal.

Nine rule-and-threshold combinations are shown, so one clearing break-even by chance would not be surprising.

## A. The 33 frozen factors, backing the home side or the visitor

Standard deviation of the signal: 0.47 points.

| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| Signal of 0.5+ points | 9,832 | 4,962–4,870 | 50.5% | 49.5% to 51.4% | -3.6% |
| Signal of 1+ points | 1,392 | 672–720 | 48.3% | 45.7% to 50.8% | -7.7% |
| Signal of 1.5+ points | 175 | 88–87 | 50.3% | 42.5% to 57.7% | -4.0% |

## B. The 33 frozen factors, backing the favourite or the underdog

Standard deviation of the signal: 0.37 points.

| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| Signal of 0.5+ points | 6,214 | 3,122–3,092 | 50.2% | 49.0% to 51.4% | -4.0% |
| Signal of 1+ points | 641 | 321–320 | 50.1% | 46.2% to 54.0% | -4.3% |
| Signal of 1.5+ points | 62 | 33–29 | 53.2% | 41.8% to 64.1% | +1.6% |

## C. Signed versions of the same rates (second team minus first)

24 inputs: tempo, returning minutes and new-coach differences, the 16 style-rate differences and four signed offence-against-defence terms. Standard deviation of the signal: 0.75 points.

| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| Signal of 0.5+ points | 18,350 | 9,616–8,734 | 52.4% | 51.7% to 53.1% | +0.0% |
| Signal of 1+ points | 6,689 | 3,621–3,068 | 54.1% | 53.0% to 55.3% | +3.3% |
| Signal of 1.5+ points | 1,817 | 1,006–811 | 55.4% | 53.1% to 57.7% | +5.7% |

### C: checks for data errors and leaks

| Subset at a signal of 1+ points | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| SBR-sourced spreads | 2,405 | 1,287–1,118 | 53.5% | 51.6% to 55.4% | +2.1% |
| CollegeBasketballData-sourced spreads | 4,284 | 2,334–1,950 | 54.5% | 53.0% to 55.9% | +4.0% |
| Both sources agree within half a point | 2,204 | 1,198–1,006 | 54.4% | 52.4% to 56.2% | +3.7% |
| Torvik within 3 points of the close | 4,982 | 2,713–2,269 | 54.5% | 53.2% to 55.7% | +3.9% |
| November and December | 2,528 | 1,384–1,144 | 54.7% | 53.0% to 56.5% | +4.5% |
| January to April | 4,161 | 2,237–1,924 | 53.8% | 52.3% to 55.2% | +2.6% |
| Refit without the roster inputs | 6,579 | 3,584–2,995 | 54.5% | 53.3% to 55.6% | +4.0% |

Largest full-sample weights (standardised): o_orb_diff +0.31, o_3p_pct_diff -0.30, d_orb_diff -0.24, o_3par_diff +0.24, o_ast_diff +0.23, o_tov_diff -0.18, d_foul_diff +0.18, d_3p_pct_diff +0.17. The pattern is regression to the mean: fade teams whose own three-point percentage has run hot, back teams whose opponents have shot well from three against them, and credit offensive rebounding, three-point volume and assists.

### C by season at a signal of 1+ points

| Season | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| 2018–19 | 954 | 531–423 | 55.7% | 52.9% to 58.3% | +6.2% |
| 2019–20 | 933 | 477–456 | 51.1% | 48.0% to 53.9% | -2.4% |
| 2020–21 | 522 | 283–239 | 54.2% | 49.4% to 58.8% | +3.5% |
| 2021–22 | 713 | 402–311 | 56.4% | 52.9% to 59.8% | +7.5% |
| 2022–23 | 734 | 406–328 | 55.3% | 51.6% to 58.9% | +5.5% |
| 2023–24 | 857 | 493–364 | 57.5% | 54.3% to 60.8% | +9.8% |
| 2024–25 | 1,021 | 558–463 | 54.7% | 51.4% to 57.7% | +4.3% |
| 2025–26 | 955 | 471–484 | 49.3% | 46.2% to 52.1% | -5.8% |

### C by season at a signal of 0.5+ points

| Season | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| 2018–19 | 2,523 | 1,339–1,184 | 53.1% | 51.3% to 55.0% | +1.3% |
| 2019–20 | 2,325 | 1,170–1,155 | 50.3% | 48.1% to 52.4% | -3.9% |
| 2020–21 | 1,662 | 881–781 | 53.0% | 50.7% to 55.3% | +1.2% |
| 2021–22 | 2,132 | 1,121–1,011 | 52.6% | 50.5% to 54.8% | +0.4% |
| 2022–23 | 2,227 | 1,206–1,021 | 54.2% | 52.4% to 55.9% | +3.3% |
| 2023–24 | 2,436 | 1,315–1,121 | 54.0% | 52.1% to 55.9% | +3.1% |
| 2024–25 | 2,504 | 1,314–1,190 | 52.5% | 50.1% to 54.7% | +0.2% |
| 2025–26 | 2,541 | 1,270–1,271 | 50.0% | 48.2% to 51.8% | -4.6% |

## Reading this

A and B show nothing: the frozen factors are sums of the two teams, so they cannot pick a side. C is the only version with a result above break-even, and it holds in every check above. It is still a backtest against a closing number that names no sportsbook, chosen as the best of three variants, with two of eight seasons at coin-flip level including the most recent. It is a candidate to freeze and track before tip, not a proven edge.
