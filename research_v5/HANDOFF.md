# Handoff: paper-trading host and V5 research

Zero stake, zero added cost. Day-to-day commands are in [ops/README.md](ops/README.md). This page says what exists, where it
runs, what was found, and what is still open.

## January 1 slate and a container restart

Checked on January 2 at 00:17 UTC, after the last January 1 tip. Counts, clocks and quality flags only; no line, line move, forecast or result was examined.

| Check | Result |
|---|---|
| Closing quotes, 12 games | 46 due, 46 captured, 0 missing (BetMGM did not list 2 of the games). Since collection began: 633 of 640 |
| Polls | January 1: 720 of 720. January 2 to 00:16 UTC: 9 of 9 |
| January 2 openers at DraftKings | 100 of 137 games have opened, all 100 eligible |
| Eligible openers | 257 |
| Two-minute price checks | 170 due, 170 done, 9 unresolved |
| Faults | 0 |

**The cloud container restarted at about 22:22 UTC on January 1 and lost no polls.** The cause is unknown. It is the second restart of this kind, after December 27.

* The restart stopped both supervisors. The 22:22 poll had already arrived. The machine came back at 22:22:52, both supervisors were started again at 22:23:07, and the 22:24 poll arrived on time.
* Afterwards one collector and one standby were running, the collector database passed its integrity check, the audit showed 0 faults, and the 22:25 backup was confirmed on the remote.
* **Remaining risk.** The recovery was this quick because the session was told about the restart at once. Without that notice, polling stays down until the next hourly check at :41.
  The files survived this restart. Recovery on a new, empty container has still only been rehearsed.

## December 31 slate and the first missing closes

Checked on January 1 at 02:05 UTC, after the last December 31 tip. Counts, clocks and quality flags only; no line, line move, forecast or result was examined.

| Check | Result |
|---|---|
| Closing quotes, 41 games | 163 due, 156 captured, **7 missing** (BetMGM did not list 1 of the games). DraftKings: 41 of 41. Since collection began: 587 of 594 |
| Polls | December 31: 719 of 720. January 1 to 02:04 UTC: 63 of 63 |
| January 1 openers at DraftKings | 8 of 12 games have opened, all 8 eligible |
| Eligible openers and forecasts | 153 openers, 153 forecasts each from V3, V4 and V5 |
| Two-minute price checks | 95 due, 95 done, 9 unresolved |
| Faults | 0 |

**All seven missing closes are at other sportsbooks, and all come from the quotes themselves.** Every poll in those windows succeeded. They stay counted as missing and are never filled in.

| Book | Missing | Cause in the last five minutes |
|---|---|---|
| Pinnacle | 3 | The quote was more than 3 minutes old when it arrived |
| Pinnacle | 1 | The total was outside 80 to 250. The same game's Pinnacle opener was rejected for the same reason |
| FanDuel | 2 | The total was suspended |
| BetMGM | 1 | The game was no longer listed |

* **Pinnacle is the weak feed.** On December 31, 11.9% of its totals were over the age limit on arrival, against 0.2% or less at the other three books. Expect more missing Pinnacle closes.
  DraftKings, which the forecasts use, is not affected.
* **A wrong tip time did no harm.** ESPN had Eastern Kentucky–West Florida at 21:00 UTC; our 21:24 inputs run was the first to get 22:00. All four books had shown 22:00
  since they first listed the game. The close follows the time the books show, so all four closes were taken before the real tip.
* **The provider did not fail again** at about 12:35 UTC on December 31 or 00:35 UTC on January 1, so the 12-hour spacing noted below was not a pattern.
* **January 2 has 137 games**, the largest slate so far. The collector has no limit on reply size, and the largest backup file is 5 MB against GitHub's limit of 100 MB. The most games
  in one reply so far is 93, and that worked.

## December 31: the first-quote audit stopped on finished games (fixed)

At 05:41 UTC on December 31 the audit crashed instead of reporting. Collection, forecasts, price checks and closing quotes were not affected, and no record changed.

