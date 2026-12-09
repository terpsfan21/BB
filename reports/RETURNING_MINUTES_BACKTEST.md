# Returning-minutes preseason prior

Same scoring model, game-day cutoffs and fixed ridge penalties as the independent baseline. The preseason prior centers each team's offensive and defensive effect on its previous season-end effect multiplied by its returning share of last season's minutes. Pace, national intercepts and home-court treatment are unchanged. The flat 50% control carries forward the same team effects without using the size of each team's returning share. A missing returning share or missing past team effect gives zero carryover in the affected model. The first archived season trains prior effects only. As current-season games accumulate, they outweigh the prior.

Historical roster membership was reconstructed from season player files. The minutes in the numerator come from the previous season, but the current-season player list is not a verified opening-night roster snapshot. This is a retrospective sensitivity test and needs forward replication with dated preseason rosters.

Totals are compared on identical games with all benchmarks present, across 2015–16 through 2025–26. Close is SBR or the archive's ESPN multi-book closing proxy. Torvik is the frozen pregame forecast. Margins are against Torvik because the archive lacks signed closing spreads. Positive bias means the forecast is high.

## Totals on matched games

| Sample          | Forecast                |   Games |   MAE |   RMSE |   Bias |
|:----------------|:------------------------|--------:|------:|-------:|-------:|
| Full season     | Baseline                |   50997 | 13.82 |  17.54 |  -0.74 |
| Full season     | Flat 50% prior          |   50997 | 13.77 |  17.47 |  -0.72 |
| Full season     | Returning-minutes prior |   50997 | 13.77 |  17.47 |  -0.72 |
| Full season     | Torvik                  |   50997 | 13.70 |  17.40 |  -0.75 |
| Full season     | Close                   |   50997 | 13.36 |  16.97 |  -0.74 |
| November        | Baseline                |    9646 | 14.65 |  18.62 |  -0.53 |
| November        | Flat 50% prior          |    9646 | 14.51 |  18.44 |  -0.49 |
| November        | Returning-minutes prior |    9646 | 14.51 |  18.44 |  -0.50 |
| November        | Torvik                  |    9646 | 13.98 |  17.78 |   0.20 |
| November        | Close                   |    9646 | 13.61 |  17.31 |  -0.28 |
| 2022–23 onward  | Baseline                |   21142 | 13.74 |  17.37 |  -0.82 |
| 2022–23 onward  | Flat 50% prior          |   21142 | 13.69 |  17.32 |  -0.82 |
| 2022–23 onward  | Returning-minutes prior |   21142 | 13.70 |  17.32 |  -0.82 |
| 2022–23 onward  | Torvik                  |   21142 | 13.59 |  17.26 |  -1.15 |
| 2022–23 onward  | Close                   |   21142 | 13.22 |  16.78 |  -0.88 |
| Recent November | Baseline                |    4515 | 14.49 |  18.23 |  -0.47 |
| Recent November | Flat 50% prior          |    4515 | 14.34 |  18.10 |  -0.45 |
| Recent November | Returning-minutes prior |    4515 | 14.36 |  18.10 |  -0.46 |
| Recent November | Torvik                  |    4515 | 13.75 |  17.47 |  -0.46 |
| Recent November | Close                   |    4515 | 13.37 |  16.95 |  -0.51 |

Changes below are MAE with the returning-minutes prior minus benchmark MAE. Negative means improvement. Intervals resample game dates within each season and are descriptive.

- Full season vs. Baseline: 50,997 games, -0.05 points (95% date-block interval -0.06 to -0.04).
- Full season vs. Flat 50% prior: 50,997 games, +0.00 points (95% date-block interval -0.00 to +0.01).
- Full season vs. Torvik: 50,997 games, +0.07 points (95% date-block interval +0.03 to +0.11).
- Full season vs. Close: 50,997 games, +0.41 points (95% date-block interval +0.38 to +0.45).
- November vs. Baseline: 9,646 games, -0.14 points (95% date-block interval -0.18 to -0.10).
- November vs. Flat 50% prior: 9,646 games, +0.01 points (95% date-block interval -0.01 to +0.02).
- November vs. Torvik: 9,646 games, +0.54 points (95% date-block interval +0.43 to +0.65).
- November vs. Close: 9,646 games, +0.90 points (95% date-block interval +0.80 to +1.01).

## Matched totals by season

