# Forward test: how it runs and what it records

The frozen v1 model is a **market-error signal**: it says which side of a posted total is likely
wrong and by roughly how much. It is not a projected total and is never reported as one.

## What happens without anyone starting it

| Step | Where it runs | When (UTC) | What it does |
|---|---|---|---|
| Signals | Claude scheduled task, inside the original research session | 10:23 and 21:23 daily | Pulls Torvik, scores every D1 game from 2 days back to 4 days ahead with `frozen/v1`, appends to `predictions.csv`, rebuilds `reports/forward_test.md`, commits |
| Odds | GitHub Actions (`.github/workflows/forward-log.yml`) | Asked for three times an hour; GitHub starts only some of them | Reads sportsbook totals for upcoming games, appends new or changed numbers to `lines.csv`, a heartbeat to `polls.csv`, best-line rows to `opportunities.csv`, commits |

| Results and grading | GitHub Actions, same job as the odds | With every odds run | `actual_results.py` saves ESPN final scores and DraftKings spreads, compares the scores with Torvik's, grades both models and writes `reports/actual_results.md`. It needs no hub, key or private file |
| Retry | By hand, or from a scheduled task | When a run is missing or stale | `forward_log.py ensure` predicts again when today has no run or its run used old ratings, and does nothing otherwise |

Fresh ratings rule: Torvik's current ratings are saved once a day, between 5 AM Eastern and that day's first tip-off, before
any other download. A copy from that window holds every game through yesterday and none from today. Error and captcha pages
are rejected. If no clean copy can be saved, the run is still logged and labeled stale, and the hub says so on every page.

Why two places: barttorvik.com refuses requests from GitHub's servers (HTTP 403), so the Torvik step
cannot run there. The Claude cloud environment can reach Torvik. ESPN is reachable from both.

## What each log holds

| File | One row per | Key fields |
|---|---|---|
| `predictions.csv` | game × run date | `run_ts_utc`, `kind` (prospective = logged before tip-off), `signal`, `direction`, ratings snapshot date, games in the inputs |
| `lines.csv` | book × game, each time the number or price is first seen or changes | `obs_ts_utc`, `source`, `provider`, `total`, `over_odds`, `under_odds`; post-game rows add the provider's own open and close |
| `kalshi_ladder.csv` | Kalshi contract, each time its quote changes | strike, yes/no bid and ask, size at the best bid and ask, volume, open interest, market creation time |
| `polls.csv` | odds poll × source | proves the screen was checked then, so an unchanged line is known to be unchanged as of the last poll |
| `opportunities.csv` | flagged game, when a number is first available and whenever the best one changes | `signal`, `direction`, `best_book`, `best_total`, `best_price`, `books_seen`, `median_total` |

Timestamps are when *we* observed the number, not when the book posted it. With hourly polling a
"first seen" time is within about an hour of the true opener.

## Sportsbook sources

| Source | Status | Books | Cost |
|---|---|---|---|
| ESPN event odds | **On** | DraftKings only; lines appear on game day, not the night before | Free, unofficial |
| Kalshi public market data | **On** | Kalshi (an exchange). Full ladder of over/under strikes with bid, ask and size at the best quote in `kalshi_ladder.csv`; the strike nearest 50/50 goes into `lines.csv` | Free, documented, no key. Prices exclude Kalshi's trading fee |
| The Odds API | **Built, off until a key is added** | DraftKings, FanDuel, BetMGM, BetRivers, Bovada, BetOnline, LowVig (`us`); Pinnacle (`eu`) | Free tier: 500 credits/month = about 16 polls/day for one region |

To turn on The Odds API: create a free key at the-odds-api.com, then in the GitHub repository go to
Settings → Secrets and variables → Actions and add a secret named `ODDS_API_KEY`. Optionally add a
variable `ODDS_API_REGIONS` (`us`, or `us,eu` to include Pinnacle at twice the credit cost). With the
hourly schedule one region uses about 720 credits a month, so either reduce to `us` at 16 polls a day
or accept that the free quota runs out around day 21. **This path has not been tested with a real key.**

## Limits to know about

- GitHub's scheduler can start runs late and occasionally skips one under load. `polls.csv` shows exactly when each poll happened.
- GitHub disables scheduled workflows after 60 days without repository activity; the log commits themselves count as activity.
- If the repository is private, GitHub's free plan includes 2,000 Actions minutes a month; this job uses roughly 750.
- The signal job uses Claude usage twice a day, and because it resumes the long research session each run is more expensive than a standalone job would be. It can be paused or deleted from the scheduled-tasks list in the Claude app.
- A standalone (fresh-session) version was tried and failed at start-up: the cloud environment's setup script runs `pip install --upgrade pip`, which errors, and that is fatal for new sessions. Once that line is removed from the environment's Setup script, the job can be moved to a cheaper standalone task.
- A game whose opener posts and moves between two hourly polls is recorded at the later number.
- Only Kalshi gives any depth (size at the best bid and ask). No sportsbook source here gives limits, and none covers Circa or BookMaker.
- 4codds.com and betwatch.io are deliberately not crawled: both restrict automated collection. See `PERMISSION_REQUEST.md`.

## Manual run

```bash
pip install -r requirements.txt
python src/forward_log.py all && python src/forward_eval.py
```