* **Cause.** The audit matches raw quotes to games through the current schedule, which goes back two days, but raw quotes are kept for four. When the Eastern date
  changed, December 28 left the schedule. It was the first slate with recorded openers to do so. Its 34 first quotes that were still in the raw log no longer matched any game.
* **Fix**, in `audit_openers.py` only. When the schedule has no match, the audit uses the game the journal recorded for that same listing. All raw checks therefore keep running
  until the quotes are removed. While a game is on the schedule, the schedule still decides. A listing that neither one knows is still reported.
* **Also fixed.** A first quote that matches a different game is now reported as a fault instead of stopping the audit.
* **Checked.** Two new tests, and all 166 operations tests pass. On the live records the audit confirmed 581 first quotes and 431 of 431 closes with 0 faults, both with
  its list of settled openers and from nothing.
* The audit is not a registered file. The engine, models, rules and journals are unchanged, so no amendment was needed.

## December 30 slate and repeated provider errors

Checked on December 31 at 02:41 UTC, after the last December 30 tip. Counts and clocks only; no line, line move, forecast or result was examined.

| Check | Result |
|---|---|
| Closing quotes, 43 games | 171 due, 171 captured, 0 missing (BetMGM did not list 1 of the games). Since collection began: 431 of 431 |
| Polls | December 30: 716 of 720. December 31 to 02:41 UTC: 1 failure |
| December 31 openers at DraftKings | All 41 games have opened, all 41 eligible |
| Eligible openers and forecasts | 145 openers, 145 forecasts each from V3, V4 and V5 |
| Two-minute price checks | 95 due, 95 done, 9 unresolved |
| Faults | 0 |

**The odds provider has now failed three times**, each time with HTTP 503, and has recovered by itself within minutes. The first two episodes also had slow replies.

| Failed requests (UTC) | Longest gap between good replies | Cost |
|---|---|---|
| December 30, 00:36 and 00:42 | 252 seconds | 1 opener not eligible |
| December 30, 12:40 and 12:42 | 357 seconds | none |
| December 31, 00:34 | 240 seconds | none |

* The three episodes began about 12 hours apart. That is too few to call a pattern; the same times are being watched.
* **Slow replies alone can break the 135-second limit**, because the gap is counted between arrivals. On December 30 it reached 136 and 141 seconds without a failed
  request. No first quote was lost to either gap.
* The collector, the limit and all registered rules are unchanged.

## December 29 slate and the first provider outage

Checked on December 30 at 03:41 UTC, after the last December 29 tip. Counts and clocks only; no line, line move, forecast or result was examined.

| Check | Result |
|---|---|
| Closing quotes, 55 games | 216 due, 216 captured, 0 missing (BetMGM did not list 4 of the games). With December 28: 260 of 260 |
| Polls | December 29: 720 of 720. December 30 to 03:41 UTC: 108 of 110 |
| December 30 openers at DraftKings | All 43 games have opened; 42 are eligible, 1 is not |
| Eligible openers and forecasts | 104 openers, 104 forecasts each from V3, V4 and V5 |
| Two-minute price checks | 66 due, 66 done, 8 unresolved |
| Faults | 0 |

**The odds provider failed twice.** The requests of 00:36 and 00:42 UTC on December 30 left on time and got HTTP 503 after 13 and 15 seconds. Other replies between 00:30
and 00:42 took up to 14 seconds. All later requests succeeded. The two gaps between good replies were 252 and 234 seconds.

* **It cost one opener.** The last December 30 game to open first appeared at 00:44 UTC, after the second gap. The limit is 135 seconds, so it is recorded as not
  eligible, reason `gap_before_first_quote`. That stands; nothing was filled in.
* It cost no closing quote. A close needs one good reply in the last five minutes before tip, so two failures in a row at the wrong time would lose some.
* The collector waited for the next two-minute slot, as designed. It was not changed.

**A tip that moved.** Iona at Merrimack went from 00:00 to 00:30 UTC, and between 23:10 and 23:50 UTC the feed switched between the two times. It settled on 00:30,
and all closes for that game were taken before the new tip.

