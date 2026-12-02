# Frozen v1 forward test, season 2026-27

Generated 2026-12-02 21:24 UTC. Log rows: 3733; prospective 2959, reconstruction 774.

## Prospective predictions

Settled games: 576; with a DraftKings close: 356; flagged bets (|signal| >= 1.5): 71; overtime games: 39.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     71 |   56.3 | 44.8-67.3 |                    7.6 | -14.6 to 29.8 |
| DK close                            |         1.5 |     71 |   50.7 | 39.3-62.0 |                   -3.5 | -25.8 to 18.8 |
| first DK line seen after prediction |         1.5 |    104 |   55.8 | 46.2-64.9 |                    6.7 | -11.7 to 25.0 |

Closing-line value on flagged bets taken at the DK open: mean +1.31 pts; line moved toward the bet 61%, against 23%, unchanged 17%.

All lined games: MAE of the close 13.20; MAE of close + signal 13.18; corr(signal, actual - close) +0.111; corr(signal, close - open) +0.297; calibration slope of (actual - close) on signal +1.69 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

