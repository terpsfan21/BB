# Opening totals · Phase 5

This directory contains historical research and isolated tools. It has no scheduler, supplier calls, order interface, activation flag or live reporting connection. Do not publish inputs, outputs or any operational store. The research code does not need the V2 holdout, prospective results or the future V3 reserve.

## Reproduce in a private directory

Use Python 3.12 with the versions in requirements.txt, the research_v5 directory from this branch and these private historical files in their original paths.

- work4/candidates.parquet and work4/regime.parquet from the private V4 bundle.
- work3/totals.parquet from the private V3 bundle. This is the December development capture only.

- work3/health.json and work4/pregame/availability.csv for the dated evidence panel.

Run `sh research_v5/reproduce.sh` from the parent directory. It writes files under work5. Keep that directory outside version control. The private archive hashes are pinned. Tests alone run without any private data with `python3 -B -m unittest discover -s research_v5 -t .`. The registry records model identity and inactive status. The pin for the primary scorer is the original artifact in V4 pregame pricing. The historical G series is a season-wise refit, not those deployment bytes.

## Forecasts and decisions

Pair explicit game totals by book, season, date and row ID. Ignore mixed warmup markets for second-stage fitting. Preserve the existing V3 and V4 chronological out-of-sample forecasts. Each Monday admit previous observations for the same book strictly before Monday less seven days. These are retrospective game dates, not release receipts. Score each model on every pair. The default gate is at least one point in absolute movement. The prior seasons have been inspected in development.

| ID | Point estimate and selection |
|---|---|
| V3 | Historical G. Pinned V3 remains the proposed paper benchmark. |
| V4 | Weekly team correction with the archived date ordering. |
| V5A | Arithmetic mean. |
| V5B | Convex blend using prior-season squared validation error, penalty 100 toward equal weights. |
| V5C | Mean forecast. Both forecasts must qualify with the same sign. |
| V5D | V3 qualifies, V4 agrees in sign. |
| V5E | V4 qualifies, V3 agrees in sign. |
| V5F | Weight by prior conditional direction accuracy above chance within size bands. Add 60 neutral cases and floor the weights at .025. |
| V5G | Fit positive and negative realized movement components on every eligible example. Use the difference of nonnegative ridge predictions, shrinkage 150. |
| V5H | Convex blend with a rolling 1,400-game squared-error objective, penalty 80. |
| V5I | Require a one-point mean, sign agreement and a gap no larger than the earlier 75th percentile. Default gap .5 before 200 games. |
| V5J | Mean of a conditional half-point distribution. Gaussian kernel on V4 at bandwidth .38, weight .25 for unlike opening fractions. Shrink toward 60 discretized normal observations centered at V4 with SD 2.3. Endpoints at ±40 collect tail mass. |

G, H and J use at most 1,400 prior rows. The current score and closing fields never enter the predictor interface. V5J confidence is the total probability of a move in the forecast direction. Thresholds use the earlier same-book 50th, 75th, 90th and 97.5th percentiles with at least 500 prior forecasts. First seasons are unrated. All tier rows are hypothetical, including pass. Do not promote without independent monotonic validation.

## How to audit the output

- predictions.parquet, training.csv, movement.npz and thresholds.csv preserve row forecasts, fit boundaries, probability mass and confidence cutoffs. selection.csv selects among all versions using earlier seasons only. The outer season keeps its weekly updating rule.
- forecasts.csv contains absolute error in points across every game. Positive gain favors the candidate over V4. Paired 10,000 whole-week draws give percentile intervals and centered two-sided bootstrap p-values. Holm adjustment covers all 50 V5 versus V4 book-season tests including repeated estimators. Four-week samples are particularly unreliable. Other comparisons are exploratory.
- signals.csv, pairs.csv and stress.csv separate selection quality from forecast accuracy. Direction excludes unchanged lines. Balanced accuracy averages up and down recall. Signed closing advantage is side times close minus open, less adverse drift. Listed returns risk one hypothetical unit with pushes refunded. Price-adjusted closing value uses a rounded normal calibrated to the closing no-vig price, SD 17, with 15 and 19 sensitivity. It is a proxy. See execution/ for pooled and season-balanced comparisons, magnitude matching and uncertainty. Pooling across books would double-count some games.
- calibration.csv and calibration_bins.csv evaluate probability accuracy including flats. CRPS integrates squared CDF error at half-point spacing. The point-distribution scores repeat across targets for the same book-season. tiers.csv and upper_tail.csv compare preceding-season thresholds, including simpler V3 and V4 cutoffs.
- validation/ independently reproduces the V4 correction, decomposes year differences and checks concentration, tie order and outliers. sensitivity.csv rebuilds the shadow with fixed row IDs and seven- or 21-day delays on both V4 updates and V5 training. The proposed stable7 rule fixes the row order before applying the trailing 1,100 cap. The archive quicksort is preserved separately.
- timing.csv is a separate December experiment. Require a valid mapped first observation with matching scheduled tip, a previous poll 105–135 seconds earlier and a provider update after that poll. The median of available other books must differ by at least one point. Source quotes must be within 180 seconds at decision. Compare previous and simultaneous observations separately. Closes are later valid quotes within five minutes of scheduled tip. Missing observations censor retention. Follow the initial strike and selected price through the first poll reaching each horizon. Intervals draw UTC start days 10,000 times. These first sightings cannot prove first publication, a documented absence, order acceptance or usable basketball vintages.
- CBB-V5-Desk.html is an offline historical report. Its operational section is a dated snapshot. No prospective outcomes are included.

## Operational boundaries

See ops/README.md for the original-host check and backup drill. The private input receipt component accepts only approved, already collected byte payloads from a trusted caller. It has no source connector or automatic intake. The code timestamps local byte receipt, verifies a chained append-only SQLite log and returns a conservative availability time after commit. A caller must validate the schema, omit credentials, archive independent anchors and persist the returned availability bound before a first listing. An interrupted or unanchored write is ineligible. Local triggers cannot stop a database owner from rewriting the file.

Never mix pilot labels into V4 updates. Require an approved independent source of past labels, externally trusted clocks, verifiable advance registration, single-writer control, blinded storage, disjoint cohorts and successful recovery before any activation. A fee cap, quota headroom and a full day of reliable coverage must be established independently. Freeze at the end of April 14 Eastern. No interim performance review.