**First quotes at all four books confirmed from the raw log: 419 of 423.** The other four are the December 29 openers listed before registration. The working database drops
quotes after four days, once they are in the private repository.

## First full slate, December 28, 2026

Checked on December 29 at 03:08 UTC. Counts and clocks only; no line, line move, forecast or result was examined.

| Check | Result |
|---|---|
| Closing quotes, all 11 games at four books | 44 due, 44 captured, 0 missing. The audit found the same closes from the raw log alone |
| Age of the quotes read in the last five minutes before tip | At most 45 seconds at DraftKings and 128 seconds at any book; the limit is 180 |
| DraftKings openers | All 66 games of December 28 and 29 have opened. 62 are eligible; four were listed before registration |
| Forecasts | 62 each from V3, V4 and V5 |
| Two-minute price checks | 37 due, 37 done, 1 unresolved (the December 26 one described below) |
| Faults | 0 |

**The slow provider refresh ended by itself.** Each December 28 game went from one refresh every ten minutes to one every two minutes about 24 hours before
its tip. The four early December 29 games did so at 05:05 to 05:13 UTC on December 28, 36 to 46 hours before tip. The 51 other December 29 games opened 21 to
30 hours before tip and were refreshed every two minutes from the start. No rule, threshold or collector setting was changed.

**A check can still end "unresolved" while many games open at once.** Of the 40 December 30 games that opened on December 29 from 20:46 to 21:32 UTC, seven had
a DraftKings reading 187 to 250 seconds old at the next poll; the limit is 180. The provider had skipped or delayed a refresh for them: in the first hour their readings
came about every two and a half minutes, with gaps up to 278 seconds and once 972. None of the 55 December 29 games had this. By 21:41 UTC it had left seven
more checks unresolved (V3 three, V4 two, V5 two), out of 23 newly due. Our own polls were on time, 116 to 124 seconds apart. The rule is right to call these unresolved.
An earlier version of this page said only openers posted well over a day ahead were at risk; these were posted 26 to 28 hours ahead.

**One late reply.** The 13:28 UTC request on December 28 left on time and was answered after 26 seconds, which made a gap of 146 seconds, the first one above the
registered 135 since registration. No first total at any book fell in it. December 28 has 720 of 720 slots.

**Checked again on December 29 at 15:12 UTC, before the first December 29 tip.** The counts in the table are unchanged and there are no faults. All 2,666
two-minute polls due since registration were made and answered. The clean ratings copy of December 29 was taken by V1's own job at 10:23 UTC, as on
December 26, 27 and 28. The 10:36 UTC inputs run used it to seal December 29, 30, 31 and January 1 again with every game ready (55, 43, 41 and 12). No December 30 game has a DraftKings total yet.

## First eligible openers, December 26, 2026

Four December 28 games opened at DraftKings at 22:08 and 22:18 UTC, 61 to 62 seconds after the provider's own time stamp. V3, V4 and V5 each have four
eligible forecasts, made from states sealed at 10:38 UTC. The audit worked all of them out again from the raw log and found no fault. Counts and clocks only;
no forecast, line move or result was examined.

**The two-minute price check cannot confirm anything while the provider refreshes slowly.** (This was the state on December 27; the section above has the outcome.) One check was due and ended "unresolved". From December 9 to 24 the provider
refreshed DraftKings totals about every 2 minutes, and 0.9% of openers had a quote older than 180 seconds at the next poll. Since December 25 it refreshes
these games every 10 minutes, still so 45 hours before tip (December 27, 00:38 UTC). No college game is played December 25 to 27, which may be why. The next poll then shows the same reading, 181 seconds old, and the registered limit is 180.

* The rule is right to call this unresolved: a repeated reading does not show that the price was still there. Moving the poll by two seconds would pass the limit
  without any new evidence, so the collector was not moved and no registered rule was changed.
