# Play-by-play factors: discovery results

Plan and definitions: docs/PBP_TEST.md (committed before these numbers existed).

## Coverage

|   season |   games with a close |   with play-by-play factors |   with an opener too |
|---------:|---------------------:|----------------------------:|---------------------:|
|     2018 |                 3779 |                        3033 |                 2999 |
|     2019 |                 5110 |                        3578 |                 3535 |
|     2020 |                 4893 |                        3430 |                 3416 |
|     2021 |                 3696 |                        2315 |                 2289 |
|     2022 |                 4925 |                        3383 |                    0 |

## Slopes (points of total per 1 SD of the factor; season fixed effects, date-clustered)

| part      | factor       |     n |   slope_close |      t |     p |   slope_given_v1_signal |   t_given |   n_open |   slope_open |   t_open |   q_bh |
|:----------|:-------------|------:|--------------:|-------:|------:|------------------------:|----------:|---------:|-------------:|---------:|-------:|
| discovery | apl_off      | 15739 |        -0.122 | -0.889 | 0.374 |                   0.049 |     0.314 |    12239 |       -0.242 |   -1.552 |  0.748 |
| discovery | apl_def      | 15739 |         0.345 |  2.549 | 0.011 |                   0.382 |     2.535 |    12239 |        0.236 |    1.573 |  0.065 |
| discovery | trans_off    | 15739 |         0.119 |  0.667 | 0.505 |                  -0.007 |    -0.039 |    12239 |        0.196 |    0.948 |  0.757 |
| discovery | trans_def    | 15739 |        -0.212 | -1.057 | 0.29  |                  -0.467 |    -2.513 |    12239 |       -0.081 |   -0.349 |  0.697 |
| discovery | steal_start  | 15739 |        -0.448 | -1.342 | 0.18  |                  -0.246 |    -0.794 |    12239 |       -0.419 |   -1.232 |  0.539 |
| discovery | garb_ppp     | 15739 |        -0.056 | -0.432 | 0.666 |                  -0.171 |    -1.187 |    12239 |        0.108 |    0.74  |  0.799 |
| discovery | garb_pace    | 15739 |        -0.328 | -2.324 | 0.02  |                  -0.352 |    -2.233 |    12239 |       -0.332 |   -2.045 |  0.08  |
| discovery | stall        | 15739 |         0.104 |  0.762 | 0.446 |                  -0.046 |    -0.311 |    12239 |        0.136 |    0.881 |  0.757 |
| discovery | late2        | 15739 |        -0.449 | -2.99  | 0.003 |                  -0.597 |    -3.65  |    12239 |       -0.648 |   -3.854 |  0.034 |
| discovery | h2_share     | 15739 |        -0.024 | -0.173 | 0.863 |                  -0.098 |    -0.645 |    12239 |       -0.103 |   -0.674 |  0.868 |
| discovery | trans_match  | 15739 |         0.033 |  0.166 | 0.868 |                  -0.214 |    -1.134 |    12239 |        0.173 |    0.753 |  0.868 |
| discovery | blowout_garb | 15548 |        -0.06  | -0.47  | 0.638 |                  -0.033 |    -0.235 |    12051 |        0.037 |    0.251 |  0.799 |

Discovery factors passing a 10% false-discovery rate: ['apl_def', 'garb_pace', 'late2']

## Per-season slopes against the close

| factor       |   2018 |   2019 |   2020 |   2021 |   2022 |
|:-------------|-------:|-------:|-------:|-------:|-------:|
| apl_off      | -0.315 |  0.144 | -0.214 | -0.269 | -0.049 |
| apl_def      |  0.761 |  0.26  |  0.146 |  0.044 |  0.432 |
| trans_off    |  0.52  | -0.222 | -0.059 |  0.123 |  0.191 |
| trans_def    | -0.457 | -0.248 |  0.064 | -0.087 | -0.064 |
| steal_start  | -0.224 | -0.412 | -0.176 |  0.134 |  0.05  |
| garb_ppp     |  0.208 |  0.122 | -0.182 | -0.055 | -0.361 |
| garb_pace    | -0.225 | -0.276 | -0.384 | -0.433 | -0.347 |
| stall        |  0.615 |  0.023 | -0.15  |  0.321 | -0.109 |
| late2        | -0.173 | -0.105 | -0.396 | -1.105 | -0.609 |
| h2_share     |  0.269 | -0.252 | -0.156 | -0.067 |  0.14  |
| trans_match  |  0.253 | -0.254 | -0     |  0.059 |  0.126 |
| blowout_garb | -0.229 | -0.135 |  0.023 |  0.294 | -0.112 |

## Correlation of each factor with the v1 signal and with Torvik's projected tempo

|              |   corr_v1_signal |   corr_projected_possessions |
|:-------------|-----------------:|-----------------------------:|
| apl_off      |           -0.17  |                       -0.843 |
| apl_def      |           -0.15  |                       -0.491 |
| trans_off    |            0.047 |                        0.272 |
| trans_def    |            0.229 |                        0.04  |
| steal_start  |           -0.012 |                       -0.179 |
| garb_ppp     |            0.07  |                        0.059 |
| garb_pace    |           -0     |                        0.076 |
| stall        |            0.017 |                       -0.003 |
| late2        |            0.092 |                        0.122 |
| h2_share     |            0.001 |                       -0.073 |
| trans_match  |            0.152 |                        0.188 |
| blowout_garb |            0.014 |                        0.071 |

