# Frozen v1 forward test, season 2026-27

Generated 2026-12-02 10:23 UTC. Log rows: 3730; prospective 2956, reconstruction 774.

## Prospective predictions

Settled games: 574; with a DraftKings close: 305; flagged bets (|signal| >= 1.5): 59; overtime games: 39.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     59 |   55.9 | 43.3-67.8 |                    6.5 | -17.8 to 30.9 |
| DK close                            |         1.5 |     59 |   49.2 | 36.8-61.6 |                   -6.5 | -31.0 to 18.0 |
| first DK line seen after prediction |         1.5 |    104 |   55.8 | 46.2-64.9 |                    6.7 | -11.7 to 25.0 |

Closing-line value on flagged bets taken at the DK open: mean +1.37 pts; line moved toward the bet 61%, against 20%, unchanged 19%.

All lined games: MAE of the close 13.18; MAE of close + signal 13.20; corr(signal, actual - close) +0.088; corr(signal, close - open) +0.297; calibration slope of (actual - close) on signal +1.36 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