* The reverse can happen too: with a little timing jitter the same reading arrives 179 seconds old and may count as "retained". The registered results stay as
  the rule gives them. In April, also report how many retained signals had a newer provider reading at the check; the raw log keeps every reading's time.
  Written down on December 27, before any result was seen.
* Eligible forecasts and the primary measure do not use this check. The secondary "paper return of retained signals" does, and would stay near empty.
* An opener can be up to ten minutes old at the book when the provider first shows it.
* Closing lines need a reading at most 180 seconds old in the last five minutes. All December games had one. If the ten-minute pace lasted until tip, games
  that start at a quarter past or a quarter to the hour would have no close. It did not last: see the section above.

## Ratings repair, December 26, 2026

**Fault.** The ratings copy `20261226T0024Z.json.gz` was downloaded at 00:24 UTC, which was 7:24 PM Eastern on December 25. The save window counted days
in UTC and filed it as the next morning's copy. The contract correctly refused the December 28 revision built from it (`20261226T002418Z`, 0 of 11,
"impossible rating vintage"). The 11 games kept their earlier states, so the log line and the dashboard said "11 of 11" and hid the refusal. December 29
would have had 0 of 56 games. No forecast used the copy: no first quote has been eligible yet.

**Repair, commit `b514845`, live since 04:23:28 UTC.** The first two rows are ChatGPT's patch against `ee356dc`, taken as written after review.

| Change | From |
|---|---|
| Copies count only from 5 AM Eastern, with the same UTC and Eastern date. Earlier ones are set aside untouched and listed in `excluded_ratings_clocks` | ChatGPT |
| A refused revision makes the job fail and is reported on every pass | ChatGPT |
| A pass waits for the ratings receipt, which is rounded up to a whole second, before it seals. In a replay the seal followed by only 0.3 s | review |
| A refusal over the clock alone is tried again; before, it blocked that slate until the inputs changed | review |
| Dashboard and `host.py` show the newest revision apart from the states in use, and list copies set aside | review |
| The blind audit requires each rating to arrive on a later Eastern date. Its old UTC comparison would have missed this fault | review |

No registered file changed (engine, journal, V4 weekly fit, scorer, pricing, policy), so no amendment was needed. The validator was not touched.

**Tested on copies.** The old code repeats the fault and gives December 29 0 of 56. The new code gives 11 of 11 and 56 of 56, and still refuses the original
revision. All 17 older ratings copies count as before. For every ten minutes to April 15, with and without games, the new rule accepted no copy
the contract would refuse and lost no valid morning. Suites: host 164 passed (14 new), V4 68 and 2 skipped, V3 35, V5 study 36, `tests` 161 with the known
Python 3.12 failure, V2 29 with its known failure. A restore from fresh clones kept the early copy, and kept it excluded.

**Verified on the host.** One genuine pass at 04:23:31 UTC sealed December 28 revision `20261226T042331Z`, 11 of 11 from the December 23 ratings. The engine
registered it at 04:24:01, before any first quote for those games. The four first quotes on record are December 29 games, listed before activation and so never eligible. The early copy, the refused revision, earlier states, journals and weekly fits have the same hashes as before.
Backup `16318f8` was confirmed on the remote. Collector and engine were not restarted; no polling slot was missed.

At 05:02 UTC the hourly job ran the repaired code by itself: December 28 `20261226T050210Z`, 11 of 11, and December 29 `20261226T050213Z`, 56 of 56, both
without abstentions and from the December 23 ratings. The engine registered both at 05:04:00; backup `86c1e0c` holds them. The shift change at 05:02 missed
no poll (152 of 152 slots that day).

**First valid morning.** V1's daily run saved `data/forward/ratings_current/20261226T1023Z.json.gz` at 10:23:01 UTC, 5:23 AM Eastern, with its own receipt; its
content differs from the early copy. The 10:38 pass used it: December 29 `20261226T103814Z`, 56 of 56 from the December 25 ratings, and December 28
`20261226T103811Z`, 11 of 11, still from December 23 because that slate may not use ratings dated after December 24 and none exists for that day. No abstentions.
The engine registered both at 10:40:01. Backup `03a3ccc` holds the revisions, commit `2d933a2` the ratings copy. The early copy is unchanged and excluded.

