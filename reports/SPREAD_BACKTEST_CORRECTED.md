# Spread backtest, corrected

The full walk-forward backtest of the frozen spread model's research, rerun on corrected closing spreads, with the additional validation asked for: exact reproduction first, a strict walk-forward, an audit of the inherited ridge penalty, uncertainty after the nine combinations that were tried, and the signal at the opening line. The frozen model, its coefficients and its threshold are not changed, and nothing here was tuned on results.

## Summary

- **The original backtest reproduces exactly** from the stored inputs: every published count matches to the game.
- **Corrected headline (variant C, signal of 1.0+): 2,945–2,508–47, 54.0% (95% range 52.7 to 55.3), +169.3 units, +3.1% at −110 (95% range 0.7 to 5.5)**, against the published 3,621–3,068–54, 54.1%, +3.3%. Win rate and return barely move; the number of qualifying games falls by 18% because the corrected training data yields a smaller signal.
- A **strict walk-forward**, where league averages, centring constants and standardisation use only earlier seasons, gives 2,988–2,544–46, 54.0%, +3.1%. The look-ahead in those constants was real in the code but worth nothing in the results.
- The **inherited ridge penalty** did not create the result: the top-ranked share of games wins 53.2% to 54.2% at every penalty across four orders of magnitude, and a penalty chosen from earlier seasons only gives 53.7%.
- **After allowing for the nine combinations**, the chance of a best result this strong with no real edge is about 0.06 on corrected data (it was 0.01 on the original data). The selection-adjusted lower bound on the return is -0.1%: the evidence for a positive return is suggestive, not established.
- **The signal is worth more at the opening line than at the close.** Where an opener exists, the same games win 54.6% at the opener against 53.1% at the close, and the line moves toward the model's side by 0.51 points on average.
- 2025–26 remains a losing season after every correction: 393–405–5, 49.2%.

## 1. Reproduction before any change

`audit/reproduce_original.py` reruns the original builder (identical to the stored table: 65,396 rows, 53,371 with a spread) and the original study code unchanged.

| | Published | Reproduced |
|---|---|---|
| C, 0.5+ | 18,350 bets, 9,616–8,734, 52.4% | 9,616–8,734–169, 52.4% |
| C, 1.0+ | 6,689 bets, 3,621–3,068, 54.1%, +3.3% | 3,621–3,068–54, 54.1%, +3.3% |
| C, 1.5+ | 1,817 bets, 1,006–811, 55.4%, +5.7% | 1,006–811–10, 55.4%, +5.7% |
| C, 1.0+, 2025–26 | 471–484, 49.3%, −5.8% | 471–484–5, 49.3%, -5.8% |

The published "bets" counts exclude pushes. Throughout this report the win rate excludes pushes and the return counts every stake, pushes included, at −110. Ranges are 95% bootstrap intervals that resample whole dates.

## 2. All nine combinations

Same 24 signed inputs (or 33 frozen factors), definitions, shrinkage, centring, stored penalty, eligibility rules and target as the original study. Test seasons 2018–19 to 2025–26; training from 2015–16.

| Rule | Signal | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range |
|---|---|---|---|---|---|---|---|---|---|---|
| A: 33 factors, home side | 0.5+ | 4,962–4,870–113 | 50.5% | -3.6% | 4,739–4,650–121 | 50.5% | 49.5 to 51.5 | -341.8 | -3.6% | -5.4 to -1.7 |
| A: 33 factors, home side | 1.0+ | 672–720–25 | 48.3% | -7.7% | 601–634–24 | 48.7% | 45.9 to 51.3 | -87.6 | -7.0% | -12.1 to -2.1 |
| A: 33 factors, home side | 1.5+ | 88–87–2 | 50.3% | -4.0% | 73–81–3 | 47.4% | 40.1 to 54.5 | -14.6 | -9.3% | -23.2 to 3.9 |
| B: 33 factors, favourite | 0.5+ | 3,122–3,092–69 | 50.2% | -4.0% | 2,722–2,742–64 | 49.8% | 48.7 to 51.1 | -267.5 | -4.8% | -7.0 to -2.5 |
| B: 33 factors, favourite | 1.0+ | 321–320–8 | 50.1% | -4.3% | 292–282–7 | 50.9% | 46.7 to 54.5 | -16.5 | -2.8% | -10.6 to 4.0 |
| B: 33 factors, favourite | 1.5+ | 33–29–1 | 53.2% | +1.6% | 26–31–2 | 45.6% | 34.6 to 56.9 | -7.4 | -12.5% | -32.9 to 8.5 |
| C: 24 signed inputs, home side | 0.5+ | 9,616–8,734–169 | 52.4% | +0.0% | 9,421–8,505–159 | 52.6% | 51.8 to 53.3 | +59.5 | +0.3% | -1.1 to 1.7 |
| C: 24 signed inputs, home side | 1.0+ | 3,621–3,068–54 | 54.1% | +3.3% | 2,945–2,508–47 | 54.0% | 52.7 to 55.3 | +169.3 | +3.1% | 0.7 to 5.5 |
| C: 24 signed inputs, home side | 1.5+ | 1,006–811–10 | 55.4% | +5.7% | 631–511–9 | 55.3% | 52.6 to 57.8 | +62.6 | +5.4% | 0.5 to 10.3 |

