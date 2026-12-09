# Play-by-play factors: test plan (written before any outcome was examined)

Committed 2026-12-09, before the play-by-play data was joined to any totals result.

## Question

Do team tendencies that can only be measured from play-by-play predict the error in the market
total (final total minus closing total, and minus opening total) out of sample, and do they add
anything to the frozen v1 factor signal?

The frozen v1 model is not changed by this work. Anything that survives becomes a separately
named experimental model.

## Data

- Source: CollegeBasketballData.com REST API, `/plays/date` (documented, free key, 1,000 requests a
  month). One request returns one day of plays, so a season costs about 150 requests.
- `src/fetch_cbbd_pbp.py` reduces each day to one row per possession. Raw plays are not kept.
- Possessions are runs of ball-ownership events (shots, free throws, turnovers) by one team in a
  period. On three sample days the possession count per team correlates 0.96 to 0.98 with
  Torvik's, and final scores are reproduced for 88% to 99% of games.
- Games are joined to the existing dataset on the ESPN event id.

## Split

| Role | Seasons | Status on 2026-12-09 |
|---|---|---|
| Discovery | 2017-18 to 2021-22 | downloading now |
| Validation | 2022-23 to 2025-26 | **not downloaded** until the hypotheses below are fixed and discovery results are committed |

The validation seasons match the project's existing split (2023 to 2026). The discovery window is
shorter than the project's usual 2016 to 2022 only because of the monthly request limit; 2015-16
and 2016-17 can be added later without touching validation.

## Team measures

Each is a season-to-date average over the team's earlier games only (strictly before the game
date), shrunk toward that season's league mean to date with a weight equal to 4 games, the same
shrink the frozen model uses. A team needs 3 earlier games with play-by-play.

Garbage time is defined in advance as second-half possessions that start with a margin of 20 or
more and 10:00 or less left, 15 or more and 5:00 or less left, or 10 or more and 2:00 or less
left. Overtime is excluded from every measure.

| Measure | Definition |
|---|---|
| `apl_off` | mean seconds from the start of an offensive possession to its first shot, foul shot or turnover (possessions starting in the last 30 seconds of a half excluded) |
| `apl_def` | the same for opponents' possessions |
| `trans_off` | share of possessions that start with a defensive rebound or steal and reach a first action within 10 seconds |
| `trans_def` | the same, allowed |
| `steal_start` | share of all possessions in the team's games (both sides) that start with a steal |
| `garb_ppp` | points per possession in all time minus points per possession outside garbage time, offence plus defence |
| `garb_pace` | possessions per 40 minutes in all time minus outside garbage time |
| `stall` | `apl_off` when leading by 10 or more minus `apl_off` when within 5 |
| `late2` | combined points by both teams in the last 2:00 of regulation, per game |
| `h2_share` | second-half share of regulation points in the team's games |

## Hypotheses (12, one family)

For each game the two teams' measures are summed unless stated.

1. `apl_off` sum
2. `apl_def` sum
3. `trans_off` sum
4. `trans_def` sum
5. `steal_start` sum
6. `garb_ppp` sum
7. `garb_pace` sum
8. `stall` sum
9. `late2` sum
10. `h2_share` sum
11. transition match-up: `trans_off` of each team times `trans_def` of its opponent, summed
12. expected blowout times garbage scoring: absolute closing spread times `garb_ppp` sum

## Test

- Outcome: final total minus closing total; repeated against the opening total where one exists.
- Each factor standardised; slope from a regression with season fixed effects and standard errors
  clustered by date (the same `slope` routine as Phase 2).
- Each slope is also estimated with the frozen v1 signal as a control, to see whether the factor
  adds anything.
- Discovery: Benjamini-Hochberg at a 10% false-discovery rate across the 12 hypotheses.
- A factor counts as a finding only if it passes discovery **and** then has the same sign with
  p < 0.05 in validation. Results are reported per season with confidence intervals.
- Only after that: a walk-forward model (train on seasons before S, test on S) using surviving
  factors, with bet thresholds fixed in advance at the frozen model's 1.5 points.

## What would change the plan

Any change to a definition above after discovery results are seen will be listed in the report as
a post-hoc change.
