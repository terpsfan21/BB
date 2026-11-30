# Frozen v1 forward test, season 2026-27

Generated 2026-11-30 21:24 UTC. Log rows: 3216; prospective 2442, reconstruction 774.

## Prospective predictions

Settled games: 512; with a DraftKings close: 301; flagged bets (|signal| >= 1.5): 58; overtime games: 36.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     58 |   56.9 | 44.1-68.8 |                    8.4 | -16.1 to 32.9 |
| DK close                            |         1.5 |     58 |   50   | 37.5-62.5 |                   -4.9 | -29.6 to 19.8 |
| first DK line seen after prediction |         1.5 |     95 |   55.8 | 45.8-65.4 |                    6.7 | -12.5 to 25.8 |

Closing-line value on flagged bets taken at the DK open: mean +1.43 pts; line moved toward the bet 62%, against 19%, unchanged 19%.

All lined games: MAE of the close 13.12; MAE of close + signal 13.14; corr(signal, actual - close) +0.098; corr(signal, close - open) +0.300; calibration slope of (actual - close) on signal +1.52 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