Eligible games: 38,308 original, 41,492 corrected. Variants A and B are at or below break-even before and after. Only variant C shows anything.

## 3. Variant C by season

### Signal of 0.5+ points

| Season | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range | Avg signal | Avg cover margin |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2018–19 | 1,339–1,184–33 | 53.1% | +1.3% | 1,340–1,200–35 | 52.8% | 50.8 to 54.6 | +18.2 | +0.7% | -3.0 to 4.2 | 0.90 | +0.84 |
| 2019–20 | 1,170–1,155–40 | 50.3% | -3.9% | 1,135–1,122–34 | 50.3% | 48.2 to 52.5 | -90.2 | -3.9% | -7.9 to 0.2 | 0.93 | +0.34 |
| 2020–21 | 881–781–33 | 53.0% | +1.2% | 836–704–31 | 54.3% | 51.9 to 56.7 | +56.0 | +3.6% | -1.0 to 8.1 | 0.86 | +0.65 |
| 2021–22 | 1,121–1,011–27 | 52.6% | +0.4% | 1,118–975–25 | 53.4% | 51.1 to 55.8 | +41.4 | +2.0% | -2.3 to 6.4 | 0.86 | +0.91 |
| 2022–23 | 1,206–1,021–26 | 54.2% | +3.3% | 1,145–1,006–26 | 53.2% | 51.5 to 55.1 | +34.9 | +1.6% | -1.7 to 5.2 | 0.86 | +0.84 |
| 2023–24 | 1,315–1,121 | 54.0% | +3.1% | 1,308–1,091 | 54.5% | 52.6 to 56.5 | +98.1 | +4.1% | 0.5 to 7.8 | 0.90 | +1.09 |
| 2024–25 | 1,314–1,190 | 52.5% | +0.2% | 1,304–1,171 | 52.7% | 50.7 to 54.9 | +14.5 | +0.6% | -3.2 to 4.7 | 0.94 | +0.83 |
| 2025–26 | 1,270–1,271–10 | 50.0% | -4.6% | 1,235–1,236–8 | 50.0% | 48.0 to 51.9 | -113.3 | -4.6% | -8.3 to -0.9 | 0.91 | +0.43 |
| **All eight** | 9,616–8,734–169 | 52.4% | +0.0% | 9,421–8,505–159 | 52.6% | 51.8 to 53.3 | +59.5 | +0.3% | -1.1 to 1.7 | 0.90 | +0.74 |

### Signal of 1.0+ points

