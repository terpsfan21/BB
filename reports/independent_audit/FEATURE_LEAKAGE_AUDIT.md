# Look-ahead audit

**No input was found that uses the game being predicted or a later game.** Two inputs could not be rebuilt as they stood at the time: returning minutes, and possibly Torvik's tempo ratings. Removing them does not weaken the backtest.

## Every input

| Input | Source and calculation | First available | Rebuildable as it was? | Possible leak | Severity | Test |
|---|---|---|---|---|---|---|
| Adjusted tempo | Torvik daily archive, dated the day before | Morning of the game | Partly: dates check out, later revisions cannot be ruled out | Archive files may have been regenerated | Minor | Dropped: see the reruns |
| 16 season-to-date rates per team | Box scores from earlier dates, shrunk with 4 pseudo-games | After the previous day's games | Yes | Same-day or target game | None found | Rebuilt from box scores |
| League means and centering | Averages over all seasons | Needs later seasons | Yes, from earlier seasons | Future seasons | Minor | Strict rerun |
| Standardization | Mean and SD of training rows | At training | Yes | None in the walk-forward | None | Checked in code |
| Returning minutes | Last season's minutes by players on this season's roster file | Opening night, if rosters are complete | No: training used end-of-season rosters | Departures known early | Minor | Dropped: see the reruns |
| New head coach | First listed coach against last season's final coach | Preseason | Yes | None found | None | Dropped: see the reruns |
| Early-season weight | exp(-games / 6) | Pregame | Yes | The constant was carried from research on the same seasons | Minor | Not separable |
| Matchup terms | Products of centered rates | Pregame | Yes | As for league means | Minor | Strict rerun |
| Closing lines (target only) | SBR and CBBD | At tip | No time stamps | Not an input | Major for execution claims | Cannot be tested |
| Threshold and variant | Chosen after seeing results | Not applicable | Not applicable | Selection | Major | See MODEL_SELECTION_BIAS.md |

## Checks

- **Snapshot dates.** All 130,792 team ratings used in the archive are dated exactly one day before the game.
- **Later revisions.** Torvik's stored pregame possessions were frozen before each game. They should track the archived tempo equally well every season if the archive was not rewritten. The fit is steady, with R² from 0.90 to 0.96. That is reassuring, not proof.
- **Season-to-date rates.** Rebuilt from box scores dated strictly before each game, they match the stored values to 1e-05 wherever the game counts agree. Stored counts are higher in other games because they include opponents outside Division I, which this archive lacks.
- **Same-day games.** 1 team played twice on one date in 12 seasons, and dates are compared strictly.
- **Missing values.** Nothing is filled in. 633 otherwise eligible games were dropped for a missing roster or coach input.
- **Live models.** They receive the same inputs from logged snapshots. Their weakness is stale ratings, not look-ahead.

## Reruns on the corrected table (research only)

| Version | W-L-P | Win rate | Return | 95% range |
|---|--:|--:|--:|--:|
| Reference (stored rates, all-season constants) | 2,966-2,536-46 | 53.9% | +2.9% | +0.5 to +5.3% |
| Rates rebuilt from Division I box scores, all-season constants | 2,785-2,429-42 | 53.4% | +2.0% | -0.6 to +4.5% |
| Strict: rebuilt rates, constants from earlier seasons only | 2,835-2,471-41 | 53.4% | +2.0% | -0.5 to +4.5% |
| Without returning minutes | 2,947-2,528-47 | 53.8% | +2.7% | +0.2 to +5.2% |
| Without returning minutes and new coach | 2,910-2,508-46 | 53.7% | +2.5% | +0.1 to +5.0% |
| Box-score inputs only (no returning minutes, coach or tempo snapshot) | 2,670-2,277-44 | 54.0% | +3.0% | +0.3 to +5.6% |

- Moving every constant to earlier seasons changes nothing that matters: compare the second and third rows.
- Rebuilding rates without non-Division I opponents costs about half a point of win rate. The earlier audit, with the full schedule files, reported 54.0% for its strict run. The files are not available here, so that figure was not checked.
- The version using box scores alone does as well as the full model.

## Returning minutes

Average returning minutes fell from 58% in 2021-22 to 27% in 2025-26. The earlier audit asked whether that was a data fault. It looks real: over the same years transfers went from 21% to 35% of current minutes, and returners from 59% to 35%, while newcomers did not jump the way broken player IDs would cause.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Snapshot dates, rate rebuild, all reruns, roster trend. |
| **Previously reported, not rerun** | The earlier strict run at 54.0%. |
| **Statistical inference** | Ranges on the reruns; the revision check. |
| **Exploratory** | None. |
| **Missing data** | Full schedule files with non-Division I games; preseason rosters; proof that archived ratings were never rewritten. |
| **Unresolved** | Whether any archived rating was revised after publication. |
