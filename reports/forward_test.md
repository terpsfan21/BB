# Frozen v1 forward test, season 2026-27

Generated 2026-12-16 21:24 UTC. Log rows: 6112; prospective 5338, reconstruction 774.

## Prospective predictions

Settled games: 1113; with a DraftKings close: 1112; flagged bets (|signal| >= 1.5): 208; overtime games: 67.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    208 |   52.4 | 45.6-59.1 |                   -0.1 | -13.1 to 12.8 |
| DK close                            |         1.5 |    208 |   49.5 | 42.8-56.3 |                   -5.7 | -18.6 to 7.3  |
| first DK line seen after prediction |         1.5 |    205 |   51.7 | 44.9-58.5 |                   -1.2 | -14.3 to 11.9 |

Closing-line value on flagged bets taken at the DK open: mean +1.15 pts; line moved toward the bet 61%, against 26%, unchanged 13%.

All lined games: MAE of the close 13.03; MAE of close + signal 13.09; corr(signal, actual - close) -0.018; corr(signal, close - open) +0.238; calibration slope of (actual - close) on signal -0.28 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