| Season | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range | Avg signal | Avg cover margin |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2018–19 | 531–423–10 | 55.7% | +6.2% | 455–364–12 | 55.6% | 52.0 to 59.1 | +49.6 | +6.0% | -0.7 to 12.7 | 1.31 | +1.39 |
| 2019–20 | 477–456–12 | 51.1% | -2.4% | 398–356–11 | 52.8% | 49.5 to 55.8 | +5.8 | +0.8% | -5.3 to 6.5 | 1.35 | +0.89 |
| 2020–21 | 283–239–7 | 54.2% | +3.5% | 204–178–6 | 53.4% | 48.6 to 58.5 | +7.5 | +1.9% | -7.0 to 11.5 | 1.30 | +0.67 |
| 2021–22 | 402–311–11 | 56.4% | +7.5% | 304–233–6 | 56.6% | 52.1 to 61.4 | +43.4 | +8.0% | -0.5 to 17.0 | 1.26 | +1.58 |
| 2022–23 | 406–328–9 | 55.3% | +5.5% | 308–260–7 | 54.2% | 50.3 to 57.9 | +20.0 | +3.5% | -3.8 to 10.5 | 1.28 | +1.17 |
| 2023–24 | 493–364 | 57.5% | +9.8% | 412–330 | 55.5% | 52.1 to 59.1 | +44.5 | +6.0% | -0.6 to 12.9 | 1.32 | +1.47 |
| 2024–25 | 558–463 | 54.7% | +4.3% | 471–382 | 55.2% | 51.8 to 58.5 | +46.2 | +5.4% | -1.1 to 11.8 | 1.36 | +1.75 |
| 2025–26 | 471–484–5 | 49.3% | -5.8% | 393–405–5 | 49.2% | 46.1 to 52.4 | -47.7 | -5.9% | -12.0 to 0.0 | 1.32 | -0.01 |
| **All eight** | 3,621–3,068–54 | 54.1% | +3.3% | 2,945–2,508–47 | 54.0% | 52.7 to 55.3 | +169.3 | +3.1% | 0.7 to 5.5 | 1.32 | +1.13 |

### Signal of 1.5+ points

| Season | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range | Avg signal | Avg cover margin |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2018–19 | 144–110–1 | 56.7% | +8.2% | 90–68–1 | 57.0% | 50.0 to 63.8 | +13.8 | +8.7% | -4.5 to 21.6 | 1.77 | +1.61 |
| 2019–20 | 161–121–3 | 57.1% | +8.9% | 103–79–2 | 56.6% | 50.0 to 63.6 | +14.6 | +8.0% | -4.6 to 21.2 | 1.80 | +2.00 |
| 2020–21 | 76–60 | 55.9% | +6.7% | 40–31 | 56.3% | 43.2 to 68.6 | +5.4 | +7.6% | -17.4 to 30.9 | 1.71 | +1.77 |
| 2021–22 | 78–68–3 | 53.4% | +2.0% | 42–30–2 | 58.3% | 45.9 to 70.1 | +8.2 | +11.1% | -11.5 to 32.9 | 1.71 | +3.03 |
| 2022–23 | 84–74–2 | 53.2% | +1.5% | 55–37–3 | 59.8% | 49.0 to 70.4 | +13.0 | +13.7% | -6.3 to 33.1 | 1.75 | +2.42 |
| 2023–24 | 145–97 | 59.9% | +14.4% | 92–67 | 57.9% | 52.0 to 64.1 | +16.6 | +10.5% | -0.6 to 22.4 | 1.77 | +2.31 |
| 2024–25 | 187–143 | 56.7% | +8.2% | 123–103 | 54.4% | 48.7 to 60.2 | +8.8 | +3.9% | -7.1 to 15.0 | 1.78 | +0.91 |
| 2025–26 | 131–138–1 | 48.7% | -7.0% | 86–96–1 | 47.3% | 40.1 to 53.9 | -17.8 | -9.7% | -23.1 to 2.9 | 1.75 | -0.07 |
| **All eight** | 1,006–811–10 | 55.4% | +5.7% | 631–511–9 | 55.3% | 52.6 to 57.8 | +62.6 | +5.4% | 0.5 to 10.3 | 1.77 | +1.53 |

