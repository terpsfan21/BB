# Independent checks

After generating the V3 estimates, market stream and opening predictions, run the following from the project root.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m research_v3.red.replicate
```

This script reconstructs totals and quality screens directly from the pinned private compressed and flat CSV archives. It uses the shared outcome-blind identity crosswalk, tests unique IDs and rechecks team pairs and schedules. It uses the same frozen model feature columns and specifications as the main analysis. It does not rely on the main estimators or execution helpers. Results are reproducibility checks on development observations. No prospective outcomes are used.

* opener.csv gives cumulative counts and checks ESPN pre-tip lines. Strict means a 105–135 second heartbeat gap immediately before first sighting, a prior peer total for that event (any raw quote), and a delivery timestamp newer than that heartbeat. This definition can include stale prior peers. The main study instead requires a quality-screened prior peer for the peer sensitivity. A missing quote may reflect filtering, suspension or limited coverage. No row proves the start of sportsbook trading.
* primary.csv independently fits the nested daily opening estimator by singular value decomposition using shared fixed features. It checks the one-point threshold, every intervening heartbeat and two-minute reobservation directly on raw offers. One unit is hypothetical. The entry price remains a displayed quote.
* stream.csv inverts conditional no-vig probabilities by bisection and separately replays side, time, entry and path survival. The adverse missing-offer column is an extreme bound and should never be interpreted as a realized return.
* sixty.csv checks raw eligibility, labels and the daily nested model independently by singular value decomposition. It does not constitute a second untouched sample.

The low number of dates, clustered sports schedules, stale or suspended offers that do not appear in a poll, and correlated prices limit inference. The identity crosswalk uses a retrospective conflict quarantine, so live eligibility can differ. Exclude any post-decision price columns, close labels, grade, change times and ESPN reported-opener agreement from deployed features. The first-sighting score and the later close screen must have separate denominators.
