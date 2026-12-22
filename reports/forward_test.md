# Frozen v1 forward test, season 2026-27

Generated 2026-12-22 21:24 UTC. Log rows: 6799; prospective 6025, reconstruction 774.

## Prospective predictions

Settled games: 1371; with a DraftKings close: 1370; flagged bets (|signal| >= 1.5): 253; overtime games: 81.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    253 |   52.2 | 46.0-58.3 |                   -0.6 | -12.3 to 11.2 |
| DK close                            |         1.5 |    253 |   49.8 | 43.7-55.9 |                   -5.1 | -16.9 to 6.7  |
| first DK line seen after prediction |         1.5 |    249 |   51.8 | 45.6-57.9 |                   -1   | -12.9 to 10.9 |

Closing-line value on flagged bets taken at the DK open: mean +1.00 pts; line moved toward the bet 57%, against 27%, unchanged 16%.

All lined games: MAE of the close 13.16; MAE of close + signal 13.21; corr(signal, actual - close) -0.014; corr(signal, close - open) +0.221; calibration slope of (actual - close) on signal -0.21 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

