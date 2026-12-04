# Frozen v1 forward test, season 2026-27

Generated 2026-12-04 21:24 UTC. Log rows: 4158; prospective 3384, reconstruction 774.

## Prospective predictions

Settled games: 660; with a DraftKings close: 380; flagged bets (|signal| >= 1.5): 76; overtime games: 40.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     76 |   55.3 | 44.1-65.9 |                    5.5 | -16.0 to 27.0 |
| DK close                            |         1.5 |     76 |   51.3 | 40.3-62.2 |                   -2.4 | -23.9 to 19.1 |
| first DK line seen after prediction |         1.5 |    114 |   56.1 | 47.0-64.9 |                    7.3 | -10.2 to 24.8 |

Closing-line value on flagged bets taken at the DK open: mean +1.11 pts; line moved toward the bet 57%, against 26%, unchanged 17%.

All lined games: MAE of the close 12.98; MAE of close + signal 12.97; corr(signal, actual - close) +0.098; corr(signal, close - open) +0.275; calibration slope of (actual - close) on signal +1.49 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

