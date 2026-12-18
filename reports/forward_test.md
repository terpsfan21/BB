# Frozen v1 forward test, season 2026-27

Generated 2026-12-18 21:25 UTC. Log rows: 6585; prospective 5811, reconstruction 774.

## Prospective predictions

Settled games: 1170; with a DraftKings close: 1169; flagged bets (|signal| >= 1.5): 220; overtime games: 72.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    220 |   53.6 | 47.0-60.1 |                    2.2 | -10.4 to 14.8 |
| DK close                            |         1.5 |    220 |   50.9 | 44.3-57.4 |                   -3   | -15.6 to 9.7  |
| first DK line seen after prediction |         1.5 |    217 |   53   | 46.4-59.5 |                    1.3 | -11.4 to 14.0 |

Closing-line value on flagged bets taken at the DK open: mean +1.14 pts; line moved toward the bet 60%, against 26%, unchanged 13%.

All lined games: MAE of the close 13.05; MAE of close + signal 13.10; corr(signal, actual - close) -0.014; corr(signal, close - open) +0.236; calibration slope of (actual - close) on signal -0.21 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

