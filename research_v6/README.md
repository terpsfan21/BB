# CBB opening totals · V6 historical comparison

This is a separate, offline research branch based on V5 commit cc7c2d9b1aecf6b9b26a8168b76f65bcf57b7309. The comparison specification was saved in e405adde5e0822771443233a6b3a44900686aadb before running the new models. Earlier research informed that specification. These seasons are development data. Nothing here changes ingestion, collector processes, protected cohorts, model registrations, paper trading or grading.

## Hypothesis

V4 estimated school corrections after the weekly calibration, using a hard cutoff on which games count. V6C jointly estimates the correction for each school and the opponent it faced. Prior games lose half their weight every 35 days. Three rounds of robust reweighting limit the effect of large surprises. The price term lets the listed over and under odds shift the forecast at the same line. Its Gaussian conversion is an approximation. The two prices are normalized to remove their common margin. No closing price is a feature.

The primary outcome is the equal-season mean of paired closing-line MAE improvements over deterministic V4 for DraftKings. Evaluate each season separately first. A favorable result qualifies V6C for further research only. Use design.json for the exact initial constants and comparison. Other diagnostics are exploratory. No live promotion, new journal, stake or service interface is provided.

## Reproduce

Use a disposable, private copy of the project with Python 3.12 and the versions in research_v5/requirements.txt. Run from the parent of research_v6 and research_v5. Only the four inherited files __init__.py, models.py, execution.py and timing.py are needed from research_v5.

Supply these unmodified historical files from the original V3, V4 and V5 private research bundles.

- work3/openers/families.parquet and work3/totals.parquet
- work4/candidates.parquet
- work5/predictions.parquet, work5/shadow_diagnostic.parquet and work5/december_firsts.parquet

The pipeline checks the file digests. It uses explicit pairs through season 2026 for model results. Only the separate timing diagnostic uses December 9–21, 2026 observations. The timing data predate this work and supply no V6 outcomes. Use a new directory for outputs and keep all private data outside source control.

Run `sh research_v6/reproduce.sh`. For synthetic tests alone, run `python3 -B -m unittest discover -s research_v6 -t .`.

## How to read the private results

- panel.parquet contains frozen out-of-sample V3 and V5J predictions, V4 in archived and deterministic versions, V6 variants, and additive V6C contributions. Positive movement means the total rises. V3 is the season-specific historical refit. Its live counterpart uses separate pinned weights. V4 orders by date then immutable row ID before applying the 1,100-game cap.
- fits.csv records the training boundary and sample size. Weekly fitting uses one book and one season. A strict gap excludes games on the boundary. No observed game outcome enters the V6 feature matrix. Monday boundaries are date approximations. The archive cannot prove what was available at actual first publication. V6D additionally requires an existing four-day basketball-only projection. The market timing diagnostic cannot substitute for these missing receipts.
- scores.csv reports closing forecast error, direction on changed lines, balanced up/down recall, and the favorable fraction across all pairs including flats. The zero model holds the opening line unchanged and makes no directional calls. Its directional columns count no hits by construction.
- contrasts.csv reports reference loss minus model loss and gains in favorable and directional rates. The reference V4 is the stable-order version. For the two delayed refits compare V6C_14 with V4_14 and V6C_21 with V4_21. A second comparison keeps V4 at seven days. The equal rows weight each DraftKings season 50%. Intervals resample whole Monday weeks with replacement 10,000 times within season. They condition on the fitted predictions. They cannot remove prior selection, dependence between weeks or source changes.
- audit.csv separately rebuilds the main model with a dense, penalty-standardized solver and reversed training order. Omitting one school or week there changes grading only. weeks.csv, splits.csv and the delay files give sensitivity diagnostics. Large-move exclusions and disagreement groups are post-analysis checks.
- signals.csv separates one (absolute forecast at least one point), top20 (ex-post top fifth by size within each week, count rounded up, ties by record ID) and trailing80 (exploratory threshold at the 80th percentile of the last 1,100 eligible earlier forecasts, one point until 200 are available). Only top20 uses future slate information and cannot select in real time. See thresholds.csv for weekly cutoffs.
- economics.csv gives paired differences against earlier models. stress.csv keeps original calls fixed and worsens entry. A positive signed advantage is a favorable move between the hypothetical entry and the close. For overs this is close minus entry. For unders it is entry minus close. The quoted price proxy values the entry using a rounded normal fit to the margin-adjusted close, assumed SD 17. It excludes missing close prices. Simulated returns risk one hypothetical unit using final scores with pushes refunded. They do not establish acceptance, latency or profit.
- probabilities.parquet, brier.csv and confidence.csv contain a separate exploratory distribution. A Student t with seven degrees of freedom uses lagged forecast errors clipped at seven points and 120 variance-prior observations at SD 2.3. The estimated probability of an integer move starts at 40 out of 60 and updates from previous close grids conditional on opening fraction. Tail probabilities apply the rounding grid before the event threshold. A favorable call excludes flat lines from successes but keeps them in the denominator. Bands are descriptive. The V5J comparison uses the same realized binary targets. A lower Brier score is better.
- timing.csv and timing_events.csv study the median simultaneously observed competitor line for each book. Require a valid initial sighting with schedule linkage, an earlier poll 105–135 seconds before it, a provider update after that poll, and at least one point of disagreement. Follow contiguous polls until first observed change or a break. A gap, invalid quote, tip change or missed poll censors further tracking. A two-minute hold requires the same strike and selected price through the first poll at or after 120 seconds. The close proxy is a later valid same-book observation in the final five minutes. Legacy quotes cannot prove market availability, order acceptance, first publication or continuous monitoring.

## Boundary with the existing pilot

Keep all active processes and registered rules unchanged. V6 requires approval of independent lagged labels and a new, separately frozen protocol before any future prospective use. The research scripts have no entry point for pilot data. Do not feed blinded results back into these models or treat simulations as prospective records.
