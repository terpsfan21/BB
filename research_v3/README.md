# NCAA totals V3.1 | Opening corrections

**Development only. No orders.** The primary quantity is the signed change from a sportsbook's opening total to its own close. Estimate the sign, magnitude, probability of no change and time to the first observed point change. Profit and scoring errors are secondary checks. Read OPENING.md for the change of priority before first-listing fits. PROTOCOL.md retains the earlier 60-minute experiment. V1 and V2 are untouched.

## Rebuild in a private workspace

Use a new checkout of the V3 branch, Linux and Python 3.12. If using the code ZIP, place research_v3/ beside research_v2/ on the V2 parent 942ebeb4afc332ba4c82cb1b7a5d4f3e2c60389d. Use BB files from this snapshot, including the archived daily JSONs in data/forward/ratings_current. Restore the owner's games.parquet at data/processed/games.parquet and the V2 processed companions odds_books.parquet, p2_games.parquet, team_map.csv and pbp_features_discovery.parquet. Use the V2 ZIP for the original results and work/replicate/ans.parquet, or follow the V2 --core command below to regenerate the latter.

Use a private checkout of bb-private-data at d5619c75c32e500da843ee3865ced4e1f8abc505 with history available. Local setup below assumes access and a fresh development directory. Keep all raw files, intermediate output, model artifacts, journal files and personal reports private. Never place data in research_v3/. The scripts do not call PropLine. Do not run the upstream collector.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r research_v3/requirements.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PRIVATE=../bb-private-data
mkdir -p data/raw work3
test "$(git -C "$PRIVATE" rev-parse HEAD)" = d5619c75c32e500da843ee3865ced4e1f8abc505
test ! -e data/raw/propline && ln -s "$(realpath "$PRIVATE/data/raw/propline")" data/raw/propline
python -m research_v3.restore "$PRIVATE"
test -e work/replicate/ans.parquet || python -m research_v2.run --core --out work/replicate
python -m research_v3.identity.run --lines "$PRIVATE/data/raw/cbbd/lines" --games "$PRIVATE/data/raw/cbbd/games" --processed data/processed --out work3/identity
python -m research_v3.store
python -m research_v3.basket.early
python -m research_v3.speed
python -m research_v3.openers.data
python -m research_v3.openers.study
python -m research_v3.openers.families
python -m research_v3.openers.curve
python -m research_v3.openers.transfer
python -m research_v3.openers.report
python -m research_v3.impact
python -m research_v3.probe
python -m research_v3.panel
python -m research_v3.models
python -m research_v3.evaluate
python -m research_v3.market.study
python -m research_v3.red.replicate
python -m research_v3.ops.desk
python -m research_v3.ops.journal
python -m pytest -q -p no:cacheprovider research_v3
python -m research_v3.finalize
```

The local-only archive builder assumes the pinned snapshot. Before rerunning on a different cut, fork the experiment and establish a fresh study design. Use no results from January through April 2027. A new study needs separate storage, release times, and authorization. This research version creates no schedule and does not freeze a prospective cohort.

## Output map

- store and health build observations.parquet and totals.parquet, plus the legacy change-only table. pl_event is the feed ID. canonical prefers ESPN after unique opponent and time reconciliation. Team IDs follow provider orientation. Empty NCAA and suspension fields are unknown. age and mins are seconds since delivered and minutes to tip. First and last observed are archive descriptors. The last field is forbidden at scoring. price1/price2 mean over/under for totals and home/away for sides. First valid observations are not necessarily openings.
- event_map.csv records ambiguous and conflicting IDs, missing_schedule.csv records fixtures absent during the window, and poll_audit.csv preserves heartbeats and missing slots. unavailable.parquet is a sparse audit of the provider-event lifecycle during observed polls. Presence bits 1, 2, 4 and 8 denote DraftKings, FanDuel, BetMGM and Pinnacle respectively. Zero means none seen. Empty failed_polls.csv and rejected.csv mean no explicit records survived. Do not infer zero failures or suspensions.
- identity/ contains verified schedule-based historical keys, archived prices and exclusions. No outcomes are used in the link. The ESPN odds archive 2024–26 still relies on inherited ID linkage. Keep it separate from independently linked CBBD, whose final reported fields have no execution timestamps.
- basket/ contains the D−4 and D−1 historical studies and earlier independent forecasts. openers/ holds annual nested fits and comparisons. See their READMEs. expanded.json is the candidate, trained only through season 2026, for conditional repricing. In openers.curve call prepare(model, basket_record, receipt_utc) before publication. Retain the input receipt manifest and hash separately. Pass the saved curve to reprice(curve, observed_utc, opening_total) on a later observation. This gives predicted points and predicted close, never an executable instruction. A timestamp alone cannot prove the vintage.
- speed/ is the timestamped first-DK study. The first raw observation must be valid, exactly match scheduled tip, have a prior independent forecast, and have no earlier retired DK observation. The main evaluation needs a preceding heartbeat 105–135 seconds earlier. It includes no retry after a failed first price. fit trains on completed earlier game days and the full usable discovery history. It selects a penalty on at most four past decision dates. Day cutoffs are UTC. Timing classifiers fit independent binary events conditional on an observable path. Their outputs are not guaranteed to form a coherent survival curve. A missing path is censored. No under-two-minute latency result is claimed. Reported-open agreement is retrospective sensitivity only. Publication time and acceptance remain unknown.
- panel, models and evaluate build the separate DK horizon study. first in that study is the first eligible quote in the main feeds. Use speed/ for strict first-record analysis. V3B learns point changes to the last fresh DK quote within five minutes. V3C and V3E are counterfactual with 48-hour score latency. C_strict has no usable training window. Panel V1 adds the original signal to the strike. V2_replay uses retrospectively revised inputs, never a receipt-qualified prediction. hypothetical.csv maps means to rounded Normal sigma 17 at a 2% EV gate for standardized comparisons only. V2 original bets and probabilities are unchanged. The stricter all-four V3D analysis and sensitivities are in market/.
- impact uses observed two-sided price pairs, one unit risk with pushes refunded, same-side retention across consecutive polls and no accepted orders. Archive rows are idealized. Missing reobservations contribute zero to per-opportunity profit. CLV in points equals side times closing minus entry line, positive toward the forecast. Price CLV is model-implied expected profit under a rounded normal centered on the no-vig close, with refunds. Single-book studies use own fair close. The four-book panel excludes the target from reference pricing. Book timestamps can reflect delivery without price movement.
- probe compares refreshed early ratings and the repaired collision sample. red independently checks raw paths and refits the primary regression with a different solver. finalize verifies counts, manifest hashes and the V2 remaining-move reproduction. registry.csv indexes rows in each evidence file by 1-based data record. They include sensitivity and reporting rows, not thousands of independent hypotheses. Multiplicity within each named test family is primary for exploration. The registry adds an intentionally conservative global sensitivity across available p-values.
- ops renders the capped CBB-V3-Desk.html and supports private zero-stake journals. Never present the historical sample as current pricing. The development scores, V2 locked journal and any future V3 or comparison journal are strictly separate. No evidence of a V2 freeze was accessible here.

## Controls and unresolved dependencies

A working private host, recent health and backup metadata, real before-open box receipts, suspension/reject capture, a denominator of requested games, and a publication clock remain essential. Opening history entitlement is unverified. Use a provider dashboard or an existing redacted plan record without polling paid routes. For prospective operation preserve the existing V2 holdout and require separately approved custody, fixed manifests and protected journals. The research logs do not provide sportsbook acceptance.

The integration already exists in src/poll_propline.py, src/export_hub.py and src/player_availability.py. Audit and instrument that single service after approval. Do not add a second poller. The health summary uses the 120-second grid, first and last partial days inclusive, and ignores wall time outside the archive. Failure logs from the Linux host were not separately available.