| Sample   | Forecast                |   Games |   MAE |   RMSE |   Bias |
|:---------|:------------------------|--------:|------:|-------:|-------:|
| 2016     | Baseline                |    3742 | 14.08 |  17.95 |  -1.04 |
| 2016     | Flat 50% prior          |    3742 | 14.04 |  17.88 |  -0.99 |
| 2016     | Returning-minutes prior |    3742 | 14.04 |  17.89 |  -1.01 |
| 2016     | Torvik                  |    3742 | 13.90 |  17.70 |  -1.08 |
| 2016     | Close                   |    3742 | 13.73 |  17.41 |  -0.78 |
| 2017     | Baseline                |    3710 | 13.83 |  17.66 |  -0.92 |
| 2017     | Flat 50% prior          |    3710 | 13.78 |  17.57 |  -0.85 |
| 2017     | Returning-minutes prior |    3710 | 13.78 |  17.56 |  -0.85 |
| 2017     | Torvik                  |    3710 | 13.67 |  17.36 |  -0.41 |
| 2017     | Close                   |    3710 | 13.38 |  17.08 |  -0.65 |
| 2018     | Baseline                |    3779 | 14.19 |  18.12 |  -0.68 |
| 2018     | Flat 50% prior          |    3779 | 14.11 |  18.01 |  -0.58 |
| 2018     | Returning-minutes prior |    3779 | 14.10 |  18.00 |  -0.59 |
| 2018     | Torvik                  |    3779 | 14.01 |  17.93 |  -0.49 |
| 2018     | Close                   |    3779 | 13.70 |  17.53 |  -1.05 |
| 2019     | Baseline                |    5110 | 14.08 |  17.87 |   0.24 |
| 2019     | Flat 50% prior          |    5110 | 14.01 |  17.76 |   0.24 |
| 2019     | Returning-minutes prior |    5110 | 14.00 |  17.76 |   0.24 |
| 2019     | Torvik                  |    5110 | 14.03 |  17.76 |   0.96 |
| 2019     | Close                   |    5110 | 13.62 |  17.29 |  -0.03 |
| 2020     | Baseline                |    4893 | 13.77 |  17.41 |  -1.18 |
| 2020     | Flat 50% prior          |    4893 | 13.71 |  17.34 |  -1.19 |
| 2020     | Returning-minutes prior |    4893 | 13.71 |  17.34 |  -1.19 |
| 2020     | Torvik                  |    4893 | 13.73 |  17.31 |  -0.90 |
| 2020     | Close                   |    4893 | 13.40 |  16.88 |  -0.74 |
| 2021     | Baseline                |    3696 | 13.77 |  17.40 |  -0.29 |
| 2021     | Flat 50% prior          |    3696 | 13.73 |  17.33 |  -0.28 |
| 2021     | Returning-minutes prior |    3696 | 13.73 |  17.32 |  -0.28 |
| 2021     | Torvik                  |    3696 | 13.59 |  17.16 |  -0.83 |
| 2021     | Close                   |    3696 | 13.25 |  16.72 |  -0.57 |
| 2022     | Baseline                |    4925 | 13.50 |  17.30 |  -0.97 |
| 2022     | Flat 50% prior          |    4925 | 13.49 |  17.27 |  -0.97 |
| 2022     | Returning-minutes prior |    4925 | 13.48 |  17.27 |  -0.97 |
| 2022     | Torvik                  |    4925 | 13.54 |  17.31 |  -0.82 |
| 2022     | Close                   |    4925 | 13.19 |  16.87 |  -0.75 |
| 2023     | Baseline                |    5267 | 13.63 |  17.21 |  -1.66 |
| 2023     | Flat 50% prior          |    5267 | 13.58 |  17.16 |  -1.66 |
| 2023     | Returning-minutes prior |    5267 | 13.58 |  17.15 |  -1.67 |
| 2023     | Torvik                  |    5267 | 13.51 |  17.04 |  -1.31 |
| 2023     | Close                   |    5267 | 13.17 |  16.61 |  -1.36 |
| 2024     | Baseline                |    5262 | 13.73 |  17.43 |  -1.11 |
| 2024     | Flat 50% prior          |    5262 | 13.70 |  17.39 |  -1.11 |
| 2024     | Returning-minutes prior |    5262 | 13.71 |  17.39 |  -1.12 |
| 2024     | Torvik                  |    5262 | 13.60 |  17.30 |  -1.26 |
| 2024     | Close                   |    5262 | 13.23 |  16.85 |  -0.95 |
| 2025     | Baseline                |    5282 | 13.39 |  17.08 |  -0.50 |
| 2025     | Flat 50% prior          |    5282 | 13.31 |  17.00 |  -0.49 |
| 2025     | Returning-minutes prior |    5282 | 13.32 |  17.01 |  -0.50 |
| 2025     | Torvik                  |    5282 | 13.21 |  16.98 |  -1.05 |
| 2025     | Close                   |    5282 | 12.87 |  16.49 |  -0.68 |
| 2026     | Baseline                |    5331 | 14.22 |  17.76 |  -0.00 |
| 2026     | Flat 50% prior          |    5331 | 14.16 |  17.71 |  -0.00 |
| 2026     | Returning-minutes prior |    5331 | 14.18 |  17.72 |  -0.00 |
| 2026     | Torvik                  |    5331 | 14.04 |  17.71 |  -0.99 |
| 2026     | Close                   |    5331 | 13.60 |  17.14 |  -0.55 |

## Scoring margins on matched games

| Sample      | Forecast                |   Games |   MAE |   RMSE |   Bias |
|:------------|:------------------------|--------:|------:|-------:|-------:|
| Full season | Baseline                |   59897 |  9.77 |  12.53 |   1.22 |
| Full season | Flat 50% prior          |   59897 |  9.34 |  11.92 |   0.88 |
| Full season | Returning-minutes prior |   59897 |  9.36 |  11.96 |   0.90 |
| Full season | Torvik                  |   59897 |  8.96 |  11.36 |   0.42 |
| November    | Baseline                |   11436 | 11.83 |  15.25 |  -0.31 |
| November    | Flat 50% prior          |   11436 | 10.71 |  13.77 |  -0.36 |
| November    | Returning-minutes prior |   11436 | 10.79 |  13.88 |  -0.36 |
| November    | Torvik                  |   11436 |  9.40 |  11.94 |  -0.26 |
