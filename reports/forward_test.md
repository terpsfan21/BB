# Frozen v1 forward test, season 2026-27

Generated 2026-11-28 21:24 UTC. Log rows: 2858; prospective 2084, reconstruction 774.

## Prospective predictions

Settled games: 423; with a DraftKings close: 253; flagged bets (|signal| >= 1.5): 51; overtime games: 30.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     51 |   54.9 | 41.4-67.7 |                    4.7 | -21.6 to 31.0 |
| DK close                            |         1.5 |     51 |   49   | 35.9-62.3 |                   -6.8 | -33.1 to 19.6 |
| first DK line seen after prediction |         1.5 |     79 |   53.2 | 42.3-63.8 |                    1.6 | -19.6 to 22.7 |

Closing-line value on flagged bets taken at the DK open: mean +1.25 pts; line moved toward the bet 59%, against 22%, unchanged 20%.

All lined games: MAE of the close 12.88; MAE of close + signal 12.93; corr(signal, actual - close) +0.048; corr(signal, close - open) +0.287; calibration slope of (actual - close) on signal +0.71 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

