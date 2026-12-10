# Frozen v1 forward test, season 2026-27

Generated 2026-12-10 21:24 UTC. Log rows: 5049; prospective 4275, reconstruction 774.

## Prospective predictions

Settled games: 920; with a DraftKings close: 919; flagged bets (|signal| >= 1.5): 179; overtime games: 53.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    179 |   53.1 | 45.8-60.2 |                    1.1 | -12.9 to 15.0 |
| DK close                            |         1.5 |    179 |   51.4 | 44.1-58.6 |                   -2.1 | -16.1 to 11.9 |
| first DK line seen after prediction |         1.5 |    177 |   53.1 | 45.8-60.3 |                    1.5 | -12.6 to 15.6 |

Closing-line value on flagged bets taken at the DK open: mean +1.17 pts; line moved toward the bet 60%, against 26%, unchanged 13%.

All lined games: MAE of the close 12.98; MAE of close + signal 13.03; corr(signal, actual - close) -0.007; corr(signal, close - open) +0.227; calibration slope of (actual - close) on signal -0.11 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

