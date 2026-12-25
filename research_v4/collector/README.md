# Collector audit and opt-in patch

**Leave the service unchanged pending host and restore verification.** The inherited two-minute cadence fits the stated request budget. The saved archive falls well short of 99% coverage. Increasing frequency cannot recover long gaps. No provider call, deployment, service start, schedule change or backup push occurred in this work.

## What the private archive shows

The first and last visible polls were December 9, 2026 at 17:47:30 and December 21 at 22:48:01 UTC. The external days are partial. There is no claim of coverage after the final heartbeat. Slots are UTC epoch buckets of 120 seconds. Seven extra arrivals share buckets and receive no extra credit.

| Metric | Result |
|---|---:|
| Poll markers / distinct slots / expected | 5,060 / 5,053 / 8,792 |
| Slot coverage | 57.47% |
| Missing slots / consecutive runs | 3,739 / 51 |
| Longest gap between arrivals | 5 h 48 min 30 s |
| Slots lost in gaps over an hour | 3,511 |
| Full UTC days meeting 99% | 0 of 11 |
| Missing from 07:00 to 09:59 UTC | 1,080 of 1,080 |
| Missing from 13:00 to 16:59 UTC | 1,307 of 1,440 |
| Archived quotes with two American prices | 1,801,483 of 1,801,483 |
| Rows passing historical V3 quality screens | 1,677,850 |

A 99% threshold permits seven misses per full day or 87 across this window. It would have required **3,652 more occupied slots**. Missing intervals cannot be filled with a prior quote. The legacy schema retains one strike even in two-price rows, so opposing strike equality, past suspensions, order acceptance and true provider publication time cannot be certified retrospectively.

### Cause assessment

- **Backup timing is associated with visible resumptions.** Using 184 private commit timestamps, 40 of 51 first polls after gaps occurred 0–120 seconds before a commit. Only 193 of all 5,060 polls fell in such windows. Thirteen gaps contain at least one commit. This is consistent with periodic host activity, backup cutoffs, restoration or incomplete persistence. A commit time need not be a poll time, and this comparison cannot identify a unique cause.
- **No recorded quota failure.** All 5,766 available log lines contained a remaining count between 489 and 999. None matched HTTP or poll errors. The untimed log has 5,037 labeled odds lines, 712 labeled availability lines and 17 others. No one-to-one alignment with poll markers is assumed. Missing logs could conceal a pause, failed request, process stop, clock issue or unsaved file. Each gap remains classified as unknown.
- **The shown GitHub workflow targets a separate source.** Its three scheduled starts per hour run the frozen forward logger. The private PropLine loop uses a single Linux lock, host state and 120/900-second job intervals. Workflow success cannot establish private collector uptime.
- **Persistence risk.** The backup shell script suppresses push pipeline failure and then prints a success message. A remote ref and a clean, readable recovered copy are needed to verify a push. A local file digest alone cannot attest that every host-side row arrived.

### First and last visible totals

Of 517 provider event IDs, 62 end beyond the observation window and eight have multiple listed start times. Excluding these gives 447 comparable events. Each book is evaluated on the same denominator. A first listing is the earliest archived row, including invalid rows. A bounded first observation requires a valid first row and a previous global poll no more than 180 seconds earlier. The last proxy is a valid same-book listing in the five minutes before scheduled start. It need not be an official close or executable quote.

| Book | Any first | Valid first | Valid last ≤5m | Bounded first and valid last ≤5m |
|---|---:|---:|---:|---:|
| DraftKings | 443 | 443 | 403 | 308 |
| FanDuel | 444 | 443 | 403 | 291 |
| BetMGM | 421 | 411 | 379 | 235 |
| Pinnacle | 439 | 412 | 372 | 199 |

All four books had valid last proxies on 350 events. Only 114 met both endpoints at all four. The event-level file uses sequential local IDs, omits teams and prices and keeps pregame lead, last lag, two-price count, occupied slots and quality counts. Its lifecycle starts at the first listing at any book. Denominators exclude time before visibility. Late-board and first-lead medians should be compared on the mature cohort.

**Independent schedule check.** The first prospective scheduled tip in range yields 448 distinct ESPN games. There were 443 with a linked pregame total. Of 448, 40 had no global heartbeat in the last five minutes, seven had a heartbeat without a linked listing, and 401 had a qualifying last total at some book. These counts use the schedule clock and V3 identity map, so they differ from the provider-ID cohort. Mapping uncertainty is grouped with missing listings. This schedule is also a partial source.

## Cadence and 99% feasibility

Assume 1,000 daily requests, one per combined odds response, 96 availability requests and a reserve of 40, as in the host code. Confirm actual plan, reset semantics, shared-key usage and rate limits before enabling anything. A 120-second service needs 720 odds requests and leaves 144 discretionary calls. A 60-second service needs 1,440 odds calls and a 90-second service needs 960 before injuries. Both exceed budget. Fixed 105 seconds fits by daily arithmetic but shifts the 120-second grid. A 60-second daily target at 99% is infeasible. A 120-second target is arithmetically possible and operationally unproven. A 99% heartbeat ratio does not guarantee 99% opening, book, two-sided or valid late coverage.

An offline burst design preserves every baseline slot. At UTC midnight it considers games already present in the prospective schedule, targeting 24 hours before tip ±30 minutes and the final 30 minutes. Rank two-minute cells by overlap count then by earliest time, spending at most 90 extra midpoint calls. This totals 906 calls including availability, leaving 54 beyond the reserve. Across 11 complete days only 292 of 1,663 observed first book totals fell in selected cells (17.6%). This measures overlap only. There are no additional observations to measure incremental payoff. Keep the base interval. If ever authorized, disable extras whenever headroom is unclear or cannot cover pending baseline jobs plus reserve. Never try to catch up missed slots with bursts.

