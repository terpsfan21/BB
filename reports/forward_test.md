# Frozen v1 forward test, season 2026-27

Generated 2026-12-23 10:24 UTC. Log rows: 6808; prospective 6034, reconstruction 774.

## Prospective predictions

Settled games: 1437; with a DraftKings close: 1436; flagged bets (|signal| >= 1.5): 265; overtime games: 84.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    265 |   51.7 | 45.7-57.6 |                   -1.5 | -13.0 to 10.0 |
| DK close                            |         1.5 |    265 |   49.1 | 43.1-55.0 |                   -6.5 | -18.0 to 5.0  |
| first DK line seen after prediction |         1.5 |    261 |   51.3 | 45.3-57.3 |                   -1.9 | -13.5 to 9.8  |

Closing-line value on flagged bets taken at the DK open: mean +1.01 pts; line moved toward the bet 57%, against 26%, unchanged 17%.

All lined games: MAE of the close 13.14; MAE of close + signal 13.20; corr(signal, actual - close) -0.022; corr(signal, close - open) +0.216; calibration slope of (actual - close) on signal -0.34 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