The next evening passed the hour of the fault cleanly: the pass at 00:38 UTC on December 27 (7:38 PM Eastern) took no copy.

**Other clocks checked.** Engine, activation, V4 weekly fit, schedule matching and team lookups use Eastern dates. The request allowance does reset at 00:00 UTC, as
the collector assumes. Two differences remain, neither with an effect now:

* `src/forward_log.py` (V1) has the same window rule. This host runs V1 at 10:23 and 21:23 UTC only, when the rule is right. Left unchanged as production code.
* `ops/evaluate.py` labels weeks with a fixed five-hour offset. From March 15, 2027 tips between midnight and 1 AM Eastern on a Monday would get the previous week's label.

## Status, December 26, 2026, 03:12 UTC

V3, V4 and V5 were registered December 25 at 22:21:42 UTC, before any eligible opener. The window ends with April 14, 2027 Eastern; results open
April 15, 05:00 UTC. One amendment was recorded December 26 at 02:20:41 UTC, also before any eligible opener.

| Part | Class | Evidence |
|---|---|---|
| Odds collector | VERIFIED AND RUNNING | One process. 177 of 177 slots since December 25, 21:18 UTC, none duplicated; six shift changes without a missed poll. The last one (03:10 UTC) was the first on the repaired claim code: claim confirmed on GitHub before polling, next backup pushed over it without a conflict |
| Standby and hourly recovery | VERIFIED AND RUNNING | A standby always waits; the scheduled task runs at minute 41 |
| Private backup and restore | VERIFIED AND RUNNING | Every push compared with the remote; a fresh copy matched 1,592 files and 2,121,149 odds lines |
| Journals | VERIFIED AND RUNNING | Hash chains intact over 21 entries |
| Basketball ingestion | VERIFIED AND RUNNING | 2,234 finished games agree between ESPN and Torvik; hourly |
| Engine, V3, V4, V5 | VERIFIED AND RUNNING | Four first lines recorded, none eligible: all four were listed before registration |
| First-quote audit | VERIFIED AND RUNNING | `ops/audit_openers.py`, hourly, separate code. Prints counts and faults only |
| First eligible forecast | VERIFIED AND RUNNING | Since December 26, 22:08 UTC; see above. December 28 to 31 are sealed in full: 11, 55, 43 and 41 games. Akron at Massachusetts moved from December 29 to 30 |
| Two-minute checks, closing quotes | VERIFIED AND RUNNING | December 28 to January 1: 633 of 640 closes captured, all of them at DraftKings. Checks to January 2, 00:17 UTC: 170 of 170 done, 9 unresolved; see the top of this page |
| Container restart, disk kept | VERIFIED AND RUNNING | Happened twice, no poll missed either time. January 1 at 22:22 UTC: see the top of this page. December 27 between the 02:34 and 02:36 UTC polls: both supervisors were stopped, restarted by hand at 02:35:37, no poll missed, database check and opener audit clean |
| Replacement container | CONFIGURED AND AWAITING DATA | Rehearsed three times from fresh clones, about 5 seconds; has not happened for real |
| April evaluation | IMPLEMENTED BUT INACTIVE | `ops/evaluate.py` refuses to run before the release |
| Second host | BLOCKED BY ACCESS | See "Limits that remain" |

### Independent review and amendment

ChatGPT's commit `896ee21` was tested in a separate worktree. Its new tests fail on the old engine (12 of 53) and pass on the new one, and 210 random
restart runs with 1,680 first quotes kept every rule. The engine part was taken unchanged. The supervisor part had two faults, both reproduced and
repaired in `51a6427`: one unreadable GitHub answer at a shift change stopped collection for good, and a claim made during a backup blocked all later backups.

| Commit | What | Registered code changed |
|---|---|---|
| `896ee21` | Restart guard in the engine, ownership checks | `engine.py` |
| `51a6427` | One writer for the ownership claim; waits out GitHub outages | no |
| `6678e08` | First-quote audit | no |
| `d220b49` | Recovery finds the newest backup on any branch; amendments are backed up at once | no |