## Integration boundaries

- `integration.patch` modifies the existing three source files in a review copy only. The opt-in gate is `CBB_AUDIT_V4=1`. The default path uses the original parsers. When gated on, one observer is created **after** taking the original `collector.lock`. It consumes the exact response once, passes the identical decoded object to the existing parser and records the sidecar separately. Existing quote, injury and state formats remain intact. There is no second polling loop. The patch file is inert.
- `data/raw/private_collector_v4/collector_v4.sqlite3` is the private sidecar location, outside the folders copied by the old backup script. The patch does not alter that script. Directory and file creation modes are 0700 and 0600. No request headers, URLs, error text or raw response bodies are saved. Treat the database, exports and snapshots as private.
- The durable poll begins before transport. Request time precedes opening the connection. Receipt means body complete, or HTTP error observed. Parse means JSON decoded. Completion follows legacy processing. Timing includes instrumentation overhead. The server Date, when available, is a coarse clock check. A wall/monotonic discrepancy over two seconds, reversed timing, or server disagreement exceeding elapsed time plus ten seconds flags odds. Verify host NTP separately. Missing Date is unknown. Provider time comes from each main market's last_update.
- `polls` includes slot, job, status, HTTP code, timeout, elapsed time, quota, pause, counts and retry policy. A crash may leave a durable intermediate state. The narrow pre-attempt interval after reserving a slot in legacy state can still leave an unexplained miss. SQLite and legacy files are separate writes. Review partial attempts and exclude failed or incomplete polls from decision use.
- `observations` joins quotes with all decision timestamps and poll status. **Rank all observed main listings before eligibility filtering.** Any invalid, suspended or duplicate first listing blocks substitution. Use completed_utc for availability, check poll_status equal to ok, valid equal to 1, current age and original strike and prices at decision. An invalid row on the first poll stays invalid even when a later quote passes. Incomplete polls or unavailable identities cannot prove an opener.
- `quotes` keeps both points, prices and provider time, including malformed requested main listings. Total sides are Over and Under. Spread and moneyline sides are home and away. Invalid prices, unequal totals, non-opposite spreads, duplicate or missing outcomes, duplicate books/markets/events, future, stale, reversed or tied-but-changed clocks, and extreme total range, hold or board dispersion are flagged. Explicit suspension is distinct from absence. `rejects` logs reasons, including missing books, missing markets, previously visible events now absent and excluded scope. Entirely unseen events require an outside schedule.
- Keep legacy 45-second transport timeout, one attempt per slot and reserve protection. No immediate retries consume credits. 429 honors at least the legacy pause and 503 honors Retry-After. The existing odds access-denied stop remains. A failure after receiving quota headers preserves the hold. A storage error is fatal. Instrumentation must be validated for disk capacity and latency before deployment.

## Offline verification and recovery

Run the following from a full local research checkout with the corresponding private inputs. No line below starts a service.

```sh
python -m unittest -v research_v4.collector.test_collector
python -m research_v4.collector.history
python -m research_v4.collector.schedule
python -m research_v4.collector.backup audit-raw data/raw/propline
```

Seven synthetic tests cover the original parsers in a disposable patched source copy with mocked HTTP, issue flags, explicit suspension, nonreplacement, transport and parse errors, pause behavior, gap accounting, consistent snapshot recovery and tampering. A full read of the existing private backup validated gzip checksums, column counts, all 1,801,483 rows and 5,060 distinct poll markers, with zero unmatched quote timestamps or empty poll markers. This establishes readability of those bytes only.

The read-only health command accepts a database, aligned UTC start and exclusive end, plus an optional job of odds or injuries. It returns nonzero below 99%. Pauses still count against coverage. Completed empty responses count for heartbeat and separately fail the usability test. Use each full UTC day and a rolling interval, including silent trailing gaps. Treat a missing heartbeat after two expected intervals, an unfinished attempt, storage failure, clock alarm or unexpected quota trend as an investigation trigger.

```sh
python -m research_v4.collector.health "$PRIVATE_DB" "$START_UTC" "$END_UTC"
python -m research_v4.collector.backup snapshot "$PRIVATE_DB" "$UNUSED_PRIVATE_PATH"
python -m research_v4.collector.backup verify "$RECOVERED_PRIVATE_COPY" "$TRUSTED_SHA256"
```

Snapshot uses the SQLite online backup API, never overwrites an existing path and checks integrity, foreign keys and successful poll row counts. Keep its digest and last completion independently. A verified recovery also requires an independently recovered private copy, matching digest, matching counts and last completion, confirmed remote commit, and reconciliation of host poll IDs against recovered IDs. Keep active SQLite files, journals and locks outside recursive copy operations. Do not restore over a running host, replace newer local history or infer missing polls. Test changes in a disposable checkout first. Rollback means disabling the gate on the same service and retaining evidence. No host intervention or end-to-end remote recovery was performed.

Outputs under `work4/collector` include `summary.json`, `utc_date.csv`, `utc_hour.csv`, `gap_runs.csv`, `event_book_market.csv`, `coverage.csv`, `total_breadth.csv`, `schedule_totals.csv`, `cadence.csv`, `adaptive.csv`, `raw_verification.json` and `tests.log`.
