# Spread study: first look

**50,202** Division I games from seasons ending 2016–2026 with a closing spread (24,663 from the SBR season files, 25,539 from CollegeBasketballData). Where both sources list a game they must agree within 3 points or the game is dropped. Bets are graded against the closing spread at −110, where break-even is 52.4%. Intervals resample whole dates.

Limits: the close is a benchmark, not a price anyone was guaranteed; the sources do not name one sportsbook; Torvik is the archived pregame projection. Nothing here is applied to the hub or to frozen v1.

## Data check: spreads recorded on the wrong team

96 games (0.19%) have Torvik and the recorded spread favouring opposite teams by 4 or more points each. Those are almost certainly spreads attached to the wrong side, and they are removed from everything below. Left in, the market-error model at a 1+ point signal shows 1,275–1,080 (54.1%), but the suspect games alone go 62–7 (90%), which no real edge produces. The apparent profit was this artifact.

## Accuracy on the same games

| Forecast | Games | Margin MAE | Bias |
|:--|--:|--:|--:|
| Closing spread | 50,202 | 8.89 | -0.18 |
| Torvik pregame | 50,202 | 9.08 | +0.28 |
| My ratings v2 | 50,202 | 9.39 | -0.00 |

## Siding with a model when it disagrees with the close

| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| Torvik differs from the close by 2+ | 20,350 | 10,364–9,986 | 50.9% | 50.2% to 51.6% | -2.7% |
| Torvik differs from the close by 3+ | 11,018 | 5,653–5,365 | 51.3% | 50.3% to 52.3% | -2.0% |
| Torvik differs from the close by 4+ | 5,662 | 2,957–2,705 | 52.2% | 51.0% to 53.6% | -0.3% |
| My ratings differs from the close by 2+ | 24,309 | 12,169–12,140 | 50.1% | 49.4% to 50.7% | -4.4% |
| My ratings differs from the close by 3+ | 16,038 | 8,041–7,997 | 50.1% | 49.4% to 50.9% | -4.2% |
| My ratings differs from the close by 4+ | 10,657 | 5,327–5,330 | 50.0% | 49.1% to 51.0% | -4.5% |
| Both differ by 2+ on the same side | 10,501 | 5,330–5,171 | 50.8% | 49.8% to 51.7% | -3.1% |
| Both differ by 3+ on the same side | 5,039 | 2,592–2,447 | 51.4% | 50.1% to 52.8% | -1.8% |
| Both differ by 4+ on the same side | 2,365 | 1,237–1,128 | 52.3% | 50.3% to 54.3% | -0.1% |

## Market-error model (walk-forward)

Target: final margin minus closing spread. Inputs: Torvik minus close and my ratings minus close. Each season is predicted from earlier seasons only; the first two seasons train only.

| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| Signal of 0.5+ points | 7,724 | 4,021–3,703 | 52.1% | 50.9% to 53.2% | -0.6% |
| Signal of 1+ points | 948 | 492–456 | 51.9% | 48.7% to 55.0% | -0.9% |
| Signal of 1.5+ points | 137 | 74–63 | 54.0% | 45.4% to 62.1% | +3.1% |

### By season at a signal of 1+ points

| Season | Bets | Record | Win rate | 95% interval | Return at −110 |
|:--|--:|:--|--:|:--|--:|
| 2017–18 | 157 | 84–73 | 53.5% | 46.6% to 59.7% | +2.1% |
| 2018–19 | 148 | 78–70 | 52.7% | 43.4% to 61.6% | +0.6% |
| 2019–20 | 201 | 101–100 | 50.2% | 44.9% to 55.6% | -4.1% |
| 2020–21 | 70 | 40–30 | 57.1% | 44.4% to 70.1% | +9.0% |
| 2021–22 | 56 | 28–28 | 50.0% | 39.1% to 63.3% | -4.5% |
| 2022–23 | 49 | 21–28 | 42.9% | 30.4% to 57.5% | -18.2% |
| 2023–24 | 45 | 27–18 | 60.0% | 41.0% to 76.9% | +14.5% |
| 2024–25 | 70 | 33–37 | 47.1% | 36.6% to 57.4% | -10.0% |
| 2025–26 | 152 | 80–72 | 52.6% | 42.9% to 59.7% | +0.5% |

Fitted weights by test season (intercept, Torvik gap, my-ratings gap): 2018: +0.08, +0.186, -0.055; 2019: +0.15, +0.169, -0.045; 2020: +0.09, +0.165, -0.063; 2021: +0.18, +0.138, -0.065; 2022: +0.19, +0.123, -0.064; 2023: +0.13, +0.143, -0.053; 2024: +0.18, +0.135, -0.040; 2025: +0.17, +0.135, -0.049; 2026: +0.15, +0.139, -0.061.
