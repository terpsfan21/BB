# NCAA men's totals • experimental v2

**Use for research and paper monitoring only.** The experiment predicts some movement from archived openers. It lost to the available game-day quote as a forecast of the close. No evidence here supports allocating capital. All orders are disabled. V1 and the existing data collectors, public dashboard, workflows and alert paths are unchanged.

## Rebuild

Use a checkout of the research branch based on BB commit `cfcd45b71e54f4f51807a8f05c77208ecd06a688`. Run from the repository root on Linux with Python 3.12. When using the results ZIP with a clean copy of the base commit, apply its research_v2.patch once from the BB root. Skip the patch on the research branch. The core numerical libraries, tree models and city gazetteer are pinned. The xgboost-cpu wheel targets Linux x86-64. The existing BB suite has its own requirements.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r research_v2/requirements.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s research_v2 -t . -v
python -m research_v2.run --out work/replication
python -m research_v2.independent.verify --compare work/replication/ans.parquet --replay work/replication/replay.parquet
python -m research_v2.independent.remaining
python -m research_v2.ops replay --asof 2026-12-23T16:49:00Z
```

The main runner verifies the checksums in inputs.json before reading the development data. For a faster rerun add `--core` to skip the 17-model sweep and the associated registry build. Use a fresh output directory. It creates a JSON model, the penalty history, the per-event Parquets, and CSV summaries, including a market subdirectory. Verification writes independent aggregates beside its code. No fresh downloads or API keys are required after installing dependencies and checking out the pinned data. The optional masked recovery test requires a separate authorized CBBD archive supplied via `--lines`. No private raw observations are bundled. Use the latest checkout with a separate private journal for future scoring. Never run development selection on that journal.

The as-of data collection was pinned on December 24, 2026. Settlement is through December 23. Results from later games do not belong in this development run. The research CLI fails on changed input files. Use a pinned checkout rather than editing the hash list.

## Model card

* Unit of observation is one D1 game, including overtime. Season denotes ending year. The original 33-factor frozen model is reconstructed on precisely its eligible slate. Its stored scores are used only for a checksum and input-dependence test.
* The historical v1 benchmark refits its original features each season with the repository's leave-one-out RidgeCV grid, learning means and standard deviations from older rows. It preserves imperfect archived roster and pooled style priors. No v1 parameter learned on a later fold is used as an out-of-sample coefficient. The threshold of 1.5 was selected in earlier research on this same period.
* V2 uses 33 closing-error features and 35 movement features. Daily D1 box sums are shifted a full date within team and season. Both teams must have a usable box to update. Five pseudo-games shrink toward the strictly earlier season environment, anchored by 500 synthetic team-game weights on explicit round constants. No made-up games enter training or grading. Ratings must carry the preceding date. Inputs are symmetric, ignore end-of-season rosters and do not depend on the day's other future matchups.
* One model estimates final minus close. The second estimates close minus opening total. The closing number is a training outcome only. Expected total at open equals the opener plus both conditional estimates. Their sum is a forecast, not proof the archive opener was available. Adding only the closing-error forecast to the posted close is a separate diagnostic. Never reset the opening model to a later strike.
* Expanding fits begin with 2016. In 2017 the ridge penalty is 0.2 times the training count. Thereafter each head chooses the smallest cumulative squared error across earlier held-out seasons, from 0.002, 0.01, 0.05, 0.2, 1 and 5 times training count. Standardization and ±5 SD clipping use training parameters. A season without openers adds no validation loss to that head. Logistic calibration estimates P(over | no push) using earlier walk-forward forecasts only. Intervals use earlier forecast errors. No return optimization determines the penalty.
* The development sample has 59,897 games, 50,997 closing labels and 40,164 paired opening and closing labels. Tests begin in 2019. Comparison uses 39,185 matched closes across eight seasons and 28,771 matched opening games across six seasons. No usable archived openers in 2022 and 2023. Historical opening quotes are idealized reference strikes. In particular the day's closing information, sportsbook identity and availability cannot be reconstructed from the original line field alone.
* Point errors are forecast minus result. Forecast comparisons use aligned events. The historical v1 probability is a supplemental logistic mapping learned on older walk-forward v1 predictions, unavailable in 2019. Use paired.csv for fair probability comparisons. It is not a native v1 output. A market probability of .50 is a simple benchmark. No push is counted as a loss.
* In the diagnostic historical ledger v1 uses its ±1.5 rule. V2 needs a one-percentage-point cushion above the actual or scenario break-even probability. Returns divide profit by all stakes including refunded pushes. Daily Sharpe is the unannualized mean of active-day unit results divided by their sample SD with zero reference return. Maximum drawdown uses end-of-day cumulative flat profit from zero. Pooled ROI intervals resample calendar weeks within season with 2,500 repetitions. The short December sample has too few weeks for this method. Use the market and independent day-cluster results instead.
* Executable evidence is much narrower. The 2027 season v1 log uses the earliest eligible prospective prediction, then the first complete DK quote at or after the run and before tip, one per ESPN event. The reconstructed candidate sample uses the first such quote from 05:00 Eastern on game day with a known opening strike, archived ratings and prior-date box updates. Most boxes arrived later. This is retrospective. The coded daily shadow policy has stricter receipt gates and is a new, unvalidated rule.

## Experiment guide

| Output or module | Interpretation |
|---|---|
| checks.json, choices.csv, model.json | Integrity tests, year-by-year tuning and reusable two-head coefficients |
| forecasts.csv, returns.csv, movement.csv | Matched point and price tests by season, cohort and reference line |
| intervals.csv, reliability.csv, paired.csv | Coverage, mean predicted vs observed win frequency and differences on identical games |
| architectures.csv and architectures_by_season.csv | Expanding annual comparisons against the closing number, including a three-season rolling alternative |
| ablation.csv, followup.csv, pbp.csv | Remove or add one block. Positive gain means the feature helped. Some blocks overlap. |
| registry.csv | 64 quantitative tests, day-cluster intervals, family and pooled Benjamini–Hochberg adjustments |
| sensitivity.csv, subgroups.csv | Hypothetical vig and thresholds, then overlapping splits. No post hoc subgroup becomes a rule. |
| timing.csv | First announced quote and only previously received closes, with daily refits after 250 events |
| market/README.md | Same-book prices, slippage, stale data, latency, risk and Holm-adjusted pairs |
| independent/verify.py and remaining.py | Independent fitted-value, identity, event timing and pricing checks |
| ops/README.md | Separate paper journal, monitoring and release commands. No scheduler is installed. |

Feature sweeps use fixed 0.2 × n standardized ridge unless noted. Movement follow-ups use fixed 0.002 × n as an exploratory sensitivity. For architecture comparisons, Lasso and Elastic Net have fixed penalties. Boosters use conservative fixed shallow configurations. The additive model is ridge on spline bases. The Gaussian hierarchical comparator uses a team random intercept with 100 observation-equivalents of shrinkage and a separate coefficient prior, solved by penalized least squares. The stack learns from prior-season held-out predictions. The possession comparator models full-game pace and combined points per possession separately. These are fixed benchmark specifications, not exhaustive tuning of all model classes. The selection grid applies only to the two primary ridge heads.

Time-dependent extra factors include strictly lagged rest, congestion, prior opponent ratings, form, overtime history, shooting variance and an Elo update delayed until date end. Travel is a proxy between prior-season modal home cities, with a known-distance indicator, no actual itinerary, neutral trips or verified DST. Coaching continuity uses season-first labels after a preceding team game. The late-score study uses already-lagged discovery features on a subset with no same-day ambiguities. Missing injury history, before-tip roster snapshots and exact intentional-foul events remain excluded. See the research report for limitations.

Statistical tests describe exploratory samples. Day-cluster sandwich tests use a t reference and normal-approximation intervals. Weekly resampling preserves short-range dependence but cannot resolve long-term regime changes. Comparisons in the registry, subgroups and book stress tests have separate correction families. The price tests compare net return per opportunity including passes. Neither an adjusted p-value nor a positive historical ledger confirms executability.

## Boundaries

The model under artifacts is ready for offline replay. The v2 pipeline is independent of production, has no wager function, and is not scheduled. A genuine prospective test requires the local freeze and repeated pre-tip collection after review. Its first eligible date is January 1, 2027 and the release gate is April 15, 2027. The historical results are development evidence. No untouched prospective result exists yet.
