# Frozen v1 forward test, season 2026-27

Generated 2026-12-07 10:24 UTC. Log rows: 4624; prospective 3850, reconstruction 774.

## Prospective predictions

Settled games: 825; with a DraftKings close: 396; flagged bets (|signal| >= 1.5): 80; overtime games: 51.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     80 |   56.2 | 45.3-66.6 |                    7.3 | -13.6 to 28.2 |
| DK close                            |         1.5 |     80 |   52.5 | 41.7-63.1 |                   -0.1 | -21.1 to 20.8 |
| first DK line seen after prediction |         1.5 |    139 |   53.2 | 45.0-61.3 |                    1.8 | -14.1 to 17.8 |

Closing-line value on flagged bets taken at the DK open: mean +1.14 pts; line moved toward the bet 59%, against 25%, unchanged 16%.

All lined games: MAE of the close 13.01; MAE of close + signal 13.01; corr(signal, actual - close) +0.095; corr(signal, close - open) +0.286; calibration slope of (actual - close) on signal +1.45 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

