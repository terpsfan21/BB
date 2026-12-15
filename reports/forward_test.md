# Frozen v1 forward test, season 2026-27

Generated 2026-12-15 21:24 UTC. Log rows: 5908; prospective 5134, reconstruction 774.

## Prospective predictions

Settled games: 1078; with a DraftKings close: 1077; flagged bets (|signal| >= 1.5): 207; overtime games: 67.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    207 |   52.7 | 45.9-59.3 |                    0.3 | -12.7 to 13.3 |
| DK close                            |         1.5 |    207 |   49.8 | 43.0-56.5 |                   -5.2 | -18.2 to 7.8  |
| first DK line seen after prediction |         1.5 |    204 |   52   | 45.1-58.7 |                   -0.7 | -13.8 to 12.4 |

Closing-line value on flagged bets taken at the DK open: mean +1.14 pts; line moved toward the bet 60%, against 26%, unchanged 14%.

All lined games: MAE of the close 13.04; MAE of close + signal 13.09; corr(signal, actual - close) -0.014; corr(signal, close - open) +0.233; calibration slope of (actual - close) on signal -0.21 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