Amendment entries: v3 `bee33c4ad2a8`, v4 `ef24570535b0`, v5 `3db0be609fdc`, each with 17 passed checks. Registrations v3 `63a1f33a6700`, v4 `290e2e091216`,
v5 `f3febe17c88c` and every earlier journal line are byte for byte the same. Only the hash of `engine.py` changed (`b571a8ef2b` to `986be6af38`); policy,
weights, thresholds and eligibility rules did not.

### Tests at `e019a4d`

| Suite | Result |
|---|---|
| Paper-trading host (`research_v5/ops`) | 150 passed |
| V4, collector, shadow (`research_v4`) | 68 passed, 2 skipped |
| V3 (`research_v3`) | 35 passed |
| V5 study and 75.9% investigation | 36 passed |
| V6 research | 24 passed |
| Production, backup (`tests`) | 161 passed, 1 skipped, 1 expected failure, 1 failed |
| V2 (`research_v2`) | 29 passed, 1 failed |

Every skip needs a private file that is not in this copy. The two failures are not from this work. `test_an_unchanged_file_after_a_game_day_is_not_called_new` also
fails on the default branch, only under Python 3.12: `src/forward_log.py:217` never closes the ratings file it writes. The host runs that job
with Python 3.13, where the whole file passes; closing the file would be a safe one-line repair. V2's `test_input_fingerprints` pins an old copy of
`data/forward/box_scores.csv`, which production extends every day.

V3 parity: the live code reproduced 233 archived forecasts from three dates with a largest difference of 2.8e-14 points.

### Data quality

* **Live, since 21:18 UTC December 25:** 100% of slots, no failed request, no clock warning. Each request took about half a second.
* **Before:** 48% to 63% of slots on full days in December, and none for 33 hours from December 24, 12:22 UTC. Day by day in `ops/archive_quality.csv`.
* **Replay of the December archive through the rules:** 572 first DraftKings lines, 432 eligible; 400 of those 432 still showed the same number and price two minutes later.
* **Box scores:** three of 2,234 finished games had a box score two points short of the final. They use play-by-play totals and are logged.

## Where things are

| Thing | Place |
|---|---|
| Code | `terpsfan21/BB`, branch `claude/blissful-albattani-l3tll5` (not merged into the default branch) |
| Private records | `terpsfan21/bb-private-data`, same branch name. Its `main` has been stale since December 21 |
| Host | One Claude cloud session, worktree `/home/user/BB-v5`, private clone `/home/user/bb-private-data` |
| Restart | Hourly scheduled task "CBB paper-trading host check", bound to that session |
| Dashboard | https://claude.ai/artifact/LohEgkLZzWYcazRwXccpQy, visible to the owner only |
| Experiments | `registry.csv`, one row per question |

Production V1 in `src/` and `frozen/`, the V2 holdout and the 2027-28 V3 registration were not changed. The collector and
availability files in `src/` gained the version 4 audit switch, which is off unless `CBB_AUDIT_V4=1`, and a time limit.

## What went wrong with the odds data

* The collector ran in the older "Torvik" cloud session as a two-hour background task. Its last poll there was December 24,
  12:22 UTC. The hourly routine that renewed it had been switched off at 12:17 UTC. The API quota was not the cause.
* Before that, no run was scheduled overnight, so every night had a gap of 4.4 to 5.8 hours, and shorter gaps came from the
  two-hour limit. On full days 48% to 63% of two-minute slots were collected (`ops/archive_quality.csv`).
* Backups stopped on December 21 because another clone pushed first. Every later push was rejected while the old script still
  printed "pushed". The new script merges, retries, compares the remote commit and fails loudly.
* 319,461 odds rows from December 21 to 24 were recovered from the old host. December 24, 12:22 UTC to December 25,
  21:18 UTC was never collected and cannot be recovered.

## What the research found

