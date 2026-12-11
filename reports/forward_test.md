# Frozen v1 forward test, season 2026-27

Generated 2026-12-11 21:24 UTC. Log rows: 5227; prospective 4453, reconstruction 774.

## Prospective predictions

Settled games: 936; with a DraftKings close: 935; flagged bets (|signal| >= 1.5): 184; overtime games: 53.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    184 |   52.7 | 45.5-59.8 |                    0.4 | -13.4 to 14.2 |
| DK close                            |         1.5 |    184 |   50.5 | 43.4-57.7 |                   -3.7 | -17.5 to 10.1 |
| first DK line seen after prediction |         1.5 |    182 |   52.7 | 45.5-59.9 |                    0.9 | -13.0 to 14.8 |

Closing-line value on flagged bets taken at the DK open: mean +1.17 pts; line moved toward the bet 60%, against 26%, unchanged 14%.

All lined games: MAE of the close 12.92; MAE of close + signal 12.98; corr(signal, actual - close) -0.010; corr(signal, close - open) +0.229; calibration slope of (actual - close) on signal -0.15 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

