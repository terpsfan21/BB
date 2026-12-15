# Availability scenarios: first validation against actual lineups

Run 2026-12-15. Display-only check. Nothing under `frozen/` was touched and the availability
adjustments stay out of every tracked model.

## What was tested

The player-impact scenarios logged before tip-off ("reported out" and "questionable sits") were
compared with what happened in games played 2026-12-09 to 2026-12-14.

A team-game qualifies when a player the scenario listed as out or questionable recorded zero
minutes in the final box score, and had played earlier this season.

- Qualifying team-games: **13**, across 10 games and 11 teams (all Big Ten).
- Sources: Torvik player game logs for actual minutes; CollegeBasketballData substitutions and
  lineups for the cross-check and the with/without-player lineup results (22 API calls, 210 left
  this month). Raw responses are cached privately and are not in this repository.
- The two minute sources agree closely: mean absolute difference 0.4 minutes per player.

All scenario rows used were logged before the game tipped, so the comparison is prospective.

## Result 1: replacement minutes

| Measure | With the adjustment | All-available baseline |
|---|---|---|
| Mean absolute minutes error per player (157 players) | 5.02 | 5.29 |
| Team-games where it was the closer projection | 10 of 13 | 3 of 13 |

For the 65 players projected to pick up extra minutes:

- Direction was right for 44 of 65 (68%).
- Size was overstated: 217 extra minutes projected in total, 162 actually gained against the
  all-available projection.
- Player-by-player correlation between projected and actual gains was weak (+0.17).

The adjustment moves minutes in the right direction and improves the minutes projection a
little (about 5%). It does not yet identify well *which* teammate absorbs the minutes.

## Result 2: spread and total changes

Two checks, both on very small samples.

**Against with/without-player lineups** (9 team-games where only one side had a listed absence).
The projected change in the team's margin and in the game total was compared with the season
difference between lineups without the absent player(s) and lineups with them, scaled by their
share of minutes.

| | Projected (mean) | Lineup data (mean) | Same direction |
|---|---|---|---|
| Team margin change, points | +0.08 | +0.27 | 3 of 9 |
| Game total change, points | +0.14 | -1.33 | 3 of 9 |

**Against final scores** (10 games):

| | Baseline | With the adjustment | Adjustment closer |
|---|---|---|---|
| Spread, mean absolute error | 7.96 | 7.97 | 6 of 10 |
| Total, mean absolute error | 10.26 | 10.52 | 3 of 10 |

There is no evidence here that the spread or total changes add accuracy. The projected changes
are mostly a few tenths of a point, far smaller than the noise in ten games.

## Limits

- 13 team-games from one week and one conference. No confidence interval on a sample this size
  would exclude zero effect, so none of these differences should be read as established.
- The lineup comparison is not adjusted for opponent strength, and the "without" lineups include
  bench-heavy stretches of blowouts. Several absent players have few minutes with or without.
- The lineup endpoint returns season totals, so the with/without split includes games after the
  scenario was logged.
- One game went to overtime; minutes were scaled to a 200-minute game.
- Games where both teams had a listed absence were left out of the lineup comparison because the
  logged change cannot be split by team.

## Decision

Keep the availability adjustments **display-only**. Minutes projection shows a small gain worth
re-testing on a larger sample; the spread and total changes have not shown any improvement over
the baseline and do not meet the walk-forward bar.