All of it uses seasons that V3 and V4 were built on. Nothing here is an untouched test.

* **V5.** Thirteen variants of combining V3 and V4 were tested. None convincingly beats its parents. V4 has the smallest error in
  predicting the close (1.668 points against 1.746 for V3 and 1.901 for an unchanged line, both seasons). No difference in return survives
  correction for the number of tests. See [study/README.md](study/README.md).
* **Agreement.** Picks where both models reach one point on the same side returned 8.2% on 1,745 picks, against 8.0% on V3's 2,176 and 5.7%
  on V4's 2,953. Against the same number of V4's or V3's largest forecasts there is no reliable gain. In 2026 it kept 881 of V3's 886
  picks. It is registered as V5 because it needs no fitted numbers, not because it won.
* **75.9% in 2026.** It reproduces and no leak was found. V3's link with the final score did not improve (correlation with final minus
  opener .098 in 2024, .093 in 2026). The closing line absorbed 48% of V3's signal in 2024 and 95% in 2026. About 40% of the rise is larger
  moves, mostly because 2026 has no half-point moves. A rule with no basketball data also rose, 56.0% to 64.9%. December's live lines behave less like 2026,
  so 74 to 76% should not be expected. See [investigate/README.md](investigate/README.md).

### Studies of December 26 (`research_v6/`)

* **Game-ID tie-break.** Confirmed: the live rule changes 42 of 9,012 one-point decisions (18 added, 24 dropped, none reversed). Average error 1.669
  against 1.668. V4 as it runs live: 1,128 picks in 2024 (76.0% right direction, 4.9% paper return) and 1,819 in 2026 (89.3%, 6.6%).
* **Agreement at equal selectivity.** V5 gains 0.10 fewer points by the close than V4 taking the same number of picks each week (0.04 to 0.17). Its
  higher paper return is V3's own: 8.4% against 8.3% for V3 alone. The April report should show V4 and V3 at V5's weekly count beside V5.
* **How long an opener lasts.** Unchanged after 2 minutes 97%, 10 minutes 90%, 1 hour 64%, 2 hours 49%.
* **Other books.** DraftKings opens first 29% of the time, FanDuel 56%. First lines without clock times leak later moves; with clocks the effect is 0.49
  points per point of difference (-0.04 to 0.84), not proven. Uneven opening prices point the right way 58% of the time but already charge for it.

* **Size and direction apart.** Nineteen forecasts from twelve models; none beats V4 on error, points gained or return. The chance of a 3+ point move is predictable a
  little, whether the line moves at all almost not.
* **Market change.** The move per point of V3 signal rose from 0.84 in 2024 to 1.93 in 2026 (change 0.84 to 1.36). V4's weekly learning already catches
  most of it. Faster versions gained 0.005 points at best and would have misread the start of three of four seasons.
* **V6.** No candidate is justified. Two proposals for after April 15 are in [../research_v6/README.md](../research_v6/README.md).

## Limits that remain

* **Hosting.** The host is a Claude cloud session. It is not a server. If its container is replaced, polling stops until the next hourly
  check restores it, and the gap stays in the record. The checks use the Claude plan's included allowance. If "extra usage" is switched on for the
  account, they could draw on it after the allowance; the session cannot see that setting, so the owner should keep it off.
  An always-on machine of the owner's would remove this. The owner's computer was not reachable from the session. GitHub Actions
  would need the PropLine key stored as a secret by the owner, and is not suited to a continuous two-minute poll.
* **Old routines.** "CBB data capture" and the V1 forward-log routine are off and must stay off as written: both start a second
  collector. V1 predictions run from this host. GitHub grades V1 on the default branch, so new V1 rows are graded after a merge.
* **Ratings.** No ratings copy exists for December 24. December 28 uses December 23 ratings and says so; December 29 uses December 25.
* **Early V4.** Torvik's daily archive no longer serves past dates, so V4's records this season start on December 8. It grows weekly to its 1,100 cap.
* **Sample size.** One season will probably be a pilot for V5 against its parents.
