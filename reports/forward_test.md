# Frozen v1 forward test, season 2026-27

Generated 2026-12-23 21:24 UTC. Log rows: 6808; prospective 6034, reconstruction 774.

## Prospective predictions

Settled games: 1439; with a DraftKings close: 1438; flagged bets (|signal| >= 1.5): 266; overtime games: 84.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    266 |   51.9 | 45.9-57.8 |                   -1.1 | -12.6 to 10.3 |
| DK close                            |         1.5 |    266 |   49.2 | 43.3-55.2 |                   -6.1 | -17.6 to 5.3  |
| first DK line seen after prediction |         1.5 |    262 |   51.5 | 45.5-57.5 |                   -1.5 | -13.1 to 10.1 |

Closing-line value on flagged bets taken at the DK open: mean +1.00 pts; line moved toward the bet 57%, against 26%, unchanged 17%.

All lined games: MAE of the close 13.13; MAE of close + signal 13.20; corr(signal, actual - close) -0.021; corr(signal, close - open) +0.216; calibration slope of (actual - close) on signal -0.31 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

