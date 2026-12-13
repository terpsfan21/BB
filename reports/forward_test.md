# Frozen v1 forward test, season 2026-27

Generated 2026-12-13 10:24 UTC. Log rows: 5565; prospective 4791, reconstruction 774.

## Prospective predictions

Settled games: 1040; with a DraftKings close: 1039; flagged bets (|signal| >= 1.5): 198; overtime games: 64.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |    198 |   53   | 46.1-59.9 |                    1   | -12.3 to 14.3 |
| DK close                            |         1.5 |    198 |   50   | 43.1-56.9 |                   -4.8 | -18.1 to 8.6  |
| first DK line seen after prediction |         1.5 |    196 |   52.6 | 45.6-59.4 |                    0.4 | -13.0 to 13.8 |

Closing-line value on flagged bets taken at the DK open: mean +1.18 pts; line moved toward the bet 61%, against 26%, unchanged 14%.

All lined games: MAE of the close 13.04; MAE of close + signal 13.10; corr(signal, actual - close) -0.017; corr(signal, close - open) +0.243; calibration slope of (actual - close) on signal -0.25 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

