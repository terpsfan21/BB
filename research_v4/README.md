# Opening totals • V4 checkpoint • 25 December 2026

This branch is for historical development and isolated simulation. No existing model, workflow, prospective journal or collector is changed. Keep private data out of the public repository. No provider calls are required for this work.

## Research decision

Keep the pinned V3 expanded ridge as the primary paper benchmark. Test the team adjustment in a separate experiment. It improves historical closing error in both DraftKings seasons and four of five book-seasons. Its gain fades with longer information delays, especially in 2024. At equal weekly selection counts it yields more signed closing points in both DraftKings seasons but lower simulated returns. Equal weekly counts require future knowledge of the slate. Never use that retrospective ranking to select a live opening.

- G is the archived season-by-season refit. For deployment use the exact legacy JSON bytes identified by MODEL_SHA and PRE_SHA in pregame/pricing.py. The two solvers differ slightly. The training probe crossed the one-point threshold 8 times in 44,420 rows, so never regenerate the frozen scorer from the comparison solver.
- The weekly model fits an intercept and slope to prior errors, with 300 observations of shrinkage to zero correction. The team model adds the two schools' residual sums, each divided by prior appearances plus 25. Inputs are same book, same season, most recent 1,100 records strictly before Monday less seven days. No results from any blinded journal may enter these updates. Without a separate authorized trailing-label source this candidate stays historical.
- The second implementation uses closed-form normal equations and counters. It checks both outputs to absolute tolerance 1e-11, extends the embargo to 14 or 21 days, removes the cap, isolates the team effect, and shuffles learned team effects 1,000 times per book-season. Shuffles preserve a common mapping within the week and leave unseen teams at zero. This is a diagnostic on reused data.
- matched.py ranks forecasts by absolute size inside each historical week, fixing the count to G at one point. The paired bootstrap samples entire weeks 10,000 times and divides by the total number of signals per draw. The fixed selection stress in erosion.py moves the total against the original side in half-point steps, credits integer pushes, and varies payout separately. It makes no assumption about elapsed minutes.
- All historical point and price results depend on archive definitions. Missing release clocks, prior inspection, model search, and dependence across games prevent prospective claims. See audit/RED_TEAM.md, pregame/README.md and collector/README.md.

## Reproduction

Use Python 3.12 and the inherited research_v3/requirements.txt environment. Work from the project root with the pinned private V3 inputs. Run the audit, collector archive checks and pregame replay as documented in their subdirectories. The collector commit timing diagnostic also needs work4/backup_commits.csv. Never point at a prospective journal.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
set -e
for module in models cutoff distribution economics regime power explain.study explain.solver execution.paths execution.contrast execution.volume team_check matched erosion desk.build
do
  python -m "research_v4.$module"
done
python -m pytest -q research_v4
```

The private offline desk renders from historical summaries, 155 simulated states and 436 development timelines. No network or journal is connected. Reference outputs stay under work4/. The team comparison, matched count, timing stress, capacity and uncertainty tables are team_tests, team_sides, team_placebo, matched, erosion, execution/latency, capacity and power.

## Readiness and data boundaries

The 2026–27 feasibility exercise would end after April 14, 2027 Eastern. It is separate from the V2 holdout and the 2027–28 V3 reserve. The draft in pilot.json is inactive. The simulation journal accepts only simulated states and has no order or outcome interface. No prospective cohort has been registered here.

1. On the original private Linux host, in the service context, use `python -m research_v4.collector.preflight`. It emits booleans, clock evidence and local lock status only. No observed lock cannot rule out a different namespace or another host. Independently confirm service ownership, last success, one writer, persistent disk, clock, provider hard cap, shared usage and zero-cost hosting. Do not launch a second service.
2. Reconcile host poll IDs and timestamps to a verified off-host restore. The old backup script can conceal failed pushes. Check the actual remote SHA. Require 99% complete two-minute slots on a full UTC day, usable prices across all four books, and working recovery before relying on the feed. Do not spend requests to cover missed history.
3. Require sealed schedule, final boxes, history and rating vintages with pre-observation receipts plus a verified identity mapping. Precompute states and timestamp journal registration before the first quote. A retrospective rebuild cannot qualify. Retain the initial listing even when invalid or unmapped.
4. A separately reviewed host adapter must enforce real clock, cutoff, approved versions, durable sequence, one writer, restricted access, backup anchors, automated restart, and shutdown. Verify these before enrollment. The simulation can exercise the decision logic and track original terms and missing closes, but cannot attest a host, enforce a live blind or authorize itself.
5. Predefine a fixed evaluation date and custody controls. During collection expose counts and failures only. Evaluate the paired difference in absolute error against an unchanged opening on every gradable pair. Report coverage and missingness first. Treat results as a pilot when sample or coverage is insufficient. The historical design effect implies about 4,505 pairs for a 0.10-point gain at 80% power and two-sided 5% size. Never stop early based on results.

