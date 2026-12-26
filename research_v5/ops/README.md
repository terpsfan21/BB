# Paper-trading host

Zero stake. It watches DraftKings opening totals for college basketball, records what V3, V4 and V5 forecast at the first
quote, and saves the closing quote. It has no betting account, order code or paid service. Until April 15, 2027 05:00 UTC
only counts, clocks and failures may be looked at.

## Start, stop, restart

Run from the repository root. Both repositories must be cloned side by side: `BB-v5` (or `BB`) and `bb-private-data`,
each on branch `claude/blissful-albattani-l3tll5`.

```bash
python3 scripts/backup_private.py --restore                         # a new machine only: bring the private files back
uv venv -q --python 3.12 .venv && uv pip install -q --python .venv/bin/python -r research_v3/requirements.txt
.venv/bin/python -m research_v5.ops.supervise --max-seconds 3300                 # the working shift
.venv/bin/python -m research_v5.ops.supervise --max-seconds 3300 --wait 3900     # the standby, takes over by itself
```

* **Stop:** send SIGTERM to `research_v5.ops.supervise` (or stop its background task). The collector and engine stop with
  it. To stop for good, also switch off the scheduled task and end the standby first.
* **Restart:** start the two commands again. A second supervisor on one machine waits or exits. A supervisor on another
  machine refuses while the first machine's lease (in the private repository) is under 3 hours old. The exception is a
  replaced container of the same cloud session, which may start at once because the old one no longer exists. Use
  `--take-over` only when the old machine is known to be stopped.
* **Look:** `.venv/bin/python -m research_v5.ops.status`. Logs are in `data/raw/v5_ops/*.log`.

A gap in polling is recorded and never filled in. A first quote after a gap is marked and is not a signal.

## What runs

| Part | When | What it does |
|---|---|---|
| Collector (`src/poll_propline.py`) | every 2 minutes, availability every 15 | The only program that calls PropLine. About 816 of 1,000 daily requests; it stops at 40 left |
| Engine (`engine.py`) | within a second or two of each poll | First quotes, forecasts, two-minute price check, closing quote |
| Ingestion (`ingest/`) | hourly | Scores, box scores, ratings, schedule; sealed inputs and V3 states for the next days |
| V4 update (`v4_weekly.py`) | checked every 6 hours | Seals the coefficients of each game week once. Blind: prints dates and counts |
| Backup (`scripts/backup_private.py`) | every 25 minutes | Pushes private files and compares the remote commit. Any failure is a nonzero exit |
| Restore check (`restore_check.py`) | every 12 hours | Clones the backup afresh, compares every file, checks the journal chains |
| First-quote audit (`audit_openers.py`) | hourly | Works every first quote, price check and close out again from the raw log and the sealed inputs, without the engine's code. Shows counts and broken checks, never a line or an outcome |
| V1 forward test | 10:23 and 21:23 UTC | The unchanged production model; its logs are pushed to the working branch |

Only the first two need to be alive all the time. Everything is a child of the supervisor.

## Records

`data/raw/v5_ops/journal/<stream>/<month>.jsonl`, private. Every line carries the hash of the line before it, so an edit,
a removal or a reordering breaks the chain. `opportunities` has the first listing of every game and book, with the rule it
broke if any; games that never got a DraftKings total are entered at tip. `v3`, `v4` and `v5` start with a registration
(time, rules, code and model hashes) and hold only their own forecasts. `closes` is separate and is not joined to
forecasts by anything except `evaluate.py`. The rules are in `policy.json` and are copied into each registration.

`activate.py` registers a model. It runs the tests and live checks first and refuses if one fails. The time it writes is
the time it ran.

The last hash of every journal is written to `anchors.csv` in the public repository twice a day. The hashes show nothing of
the forecasts; they prove that nothing was added, changed or cut off later. `evaluate.py` refuses journals that lost an anchor.

**Not to be opened before the release:** anything under `journal/`, `v4/training.csv` and `v4/<week>.json` (the V4 inputs hold
past line moves), and the quotes of finished games in the collector's database.

## Changing code after registration

* `policy.json` cannot change. The engine does not start with any other rules than the registered ones.
* Five files decide a forecast (`CORE` in `engine.py`). The engine refuses to start when one of them differs from the
  registered hash, and neither the hourly check nor the V1 job merges a branch that changes one.
* To repair such a file: commit the fix with a test, then run `activate v3 v4 v5 --amend "what was wrong"`. The reason, the new
  hashes and the time go into the journals. An amendment must never change a rule, a weight or a past entry.
* Everything else (ingestion, backup, dashboard) may change; the hash of all running files is journaled at every engine start.

## Known limits

* V4 trains this season only on games since December 8, because earlier Torvik ratings can no longer be downloaded.
* When DraftKings vanishes from the feed and returns, the games that are new in that poll are not eligible (`book_was_out`).
* Polls missed while the engine was down are read afterwards; their first quotes are recorded and are not eligible.
* The host is a Claude cloud session, not a server. The scheduled task looks at it once an hour and starts what is missing.

## The risk of running in a cloud session

What can go wrong, and what happens then:

| Event | Effect | Recovery |
|---|---|---|
| A process dies | The collector or engine is back within seconds; its polls are read in order | the supervisor |
| A supervisor dies or reaches its time limit | At most one poll is late | the standby on the same machine |
| GitHub does not answer | None for about 2 hours 45 minutes after the last confirmed claim; then polling waits for it | the claim in `lease.json` lasts 3 hours |
| Both supervisors are gone, machine alive | No polls until the next hourly check: up to 60 minutes | the scheduled task |
| **The machine is replaced** | **No polls until the next hourly check plus 1 to 3 minutes. Up to 25 minutes of records after the last backup are lost** | the scheduled task clones, restores and starts; rehearsed December 26 |
| The Claude plan's usage limit is reached | The two running shifts finish (up to 110 minutes), then nothing starts until the limit resets | by itself, at the next hourly check after the reset |
| The scheduled task is off, or this session is archived | Everything stops within 110 minutes | only a person can see it: the dashboard's clock stops |

Nothing missed is ever filled in. First quotes from a gap are recorded as not eligible, and games never seen are recorded as such.

There is no published guarantee of how long such a machine lives. A second way to collect would remove most of this risk. It has to be a
place where the owner puts the PropLine key, because the key exists only in this environment's network proxy:

1. **A computer that is always on** (Mac, PC, Raspberry Pi). Free. Same code: `host.py` prints the two commands. The lease keeps two
   machines from polling at once.
2. **An always-free cloud machine** (Oracle Cloud and Google Cloud offer one). It needs an account in the owner's name, usually with a card.
3. GitHub Actions is not suitable: its timer runs at most every 5 minutes and is often late.

Paid extra usage stays off. PropLine allows 1,000 requests a day; the collector plans 816 and stops with 40 left.

## April 2027

1. The window closes at the end of April 14, Eastern. Leave the host running until the last game's close is saved.
2. On or after April 15, 05:00 UTC, run `.venv/bin/python -m research_v5.ops.evaluate`. It refuses earlier.
3. Read coverage and missing closes first, then the primary measure: how much smaller the error of the predicted close is
   than that of an unchanged opener, on every eligible game with a close, with an interval that resamples whole weeks.
4. Then direction, closing value, the V5 agreement tests and the paper return of prices that lasted two minutes.
5. About 4,500 graded games are needed to detect a 0.10-point gain with 80% power. Fewer than that is a pilot.
6. Keep the first output file. Any other cut of the data is exploratory and should say so.

The V2 holdout and the 2027-28 V3 registration are separate. Nothing here reads or changes them.
