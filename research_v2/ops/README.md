# Prospective scoring and blind evaluation

This is an offline shadow pipeline for BB totals v2. It reads the existing data files and writes a separate local SQLite journal. Every stake is zero. No connection to a sportsbook, order submission, deployment, production modification or automated scheduling is involved.

## Reproduce the development check

Run from the BB repository root with the bundled model, NumPy, pandas, SciPy and scikit-learn. Use a checkout of the source snapshot used for this research, including the compressed morning Torvik archives. If the local data is elsewhere, pass `--root /path/to/data`.

```bash
python -m unittest -v research_v2.ops.test_ops
python -m research_v2.ops replay --asof 2026-12-23T16:49:00Z
```

The replay accepts only pre-holdout dates through December 23, 2026 ET. It cannot append to the journal. The original Torvik filename identifies a request minute, so replay **assumes** a five-minute delivery lag. Outcomes are never read by the scorer.

At the pinned BB snapshot, this check yielded 9 pre-tip events and 6 current two-sided DraftKings observations. All six lines had moved from the advertised opener. Two observations were too old and one lacked a quote after the assumed receipt. All nine abstained. A separate clock-controlled integration test using 10:31 and 16:49 UTC as the replayed polling times locked 6 forecasts, then locked 0 on a repeat run. These are functional checks only. Prospective evidence begins after a real freeze.

## Optional forward run after review

Use one environment, an accurate clock and durable, private storage. The commands below illustrate the workflow. The repository's upstream collectors must already be updating their files. The default database is `data/raw/research_v2/locked.sqlite`. Override it consistently with `--db PATH`. Avoid committing the journal to the public repository.

```bash
python -m research_v2.ops freeze
python -m research_v2.ops score
python -m research_v2.ops health
# Only after the release deadline
python -m research_v2.ops release
```

1. Freeze once. The manifest covers model bytes, feature and inference code, operations code, team map and four package versions. A changed manifest fails verification. Archive the returned hash and preserve an independent read-only copy of the journal. Do not create a replacement cohort in response to results.
2. Run `score` each game day as soon as the morning ratings and slate exist, before the earlier of 16:00 UTC and the first known tip. This witnesses the actual ratings bytes locally. Earlier offers are unusable. Run again after each upstream quote refresh, preferably no more than five minutes later. One morning invocation alone is insufficient. If the daily archive is absent, malformed, received late or changed, scoring fails closed. Follow up on missing days and failures.
3. The first qualifying poll per event locks a record. Further polls may log attempts but cannot replace that record. An offer must be the latest observed two-sided ESPN DraftKings quote at that poll, pre-tip, after the journal's rating receipt and at most 15 minutes old. When multiple changes arrive between polls, only the latest one is actionable in the paper protocol. An available book update timestamp must also pass freshness checks. The ESPN log may contain changes only. Missing or old observations cannot be treated as unchanged fills. Record the fraction of the independently scheduled universe missed by the upstream collector separately.
4. `health` counts runs, failures, observed event IDs, failed attempts, locked forecasts and prediction-scale drift. It never reads scores or post-game quotes. The first three counts have different denominators. Failed attempts can repeat. The observed universe omits games that never entered the upstream feed.
5. `release` is blocked until April 15, 2027 at 05:00 UTC. It uses only the latest ESPN final and post-game DraftKings close recorded **before** that deadline and at or after the scheduled tip. Missing outcomes and missing closes are reported separately. Rescheduled games still require independent reconciliation of event IDs and times. A cached result prevents ordinary repeated regrading.

## Input contract

All paths are relative to the data directory.

| File | Required content and role |
|---|---|
| `processed/team_map.csv` | Unique team names and ESPN team IDs, pinned at freeze |
| `forward/predictions.csv` | Prospective frozen-v1 schedule metadata with ESPN ID, UTC run/tip times, season, date, team names and neutral flag. V1 signal and direction are ignored. |
| `forward/ratings_current/YYYYMMDDTHHMMZ.json.gz` | Morning Torvik current ratings, one row per team, fields 1, 4, 6 and 44. Prior-day effective date. A tagged pretip filename is also accepted within the cutoff. |
| `forward/box_scores.csv` | Timestamped completed games, ESPN IDs and both team boxes. Uses total turnovers. |
| `forward/lines.csv` | ESPN DraftKings pre-tip totals, observed opening numbers, both prices and observation times. Post-game records are read only for release. |
| `forward/finals_espn.csv` | Final scores by ESPN ID, release only |

Scheduled team identity comes from the pregame schedule and team map. Only previous-date, already observed boxes are eligible, using the latest available correction on each side. Both teams must map to the D1 list, have reciprocal IDs and matching periods and dates. Malformed boxes are excluded from updates. A receipt cannot guarantee vendor freshness, source integrity or the absence of an unreported earlier tip. The snapshot cutoff uses the known BB slate. No independent feed certifies coverage. The ESPN and historic Torvik box definitions can differ.

## Frozen protocol and interpretation

- Eligible decision timestamps begin **after the local freeze and no earlier than January 1, 2027 at 05:00 UTC**. Earlier records are warmup only. Last eligible game date is April 14 ET. A run crossing the cutoff is rejected. Local SQLite triggers reject ordinary updates and deletes. The journal is an operational guardrail. Administrators could alter it. The repository itself exposes scores, so use an independent custodian and write-once storage for institutional blinding.
- **Primary test** uses every eligible paired close, including passes and moved lines. The statistic is mean absolute error of the predicted close minus mean absolute error of the first eligible live quote, in points on identical games. Negative is better. A two-sided 95% date-resampling interval uses 5,000 draws and at least 10 dates. A negative upper endpoint supports an improvement on this cohort only. Date clustering does not cover persistent cross-day team correlation. An inconclusive result does not justify repeatedly checking or extending this same test.
- Secondary diagnostics include the same comparison against the archived opener, final-total MAE versus the entry quote, 90% interval coverage, opener Brier excluding pushes, signed entry-to-close points and paper ROI. Brier is evaluated on the reported opening strike irrespective of whether that strike was still offered. Positive CLV alone does not establish profit.
- `open_p` and `close_p` are conditional on a decisive result at different reference lines. Their sign disagreement is a diagnostic. The available-line calculation shifts the opening logistic intercept by the point difference times its slope. It cannot account for the information driving the line move. A changed line therefore **always abstains** and those EVs are sensitivity estimates only. Half-point strikes have no push and integer strikes use the historical pooled push frequency. Fair decimal odds use the conditional probability. EV per unit is win probability times net payout minus loss probability.
- Prediction intervals use pooled historical walk-forward errors. The 95% probability band propagates only date-clustered uncertainty in the fitted calibration intercept and slope. It omits parameter, model-selection and regime uncertainty. The one-percentage-point cushion and lower-bound gate are conservative design choices, unvalidated as a joint policy. A paper candidate requires unchanged line, at least three prior valid boxes for each side, at least one percentage point of advantage over the implied break-even probability and a positive lower calibration bound. Other holds include invalid market, stale quote or missing uncertainty. Outcomes include overtime. Paper ROI credits a listed-price win, loses one unit on a loss and returns zero on a push. No cash is risked.

**Decision boundary.** Even if the movement test passes, assess actual fillability, limits, data latency, price-adjusted value and a separate prospective profit test before considering real risk. No performance threshold in this module authorizes live use.

