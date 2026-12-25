# Basketball state before the opening total

This local module builds the frozen V3 expanded ridge (G) and an independent V3A total from a sealed basketball snapshot. It never polls a supplier, connects to a sportsbook, submits an order or updates the prospective journal. No production activation is implied. Current eligibility requires a new, externally timestamped basketball data supply.

## Reproduce from the repository root

Use the V3 requirements, including geonamescache 3.0.2, and the pinned work3 weights. The engineering replay additionally requires V3's private historical and speed data. The public source alone contains no historical slate or real credentials.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python -m research_v4.pregame.replay
python -m pytest -q research_v4/pregame
python -m research_v4.pregame work4/pregame/example work4/pregame/rebuilt.jsonl \
  --simulation-asof 2026-02-06T14:00:00Z
```

The final command creates an exclusive new JSONL file. Use a fresh destination for each revision. In the separate real-clock path, omit the simulation flag and supply a genuine sealed bundle. The one-shot runner timestamps completion after calculation, flushes and syncs the file, and links it atomically without overwriting. A downstream journal must separately timestamp its receipt of the complete saved object and require that timestamp to precede the first observation. Do not reconstruct a missed first observation or retroactively register an earlier version.

```python
from research_v4.pregame import prepare_states, score_state

states = prepare_states("work4/pregame/example", "2026-02-06T14:00:00Z", simulation=True)
game = next(s for s in states if s["game_id"] == "401805190")
print(game["pre_model"])
print(score_state(game, "2026-02-06T14:01:00Z", 136.5, simulation=True))
```

This example yields a pre-market total of 137.0106 and a signed movement of −0.19045, giving an estimated close of 136.30955. The independent score forecast and the modeled correction to an observed price answer different questions. The example uses training-season games, invented receipt times, a common synthetic tip and simulated quote clocks. It measures software agreement only.

## Receipt contract

Use one immutable folder per slate date and revision. All events use the US Eastern basketball calendar, explicitly zoned ISO timestamps and ending-year seasons. Every file must be a sealed snapshot actually in hand before use. The newest complete batch after a corrected game replaces the input for a fresh build in a new folder. The program recomputes the league and all teams on each run. It reads no filesystem timestamp.

- `manifest.json` identifies the schema `basketball-v4.1`, boolean `simulation`, `sealed_utc`, the last complete league calendar day `complete_through`, and `d1_finals_expected` from a separately reconciled schedule. Its `files` map has four keys matching the filenames below without extensions. Each entry records `source`, `rows`, the exact byte `sha256`, and `received_utc` for the delivered batch. Each row receipt must be at or before that batch receipt. Every batch receipt must be at or before sealing, and sealing must be at or before the requested state time.
- `schedule.parquet` holds one row per stable string game ID with league date, tip, canonical away team1 and home team2, neutral flag, venue city and state, scheduled game type and receipt. Only conf, nonconf, conf_tourney and postseason are accepted. Resolve team IDs, venue and time changes from primary records before sealing. The calendar day at tip must match the scheduled league date.
- `history.parquet` supplies the previous seasons from 2016 inclusive. It contains dates, matchup IDs, teams, site, neutral and final points for Elo and prior-year campus proxies. Its receipt is for the entire frozen historical package. The season counts are pinned through 2026. Real scoring is consequently scoped to the 2027 season. Future seasons need a reviewed history update.
- `boxes.parquet` contains the complete current-season Division I against Division I finals through the declared day. Each includes final and receipt clocks, away and home scoring and box statistics, overtime count and half totals when available. Only final rows received at or after completion qualify. Use total turnovers consistently with V3. Keep unavailable half scores null. Missing or incoherent mandatory box fields block the real-clock path. The simulation retains V3's exclusion of four invalid boxes in this example, explicitly counted in every state.
- `ratings.parquet` supplies unique team, season and effective-day rows with adjusted offense, defense and pace and the actual receipt of each vintage. A date label alone is insufficient. Late records, ambiguous revisions and missing required team vintages fail closed. No lookahead, market fields or unrecognized columns are accepted in the four tables.

The exact column lists are the `FILES` constant in build.py. The example folder is executable documentation. There is no inference of source authenticity from a hash. The operator must verify the upstream completeness count, timestamps, identities, final status and source provenance. A changed late snapshot cannot silently repair an earlier state. Inconsistent global inputs yield an abstention for the slate or a single sentinel with an empty ID if the schedule itself cannot be trusted.

## Model and checks

The basketball cutoff is D−4 inclusive, with an additional receipt gate on all sources. The V2 daily reducer evaluates an empty D−3 query. V3 rebuilds team and opponent rates, recent form, the reconciled half proxy, schedule, Elo and previous-season campus travel. Today’s venue is checked for completeness. The frozen travel feature uses the earlier home-venue proxy. A missing team history or absent D−4 rating is an abstention. V3A uses the same paired ratings. A separate `pre_latest` diagnostic also uses the newest received vintages effective before game day. This diagnostic never changes G.

The state contains 77 fixed ridge inputs, the additional raw simple pace projection, and the three strike-dependent terms needed to instantiate all 80 inputs. The coefficient and geography files are pinned by SHA-256. Model version, both model hashes, input manifest, canonical manifest digest, receipt cutoff, per-team rating vintages, game identity and state digest travel with the artifact. Canonical JSON sorts keys, uses compact separators and disallows nonfinite values. The state digest excludes its own field.

The scalar evaluator checks the state and manifest digests, clock domain, versions, training boundary and the strict ordering `last_receipt <= state.asof < observed < tip`. Each opening-dependent standardized input retains its own ±5 clipping. Only finite numeric strikes in [80, 250] qualify. Real-clock consumers must separately enforce first observation, game and book matching, quote quality, freshness, status and prior state registration. The supplied as-of API is for externally controlled clocks. Never backdate a real build.

## Engineering results

The February 7, 2026 replay began with 155 scheduled games. It withheld 23 missing venue records. All 132 remaining games had an explicit archived DraftKings opening number. After sealing the states, the test compared the V3 direct matrix at each observed number plus 80 and 250. All pre-market features and V3A predictions matched exactly. Maximum absolute movement and closing differences over 396 checks were 6.66e−15 and 2.84e−14 points. The sample offers no out-of-sample performance evidence.

The measured single-thread build took 4.264 seconds for that slate and serialization took 10.0 ms. The separate CLI run took 4.167 seconds plus 14.5 ms for the synced write. A 6,600-call warm in-memory test measured 0.101 / 0.163 / 0.221 ms per quote at p50 / p95 / p99, including state-integrity checks. These measurements exclude process startup, acquisition, network, polling delay, registration and any external execution. See timing.csv, cli-timing.json, summary.csv, equivalence.csv and tests.log under work4/pregame.

The latest of 436 first observations in the December V3 panel was December 21 at 22:42 UTC. The first recorded box receipt was December 22 at 00:26:56 UTC, 6,296 seconds later. Thus zero of those first observations could be paired to the complete verified state. availability.csv records this negative check. No historical rating filename, gzip stamp or backfilled final is treated as an observed receipt.
