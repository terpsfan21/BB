# Independent team ratings v1 walk-forward backtest

**65,396** Division I games from season ending years 2015–2026. A game's forecast uses only earlier dates in its season. The national scoring and pace intercept priors use the previous season's results, with fixed defaults for the first season. Team effects start at zero each season. The baseline uses equal game weights, fixed ridge penalties and no sportsbook or Torvik inputs.

Total and margin errors use final scores including overtime. Projected points use regulation-length pace. Positive bias means the forecast is high. For margins, positive means the second-listed team outscores the first.

Torvik is the archived pregame projection, never the later recomputed projection. The closing-total benchmark is the repository's SBR close or ESPN multi-book closing proxy. The archive has no reliable signed closing spread, so the margin comparison is against Torvik only.

## Totals on the common model, Torvik and close sample

| Sample   | Forecast    |   Games |   MAE |   RMSE |   Bias |
|:---------|:------------|--------:|------:|-------:|-------:|
| All      | Our ratings |   54004 | 13.82 |  17.53 |  -0.76 |
| All      | Torvik      |   54004 | 13.71 |  17.41 |  -0.73 |
| All      | Close       |   54004 | 13.37 |  16.98 |  -0.74 |
| November | Our ratings |    9894 | 14.66 |  18.64 |  -0.51 |
| November | Torvik      |    9894 | 14.02 |  17.84 |   0.37 |
| November | Close       |    9894 | 13.62 |  17.33 |  -0.21 |
| Neutral  | Our ratings |    7090 | 13.81 |  17.50 |   0.98 |
| Neutral  | Torvik      |    7090 | 13.67 |  17.32 |   0.91 |
| Neutral  | Close       |    7090 | 13.31 |  16.88 |  -0.04 |
| espn     | Our ratings |   26537 | 13.71 |  17.37 |  -0.86 |
| espn     | Torvik      |   26537 | 13.60 |  17.28 |  -1.09 |
| espn     | Close       |   26537 | 13.23 |  16.81 |  -0.87 |
| sbr      | Our ratings |   27467 | 13.92 |  17.69 |  -0.66 |
| sbr      | Torvik      |   27467 | 13.82 |  17.53 |  -0.38 |
| sbr      | Close       |   27467 | 13.50 |  17.13 |  -0.61 |

Paired MAE difference, our ratings minus Torvik: 54,004 games, +0.11 points (95% date-block interval +0.06 to +0.15).

Paired MAE difference, our ratings minus close: 54,004 games, +0.45 points (95% date-block interval +0.41 to +0.49).

### Totals by season on the common sample

| Sample   | Forecast    |   Games |   MAE |   RMSE |   Bias |
|:---------|:------------|--------:|------:|-------:|-------:|
| 2015     | Our ratings |    3007 | 13.71 |  17.42 |  -1.07 |
| 2015     | Torvik      |    3007 | 13.81 |  17.46 |  -0.28 |
| 2015     | Close       |    3007 | 13.50 |  17.09 |  -0.74 |
| 2016     | Our ratings |    3742 | 14.08 |  17.95 |  -1.04 |
| 2016     | Torvik      |    3742 | 13.90 |  17.70 |  -1.08 |
| 2016     | Close       |    3742 | 13.73 |  17.41 |  -0.78 |
| 2017     | Our ratings |    3710 | 13.83 |  17.66 |  -0.92 |
| 2017     | Torvik      |    3710 | 13.67 |  17.36 |  -0.41 |
| 2017     | Close       |    3710 | 13.38 |  17.08 |  -0.65 |
| 2018     | Our ratings |    3779 | 14.19 |  18.12 |  -0.68 |
| 2018     | Torvik      |    3779 | 14.01 |  17.93 |  -0.49 |
| 2018     | Close       |    3779 | 13.70 |  17.53 |  -1.05 |
| 2019     | Our ratings |    5110 | 14.08 |  17.87 |   0.24 |
| 2019     | Torvik      |    5110 | 14.03 |  17.76 |   0.96 |
| 2019     | Close       |    5110 | 13.62 |  17.29 |  -0.03 |
| 2020     | Our ratings |    4893 | 13.77 |  17.41 |  -1.18 |
| 2020     | Torvik      |    4893 | 13.73 |  17.31 |  -0.90 |
| 2020     | Close       |    4893 | 13.40 |  16.88 |  -0.74 |
| 2021     | Our ratings |    3696 | 13.77 |  17.40 |  -0.29 |
| 2021     | Torvik      |    3696 | 13.59 |  17.16 |  -0.83 |
| 2021     | Close       |    3696 | 13.25 |  16.72 |  -0.57 |
| 2022     | Our ratings |    4925 | 13.50 |  17.30 |  -0.97 |
| 2022     | Torvik      |    4925 | 13.54 |  17.31 |  -0.82 |
| 2022     | Close       |    4925 | 13.19 |  16.87 |  -0.75 |
| 2023     | Our ratings |    5267 | 13.63 |  17.21 |  -1.66 |
| 2023     | Torvik      |    5267 | 13.51 |  17.04 |  -1.31 |
| 2023     | Close       |    5267 | 13.17 |  16.61 |  -1.36 |
| 2024     | Our ratings |    5262 | 13.73 |  17.43 |  -1.11 |
| 2024     | Torvik      |    5262 | 13.60 |  17.30 |  -1.26 |
| 2024     | Close       |    5262 | 13.23 |  16.85 |  -0.95 |
| 2025     | Our ratings |    5282 | 13.39 |  17.08 |  -0.50 |
| 2025     | Torvik      |    5282 | 13.21 |  16.98 |  -1.05 |
| 2025     | Close       |    5282 | 12.87 |  16.49 |  -0.68 |
| 2026     | Our ratings |    5331 | 14.22 |  17.76 |  -0.00 |
| 2026     | Torvik      |    5331 | 14.04 |  17.71 |  -0.99 |
| 2026     | Close       |    5331 | 13.60 |  17.14 |  -0.55 |

