# CBB Hub: handoff notes

Written so another assistant or developer can pick this up from the repository alone.
Branch: `claude/laughing-einstein-k2b9pr`. Season in play: 2026-27 (Torvik year 2027).

## What exists

| Piece | Where | What it does |
|---|---|---|
| Frozen v1 totals model | `frozen/v1/` | Ridge on 33 factors predicting `final total - closing total`. Signal of +1.5 or more = Over, -1.5 or less = Under. **Never modify.** `python3 frozen/v1/check.py` must print `frozen v1 OK`. |
| Forward log | `src/forward_log.py`, `data/forward/` | `predict` logs the signal before tip (`predictions.csv`, `kind` = prospective or reconstruction). `odds` logs DraftKings (ESPN), Kalshi and Bovada totals to `lines.csv`. |
| Forward scorecard | `src/forward_eval.py`, `reports/forward_test.md` | 170 flagged bets, 89-81 at the DraftKings open, CLV +1.22 points. Not yet proof of an edge. |
| Daily board | `src/daily_view.py`, `reports/daily_view/index.html` | Fair total, win chance and EV for flagged games. |
| Hub export | `src/export_hub.py` | One PropLine request (spreads and totals at FanDuel, DraftKings, BetMGM, Pinnacle), appended to `data/raw/propline/quotes.csv`; then writes the bundle `data/raw/hub_export/cbb_hub_latest.json`. |
| Hub page | `reports/cbb_hub/index.html` | Single-file page: Slate, Matchup, Rankings, Alert grader, Data. Loads `data.json` (the bundle) from beside the page. Published as a private Claude Artifact; the source here is complete. |
| Samples | `reports/cbb_hub/samples/` | `bundle_sample.json` shows the bundle's exact shape; CSV samples show each import format. |
| Play-by-play test | `docs/PBP_TEST.md`, `reports/pbp_discovery.md`, `src/pbp_factors.py` | Three factors passed discovery (2018-2022). Validation on 2023-2026 has not been run. |

`data/raw/` is git-ignored. The repository is public, and PropLine's terms forbid republishing its data in bulk, so raw odds and the full bundle are never committed.

## How to run

```
pip install -r requirements.txt
export PROPLINE_API_KEY=...        # free key from prop-line.com; sent as the X-API-Key header, never written to disk
python3 src/forward_log.py predict
python3 src/forward_log.py odds
python3 src/export_hub.py          # add --no-fetch to rebuild without calling PropLine
```

To view the page locally, copy `reports/cbb_hub/index.html` and the bundle (renamed `data.json`) into one folder and serve it over HTTP.

## Bundle format (`cbb_hub_latest.json`)

- `meta`: build time and a `sources` map of source name to last-updated time (UTC).
- `slate[]`: one row per game. `away`/`home` are Torvik team names; at a neutral site `home` is simply the second team and `neutral` is 1. `t_spread` is the **home** team's spread (negative = home favoured). `v1` holds the logged signal and its kind.
- `teams{}`: T-Rank numbers plus `sp.all|H|A|N` splits, each with values `v` and national ranks `r`.
- `quotes[]`: runs of identical quotes: `gid, book, mkt (total|spread), pt, p1, p2, first, last, src`. For totals `p1/p2` are over/under prices; for spreads `pt` is the home spread and `p1/p2` are home/away prices.
- `polls{}`: pull times per source, used to work out how old a quote was at a given moment.
- `results[]`: finals for played games, with DraftKings open and close totals where logged.

## Rules to keep

1. Do not change anything under `frozen/`, and do not tune the frozen model on 2026-27 results.
2. The v1 signal is a market-error adjustment, not a projected total. Do not present it as a projection.
3. Keep prospective predictions separate from reconstructions.
4. The earliest logged quote is "first observed", never "open", unless a source supplies a real opener.
5. Grading an alert may only use quotes observed at or before the ping (`quoteAt` in the page does this).
6. No API keys in the repo, the page, or export files.
7. Respect provider terms: no scraping behind logins or bot walls, no bulk republishing of PropLine data, no reading Discord through a user token.
8. Research standards: walk-forward only, no look-ahead, pre-register hypotheses, control for multiple testing, report per season with confidence intervals.

## Open gaps

| Gap | Why it is open | What would close it |
|---|---|---|
| Alert history | Alerts arrive in the Bookie Beats Discord; no permitted automated access. The owner will send history monthly. | A parser for whatever format that history takes; or an official webhook/export from Bookie Beats. |
| FanDuel quotes before 2026-12-09 | Nothing logged FanDuel earlier. | A licensed historical odds source with timestamps. PropLine history needs its $9/month tier and starts April 2026. |
| FanDuel opening line | Not on PropLine's free tier. | Same as above. |
| Caesars prices | Licensed data on PropLine, $39/month and up. | That tier, or another permitted source. |
| KenPom, EvanMiya ratings | No feed; both are subscription products. | The owner's own CSV exports (the page imports `team,rank,rating,date`), or a licensed API. |
| "My ratings" | No calculation defined. | A documented, walk-forward team-rating method. |
| Market-implied ratings | No calculation defined. | A documented method, for example least squares on closing spreads and totals, with its date range stated. |
| Spread model | None; spreads are shown for reference only. | A separately pre-registered and tested model. |
| v1 factor values per game | `predictions.csv` logs only the signal, kind, ratings date and game counts. | Have `forward_log.py predict` also write the 33 standardized inputs. This changes logging, not the model. |
| Play-by-play validation | Needs about 600 CollegeBasketballData API calls; the free monthly quota resets 2027-01-01. | Run `fetch_cbbd_pbp.py` for 2023-2026, then `pbp_factors.py validation`, exactly as pre-registered. |
| Play-by-play and lineup metrics in the hub | Feed coverage not yet verified (about 70% of lined games in discovery). | Coverage audit, then a matchup-page section. |
| Torvik time-machine snapshots | Return HTTP 410 after 2026-11-29; a saved morning copy of the current ratings is used instead and labelled. | Nothing unless Torvik restores them. |
| Scheduling outside Claude | Refreshes run from a Claude cloud session. | A GitHub Actions workflow with `PROPLINE_API_KEY` as a secret, writing the bundle somewhere private (not this public repo). |
| Venue and tip time for some games | ESPN lacks them for many games against non-Division I teams. | A second schedule source. |

## Checks already done on the hub

- Maryland home game (Michigan St. at Maryland, 2026-12-09): FanDuel Maryland +3.5, Torvik Michigan St. -3.9; both render as the favourite with a minus sign. Tip 01:30 UTC shows as 8:30 PM ET.
- Neutral site (Missouri vs Nebraska, Kansas City): flagged neutral, both teams use neutral-site splits.
- Phone width (400 px): no page overflow in any view.
- Alert grading on demo rows: a ping before the first FanDuel quote shows no quote; a 55-minute-old quote is flagged stale.
- Not done: any check on real alerts, because no alert history has been received yet.
