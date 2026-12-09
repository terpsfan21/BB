# Frozen v1 forward test, season 2026-27

Generated 2026-12-09 16:33 UTC. Log rows: 4891; prospective 4117, reconstruction 774.

## Prospective predictions

Settled games: 882; with a DraftKings close: 430; flagged bets (|signal| >= 1.5): 85; overtime games: 52.

| line                                |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:------------------------------------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open                             |         1.5 |     85 |   55.3 | 44.7-65.4 |                    5.5 | -14.8 to 25.7 |
| DK close                            |         1.5 |     85 |   50.6 | 40.2-61.0 |                   -3.8 | -24.1 to 16.5 |
| first DK line seen after prediction |         1.5 |    148 |   50.7 | 42.7-58.6 |                   -3.1 | -18.5 to 12.4 |

Closing-line value on flagged bets taken at the DK open: mean +1.26 pts; line moved toward the bet 60%, against 25%, unchanged 15%.

All lined games: MAE of the close 13.13; MAE of close + signal 13.14; corr(signal, actual - close) +0.081; corr(signal, close - open) +0.294; calibration slope of (actual - close) on signal +1.25 (1.0 = signal sized correctly).

## Reconstruction predictions

These were computed AFTER the games were played, from inputs dated before each game. They are a check that the pipeline works, not a forward test.

Settled games: 773; with a DraftKings close: 770; flagged bets (|signal| >= 1.5): 85; overtime games: 33.

| line     |   threshold |   bets |   win% | 95% CI    |   ROI% at actual price | ROI 95% CI    |
|:---------|------------:|-------:|-------:|:----------|-----------------------:|:--------------|
| DK open  |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.4 to 21.3 |
| DK close |         1.5 |     85 |   52.9 | 42.4-63.2 |                    0.9 | -19.5 to 21.2 |

Closing-line value on flagged bets taken at the DK open: mean +0.93 pts; line moved toward the bet 54%, against 35%, unchanged 11%.

All lined games: MAE of the close 13.24; MAE of close + signal 13.22; corr(signal, actual - close) +0.037; corr(signal, close - open) +0.142; calibration slope of (actual - close) on signal +0.73 (1.0 = signal sized correctly).