### Totals on all games with archived Torvik totals

| Sample   | Forecast    |   Games |   MAE |   RMSE |   Bias |
|:---------|:------------|--------:|------:|-------:|-------:|
| All      | Our ratings |   65392 | 13.60 |  17.28 |  -0.71 |
| All      | Torvik      |   65392 | 13.55 |  17.21 |  -0.61 |

## Scoring margin vs. Torvik

| Sample   | Forecast    |   Games |   MAE |   RMSE |   Bias |
|:---------|:------------|--------:|------:|-------:|-------:|
| All      | Our ratings |   65392 |  9.73 |  12.48 |   1.20 |
| All      | Torvik      |   65392 |  8.91 |  11.31 |   0.40 |
| 2015     | Our ratings |    5495 |  9.27 |  11.93 |   1.02 |
| 2015     | Torvik      |    5495 |  8.43 |  10.70 |   0.24 |
| 2016     | Our ratings |    5516 |  9.46 |  12.13 |   0.89 |
| 2016     | Torvik      |    5516 |  8.70 |  10.99 |   0.64 |
| 2017     | Our ratings |    5535 |  9.64 |  12.37 |   1.00 |
| 2017     | Torvik      |    5535 |  8.75 |  11.20 |   0.70 |
| 2018     | Our ratings |    5540 |  9.69 |  12.48 |   1.18 |
| 2018     | Torvik      |    5540 |  8.90 |  11.29 |   0.55 |
| 2019     | Our ratings |    5603 |  9.68 |  12.41 |   0.96 |
| 2019     | Torvik      |    5603 |  8.95 |  11.37 |   0.56 |
| 2020     | Our ratings |    5328 |  9.66 |  12.40 |   1.09 |
| 2020     | Torvik      |    5328 |  8.95 |  11.40 |  -0.01 |
| 2021     | Our ratings |    3944 | 10.25 |  13.09 |   1.47 |
| 2021     | Torvik      |    3944 |  9.33 |  11.81 |   0.04 |
| 2022     | Our ratings |    5475 |  9.58 |  12.28 |   1.33 |
| 2022     | Torvik      |    5475 |  8.83 |  11.25 |   0.43 |
| 2023     | Our ratings |    5714 |  9.66 |  12.31 |   0.95 |
| 2023     | Torvik      |    5714 |  8.96 |  11.32 |  -0.09 |
| 2024     | Our ratings |    5726 |  9.88 |  12.57 |   1.54 |
| 2024     | Torvik      |    5726 |  9.07 |  11.44 |   0.30 |
| 2025     | Our ratings |    5764 |  9.92 |  12.80 |   1.36 |
| 2025     | Torvik      |    5764 |  9.02 |  11.43 |   0.53 |
| 2026     | Our ratings |    5752 | 10.15 |  13.08 |   1.66 |
| 2026     | Torvik      |    5752 |  9.16 |  11.60 |   0.79 |

Paired MAE difference, our ratings minus Torvik: 65,392 games, +0.81 points (95% date-block interval +0.72 to +0.92).

## Direction against the closing total

Exploratory check at a fixed 1.5-point difference from the recorded close. Both models start from the same eligible games, then flag their own subsets. These counts do not establish that the benchmark quote was available to bet, and the table makes no claims about return after prices or execution.

| Source   | Forecast    |   Signals |   Wins |   Losses |   Pushes |   Win % ex. pushes |
|:---------|:------------|----------:|-------:|---------:|---------:|-------------------:|
| All      | Our ratings |     35721 |  17399 |    18013 |      309 |              49.13 |
| All      | Torvik      |     36545 |  17990 |    18231 |      324 |              49.67 |
| espn     | Our ratings |     17714 |   8570 |     9063 |       81 |              48.60 |
| espn     | Torvik      |     18255 |   8979 |     9195 |       81 |              49.41 |
| sbr      | Our ratings |     18007 |   8829 |     8950 |      228 |              49.66 |
| sbr      | Torvik      |     18290 |   9011 |     9036 |      243 |              49.93 |
