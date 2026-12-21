# Frozen v1 forward test, season 2026-27

Generated 2026-12-21 17:11 UTC. Log rows: 6715; prospective 5941, reconstruction 774.

## Prospective predictions

Settled games: 1315; with a DraftKings close: 1314; flagged bets (|signal| >= 1.5): 241; overtime games: 81.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    241 |   52.3 | 46.0-58.5 |                   -0.4 | -12.4 to 11.6 |
| DK close                            |         1.5 |    241 |   49.8 | 43.5-56.1 |                   -5.1 | -17.2 to 7.0  |
| first DK line seen after prediction |         1.5 |    238 |   51.7 | 45.4-58.0 |                   -1.2 | -13.4 to 10.9 |

Closing-line value on flagged bets taken at the DK open: mean +1.05 pts; line moved toward the bet 59%, against 27%, unchanged 15%.

All lined games: MAE of the close 13.18; MAE of close + signal 13.23; corr(signal, actual - close) -0.019; corr(signal, close - open) +0.222; calibration slope of (actual - close) on signal -0.29 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

