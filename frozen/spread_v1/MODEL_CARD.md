# Frozen spread model v1: signed-rates market-error model

**Status: frozen 2026-12-09. Nothing in this folder may change.** Any change of features, constants,
coefficients or threshold is a new version in a new folder. `frozen/v1` (totals) is a separate model
and is not affected by this one.

| Item | Value |
|---|---|
| What it predicts | `(team2 − team1 final margin) − closing spread margin for team2`: how wrong the spread will be |
| Output | `signal` in points. Back team2 against the spread if `signal ≥ +1.0`, team1 if `signal ≤ −1.0`, else no lean |
| Projected margin | It does not produce one. It adjusts whatever spread is being considered |
| Model | Ridge regression on 24 standardised pregame inputs; alpha 2154.43 copied from frozen v1, not retuned |
| Training data | 49,616 Division I games with a closing spread, seasons 2015–16 to 2025–26 |
| Target lines | SBR season-file close through 2020–21; median of CollegeBasketballData providers after |
| Threshold | 1.0 point, set before any prospective result |
| Code | `spread_features.py`, `spread_predict.py`, `model.json`, `check.py` |
| Fitting script | `src/freeze_spread_model.py` (refuses to overwrite) |

team1 is the visitor, or the first-listed team on a neutral floor; team2 is the home team.

## Inputs (all must exist before tip-off)

The same pregame data as frozen v1: Torvik adjusted tempo from the snapshot dated the day before the
game, season-to-date box-score rates from games strictly before the game date (shrunk with 4
pseudo-games toward the frozen league means), returning-minutes share, and the new-coach flag.
Every input is team2's value minus team1's:

- tempo, returning minutes, new coach, and returning minutes × an early-season weight
- 16 style rates: three-point rate, three-point %, two-point %, free-throw rate, free-throw %,
  turnovers, offensive rebounding and assists on offence; three-point rate allowed, three-point %
  allowed, free-throw rate allowed, turnovers forced, offensive rebounds allowed, steals, blocks, fouls
- 4 signed offence-against-defence terms (three-point rate, turnovers, offensive rebounding, free-throw rate)

## Evidence before freezing (reports/SPREAD_FACTORS_STUDY.md)

Walk-forward, each season scored from earlier seasons only, against the closing spread at −110
(break-even 52.4%), seasons 2018–19 to 2025–26:

| Signal | Bets | Win rate | 95% interval |
|---|--:|--:|---|
| 0.5+ | 18,350 | 52.4% | 51.7% to 53.1% |
| 1+ | 6,689 | 54.1% | 53.0% to 55.3% |
| 1.5+ | 1,817 | 55.4% | 53.1% to 57.7% |

## Known weaknesses

1. Chosen as the best of three variants and nine rule-and-threshold combinations.
2. The two weakest seasons at a 1+ signal are 2019–20 (51.1%) and the most recent, 2025–26 (49.3%).
3. The closing spreads name no sportsbook and may include slightly stale numbers; 96 games with the
   spread on the wrong team were removed by a pregame-only rule, and smaller errors may remain.
4. Returning minutes were reconstructed after the fact for past seasons (the result holds without them).
5. The frozen fit uses every season, so its training-sample record is not evidence. Only signals
   logged before tip count, and the model is never retuned on them.