Seven of eight corrected seasons are above 52.4% at 1.0+; none of the seven is individually distinguishable from break-even (every season's range includes 52.4%).

## 4. Signal bands that do not overlap

| Band | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Return | 95% range |
|---|---|---|---|---|---|---|---|---|
| 0.5-1.0 | 5,995–5,666–115 | 51.4% | -1.8% | 6,476–5,997–112 | 51.9% | 51.0 to 52.8 | -0.9% | -2.6 to 0.8 |
| 1.0-1.5 | 2,615–2,257–44 | 53.7% | +2.4% | 2,314–1,997–38 | 53.7% | 52.1 to 55.2 | +2.5% | -0.5 to 5.4 |
| 1.5 and up | 1,006–811–10 | 55.4% | +5.7% | 631–511–9 | 55.3% | 52.6 to 57.8 | +5.4% | 0.5 to 10.3 |

The return rises with signal size in both tables, which is what a real signal should do, but the 0.5–1.0 band is a loser at −110 and the 1.5+ band is small.

## 5. What each correction did (variant C, 1.0+)

| | Bets | W–L–P | Win rate | 95% range | Units | Return | 95% range |
|---|---|---|---|---|---|---|---|
| Original table, original training (published) | 6,743 | 3,621–3,068–54 | 54.1% | 53.0 to 55.3 | +223.8 | +3.3% | 1.2 to 5.5 |
| Corrected lines, original set of games, retrained | 6,619 | 3,571–2,996–52 | 54.4% | 53.2 to 55.6 | +250.4 | +3.8% | 1.5 to 6.0 |
| Corrected table, models trained on the original table | 7,306 | 3,884–3,362–60 | 53.6% | 52.5 to 54.8 | +168.9 | +2.3% | 0.3 to 4.5 |
| Corrected table, retrained (the corrected result) | 5,500 | 2,945–2,508–47 | 54.0% | 52.7 to 55.3 | +169.3 | +3.1% | 0.7 to 5.5 |

- **Corrected lines on the same games** (row 2): almost nothing, because only 36 eligible games had another game's line.
- **Wider coverage with the old models** (row 3): the recovered games drag the rate down. They are 208–219 at 1.0+.
- **Retraining on corrected data** (row 4): signals shrink, about 2,000 marginal games drop out, and the rate returns to 54.0%.
- Side switches among games that qualify both ways: 0. Games that left the threshold: 1037-914-19. Games that entered: 157-138-7.

## 6. Look-ahead audit

| Item | Finding |
|---|---|
| Ridge fit and standardisation | Earlier seasons only in every fold. Clean. |
| Season-to-date team rates | Built from games strictly before each game's date. Clean. |
| Tempo ratings | Snapshot dated strictly before the game day. Clean. |
| Returning minutes, new coach | Fixed before the season. Clean by construction; the source files were not re-derived here. |
| League means used for shrinkage and for centring the matchup terms | **Computed from all seasons, including the test season and later.** Tested below: no effect. |
| Ridge penalty | **Inherited from the totals model, which chose it using every season.** Tested below: not material. |
| Shrinkage weight (4 games) and early-season constant | Fixed constants carried over from the totals research, which had seen these seasons. Sensitivity below. |
| Choice of variant C and the 1.0 threshold | **Made after seeing all nine results, 2025–26 included.** Addressed in section 9. |
| Eligibility filters | Use the two market sources and Torvik's pre-game line only, never the result. Clean. |
| The frozen model itself | Trained on every season through 2025–26, so it has no clean historical test. Only the forward record tests it. |

## 7. Strict walk-forward

For each test season, the league averages used for shrinkage, the centring constants and the standardisation are rebuilt from earlier seasons only, and every team rate is recomputed from raw box scores with those averages (`audit/strict.py`). A rebuild with the frozen constants reproduces the standard run to 1e-6, so differences below come from the constants alone.

| | Bets | W–L–P | Win rate | 95% range | Units | Return | 95% range |
|---|---|---|---|---|---|---|---|
| Original table, constants from all seasons (as published) | 6,743 | 3,621–3,068–54 | 54.1% | 53.0 to 55.3 | +223.8 | +3.3% | 1.2 to 5.5 |
| Original table, strict, K=4 | 6,821 | 3,664–3,102–55 | 54.2% | 53.1 to 55.2 | +228.9 | +3.4% | 1.3 to 5.4 |
| Corrected table, constants from all seasons | 5,500 | 2,945–2,508–47 | 54.0% | 52.7 to 55.3 | +169.3 | +3.1% | 0.7 to 5.5 |
| Corrected table, strict, K=2 | 5,852 | 3,133–2,668–51 | 54.0% | 52.8 to 55.3 | +180.2 | +3.1% | 0.9 to 5.5 |
| **Corrected table, strict, K=4** | 5,578 | 2,988–2,544–46 | 54.0% | 52.7 to 55.3 | +172.4 | +3.1% | 0.6 to 5.5 |
| Corrected table, strict, K=8 | 5,130 | 2,763–2,324–43 | 54.3% | 52.9 to 55.7 | +187.8 | +3.7% | 1.0 to 6.3 |

Strict, corrected, by season: 2018–19 483–382 · 2019–20 404–367 · 2020–21 207–178 · 2021–22 305–235 · 2022–23 305–266 · 2023–24 417–329 · 2024–25 472–383 · 2025–26 395–404.

The shrinkage weight is a fixed number, not something estimated from data, so "using only earlier information" means showing the result does not depend on it: 2, 4 and 8 pseudo-games give 54.0%, 54.0% and 54.3%. Variants A and B stay at or below break-even under the strict rules. (Their strict rebuild centres tempo on a slightly different set of same-day games, which moves their counts by under 1%; variant C is exact.)

## 8. The inherited ridge penalty

The penalty (2,154) came from the totals model. It was not tuned on spread results, so the risk is indirect. Two checks on corrected data:

| Penalty | Signal spread | W–L–P at 1.0+ | Win rate | Return | W–L–P, same share of games | Win rate | Return |
|---|---|---|---|---|---|---|---|
| 10 | 0.74 | 3,829–3,247–60 | 54.1% | +3.3% | 2,942–2,508–50 | 54.0% | +3.0% |
| 46.4 | 0.74 | 3,816–3,242–60 | 54.1% | +3.2% | 2,938–2,512–50 | 53.9% | +2.9% |
| 215.4 | 0.73 | 3,720–3,174–59 | 54.0% | +3.0% | 2,938–2,512–50 | 53.9% | +2.9% |
| 1000 | 0.70 | 3,369–2,863–55 | 54.1% | +3.2% | 2,934–2,517–49 | 53.8% | +2.7% |
| 2154.43 (inherited) | 0.67 | 2,945–2,508–47 | 54.0% | +3.1% | 2,945–2,508–47 | 54.0% | +3.1% |
| 4641.6 | 0.61 | 2,255–1,924–31 | 54.0% | +3.0% | 2,949–2,511–40 | 54.0% | +3.1% |
| 10000 | 0.52 | 1,263–1,058–15 | 54.4% | +3.9% | 2,962–2,503–35 | 54.2% | +3.4% |
| 21544 (inherited) | 0.40 | 427–369–7 | 53.6% | +2.4% | 2,946–2,522–32 | 53.9% | +2.8% |
| 46416 | 0.28 | 43–35 | 55.1% | +5.2% | 2,933–2,539–28 | 53.6% | +2.3% |
| 100000 | 0.18 | 1–0 | 100.0% | +90.9% | 2,913–2,562–25 | 53.2% | +1.6% |

A fixed 1.0-point threshold means different things at different penalties (a heavier penalty shrinks the signal, so fewer games qualify), so the right-hand columns hold the share of games constant at the 13% that qualify under the inherited value. On that fair comparison the win rate sits between 53.2% and 54.2% everywhere. The inherited value is neither the best nor an outlier.

Nested choice: for each test season the penalty that minimises leave-one-season-out error on earlier seasons was used (2018–19: 4,642, 2019–20: 2,154, 2020–21: 4,642, 2021–22: 4,642, 2022–23: 4,642, 2023–24: 4,642, 2024–25: 4,642, 2025–26: 4,642). Result at 1.0+: 2,354–2,028–36, 53.7%, +2.5% (95% range -0.1 to 5.2). The nested procedure prefers roughly twice the inherited penalty in seven of eight folds, which trims the signal further and leaves fewer qualifying games. **The inherited penalty adds no measurable selection bias; the fixed threshold's dependence on it is the weaker point.**

## 9. Uncertainty after nine combinations

Three rules by three thresholds were tried and the best-looking one was frozen. The bootstrap below resamples whole dates for all nine at once, which keeps their dependence, and asks how often the best of nine would look this good if none had an edge.

| Combination | Original return | One-test p | Best-of-nine p | Corrected bets | Corrected return | Std. error | One-test p | Best-of-nine p |
|---|---|---|---|---|---|---|---|---|
| A at 0.5+ | -3.6% | 1.000 | 1.000 | 9,510 | -3.6% | 0.9 | 1.000 | 1.000 |
| A at 1.0+ | -7.7% | 0.999 | 1.000 | 1,259 | -7.0% | 2.6 | 0.997 | 1.000 |
| A at 1.5+ | -4.0% | 0.705 | 0.999 | 157 | -9.3% | 7.0 | 0.906 | 1.000 |
| B at 0.5+ | -4.0% | 1.000 | 1.000 | 5,528 | -4.8% | 1.2 | 1.000 | 1.000 |
| B at 1.0+ | -4.3% | 0.881 | 1.000 | 581 | -2.8% | 3.7 | 0.783 | 1.000 |
| B at 1.5+ | +1.6% | 0.445 | 0.977 | 59 | -12.5% | 11.0 | 0.872 | 1.000 |
| C at 0.5+ | +0.0% | 0.490 | 0.983 | 18,085 | +0.3% | 0.7 | 0.326 | 0.934 |
| C at 1.0+ | +3.3% | 0.002 | 0.010 | 5,500 | +3.1% | 1.3 | 0.005 | 0.057 |
| C at 1.5+ | +5.7% | 0.004 | 0.035 | 1,151 | +5.4% | 2.6 | 0.021 | 0.150 |

- Corrected C at 1.0+: one-test p = 0.005; **allowing for nine tries, p = 0.057**. On the original data the same figures were 0.002 and 0.010, so the matching defect made the evidence look stronger than it is.
- Lower bound on the return of C at 1.0+: +1.0% as a single test (one-sided 95%), **-0.1% after allowing for selection**.
- Winner's curse: in resamples the best-of-nine return overstates that combination's own long-run return by about 2.0 points on average, mostly because the small 1.5+ cells swing widely.
- This covers the nine combinations only. Choices made earlier in the research (the factor list, the shrinkage weight, dropping the first season) are not counted and would widen the uncertainty further.

## 10. Distance from the closing line (historical)

Variant C's signal does not use the line, so the same games can be graded at an earlier number. Openers exist for 2018–19 to 2020–21 (SBR), part of 2024–25 and 2025–26 (CBBD providers); nothing for 2021–22 to 2023–24. CLV here is points the line moved toward the model's side between open and close.

| Seasons | Signal | Games | At the opener | Win rate | Return | At the close | Win rate | Return | Avg CLV | Moved toward / away |
|---|---|---|---|---|---|---|---|---|---|---|
| 2019-2021 (SBR opener) | 1.0+ | 1,924 | 1,045–833–46 | 55.6% | +6.1% | 1,023–872–29 | 54.0% | +3.0% | +0.47 | 54% / 28% |
| 2019-2021 (SBR opener) | 1.5+ | 405 | 239–157–9 | 60.4% | +14.9% | 229–173–3 | 57.0% | +8.7% | +0.60 | 61% / 23% |
| 2019-2021 (SBR opener) | 0.5-1.0 | 4,294 | 2,202–2,014–78 | 52.2% | -0.3% | 2,166–2,061–67 | 51.2% | -2.1% | +0.26 | 48% / 33% |
| 2025 (partial, CBBD provider opener) | 1.0+ | 272 | 163–109 | 59.9% | +14.4% | 158–114 | 58.1% | +10.9% | +0.31 | 40% / 23% |
| 2025 (partial, CBBD provider opener) | 1.5+ | 63 | 36–27 | 57.1% | +9.1% | 35–28 | 55.6% | +6.1% | +0.35 | 38% / 17% |
| 2025 (partial, CBBD provider opener) | 0.5-1.0 | 561 | 303–258 | 54.0% | +3.1% | 299–262 | 53.3% | +1.8% | +0.18 | 36% / 23% |
| 2026 (CBBD provider opener) | 1.0+ | 800 | 400–394–6 | 50.4% | -3.8% | 392–403–5 | 49.3% | -5.8% | +0.67 | 65% / 22% |
| 2026 (CBBD provider opener) | 1.5+ | 181 | 91–88–2 | 50.8% | -2.9% | 85–95–1 | 47.2% | -9.8% | +0.86 | 69% / 18% |
| 2026 (CBBD provider opener) | 0.5-1.0 | 1,665 | 861–794–10 | 52.0% | -0.7% | 836–826–3 | 50.3% | -4.0% | +0.30 | 53% / 33% |
| all with an opener | 1.0+ | 2,996 | 1,608–1,336–52 | 54.6% | +4.2% | 1,573–1,389–34 | 53.1% | +1.4% | +0.51 | 56% / 26% |
| all with an opener | 1.5+ | 649 | 366–272–11 | 57.4% | +9.4% | 349–296–4 | 54.1% | +3.3% | +0.65 | 61% / 21% |
| all with an opener | 0.5-1.0 | 6,520 | 3,366–3,066–88 | 52.3% | -0.1% | 3,301–3,149–70 | 51.2% | -2.3% | +0.26 | 48% / 32% |

- For each point of signal the closing line moves 0.38 points (± 0.02) toward the model. The market is absorbing the same information between open and close.
- The signal's slope against the opener's error is 1.00 (± 0.11); against the close it is 0.62 (± 0.11). About 40% of the signal's value is gone by the close.
- By how the line moved (1.0+ games with an opener, graded at the close):

| Line movement | W–L–P | Win rate | Return |
|---|---|---|---|
| moved toward model 1+ | 613–571–12 | 51.8% | -1.1% |
| moved toward 0.5 | 237–228–5 | 51.0% | -2.7% |
| no move | 307–229–9 | 57.3% | +9.2% |
| moved against 0.5 | 179–139–3 | 56.3% | +7.4% |
| moved against 1+ | 237–222–5 | 51.6% | -1.4% |

When the market moved a full point toward the model, nothing was left at the close. The profitable cells are the ones where the line did not move or moved slightly away. In 2025–26 the line moved toward the model more than in any earlier period (+0.67 points, 65% of games) and the model lost even at the opener (400–394).

## Limits

- Flat −110 pricing. Real FanDuel prices on the forward leans so far average close to that (break-even between 52.3% and 52.8% depending on the record), but individual prices range from about −122 to +100.
- Closing lines for 2023–24 and 2024–25 come from one provider whose stored spreads are never whole numbers; in 2025–26 two providers are averaged, so 43% of "closes" sit on a quarter point. Compared with a second provider on the same games the half-point differences run both ways about equally, so this adds noise rather than bias, but it cannot be fully checked from local data. Grading 2025–26 against each provider alone gives 345–349–20 and 313–326.
- No opener for three of the eight seasons.
- Eight seasons is eight draws. Season-level ranges all include break-even.
- Changed files for this part: new `audit/core.py`, `audit/backtest.py`, `audit/strict.py`, `audit/alpha_multi.py`, `audit/distance.py`. Original study code and reports are unchanged.

## Reproduce

All commands run from the audit worktree (`/home/user/BB_audit`, local branch `audit/spread-v1`, started from commit `1aa9d70cf115ba8ce3d0eebf67512882c3c0cd8d`). They read existing local files only and make no network calls.

```
python3 audit/reproduce_original.py     # rerun the original builder and study, compare with stored and published numbers
python3 src/build_spreads_v2.py         # corrected matching -> private corrected table
python3 audit/match_audit.py            # original matcher traced, compared with corrected, by season
python3 audit/backtest.py               # nine combinations on original and corrected data, with the decomposition
python3 audit/strict.py                 # strict walk-forward (about 11 minutes)
python3 audit/alpha_multi.py            # alpha audit and best-of-nine uncertainty
python3 audit/diagnosis.py              # 2025-26 diagnosis
python3 audit/distance.py               # opening line against closing line
python3 audit/forward_replay.py         # replay the private quote archive through the shared selection and ledger
python3 audit/forward_distance.py       # forward leans graded at lines from different hours before tip
python3 audit/write_reports.py          # these reports
python3 -m pytest tests -q              # 73 passed, 1 expected failure (the test that documents the original defect)
python3 frozen/spread_v1/check.py && python3 frozen/v1/check.py
```

Game-level audit trails are in ignored private storage, `data/raw/audit/` (start manifest with file hashes, original and corrected tables, match and quarantine tables, every scored frame, result files, the replayed ledger). Nothing in this report is game-level.
