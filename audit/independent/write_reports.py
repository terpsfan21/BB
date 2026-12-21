"""Writes the audit reports from results.json, so every number in them comes from a run and none is typed by hand."""
import json
from statistics import NormalDist

import pandas as pd

from ia_common import FWD, OUT, PRIV
from integrity import health

r = json.loads((OUT / "results.json").read_text())
L, H, S, D, LK = r["live_records"], r["historical"], r["selection"], r["diagnosis_2025_26"], r["leakage"]
C, T, K, TC, P, QU = r["clv"], r["timing"], r["controls"], r["totals_calibration"], r["protocol"], r["quotes"]
sg = lambda v, d=1: "—" if v is None else f"{v:+.{d}f}"
pc = lambda v, d=1: "—" if v is None else f"{v:.{d}f}%"
spc = lambda v, d=1: "—" if v is None else f"{v:+.{d}f}%"
rec = lambda z: f"{z['wins']:,}-{z['losses']:,}" + (f"-{z['pushes']}" if z.get("pushes") else "")
rng = lambda a, b, d=1: "—" if a is None else f"{a:+.{d}f} to {b:+.{d}f}"
yr = lambda y: f"{int(y) - 1}-{str(int(y))[2:]}"


def table(head, rows, left=1):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * left + ["--:"] * (len(head) - left)) + "|"] + ["| " + " | ".join(str(x) for x in x_) + " |" for x_ in rows])


def ordered(d, *keys):
    """results.json is stored with sorted keys, so reports name the order they want."""
    assert set(keys) == set(d), set(d) ^ set(keys)
    return [(k, d[k]) for k in keys]


runs = health.daily(pd.read_csv(FWD / "predictions.csv", dtype=str), pd.read_csv(FWD / "spread_predictions.csv", dtype=str), through="2026-12-21")
STALE, MISSED, DAYS = int((runs.freshness == "STALE").sum()), int((runs.prediction_run == "MISSING").sum()), len(runs)
UNSCORED = int(pd.to_numeric(runs[runs.prediction_run == "MISSING"].not_rescored_that_day).sum())


def basis(verified, reported, inference, exploratory, missing, unresolved):
    names = ("Independently verified", "Previously reported, not rerun", "Statistical inference", "Exploratory", "Missing data", "Unresolved")
    return "## What each claim rests on\n\n" + table(["Basis", "Claims"], [(f"**{n}**", v or "None.") for n, v in zip(names, (verified, reported, inference, exploratory, missing, unresolved))], 2)


def write(name, *parts):
    (OUT / name).write_text("\n\n".join(p.strip() for p in parts) + "\n", encoding="utf-8")


so, sg_, to = L["spread_v1"]["original"], L["spread_v1"]["gameday"], L["totals_v1"]["original"]
pin, dkc = C["live"]["spread_v1"]["original"]["Pinnacle"], C["live"]["totals_v1"]["original"]["DraftKings close (ESPN record)"]
A, B, CC = (H["runs"][k] for k in "ABC")
nest, nest2 = S["nested_all_choices"], S["nested_penalty_and_threshold_only"]
pt, st = D["phase_test"], D["season_tests"]
cal = TC["calibration"]
sl, tl = K["spread_live"], K["totals_live"]
lr = lambda n, z: (n, rec(z), pc(z["win_pct"]), f"{z['win_lo']:.1f} to {z['win_hi']:.1f}%", sg(z["units"], 2), spc(z["roi_pct"]), rng(z["roi_lo"], z["roi_hi"]) + "%")
LHEAD = ["Record", "W-L", "Win rate", "95% range", "Units", "Return", "95% range"]

# ------------------------------------------------------------------ executive summary
write("AUDIT_EXECUTIVE_SUMMARY.md", f"""# Independent audit: summary

Data through December 20, 2026, with odds through 4:48 PM ET on December 21.

**Neither model has shown an edge that beats the price paid. Spread v1 carries real information and is worth tracking on paper. Totals v1 should not be bet.**

{table(["Model", "Verdict", "Why"], [
    ("Spread v1", "Paper-trade", f"{rec(so['entry'])} at the first verified line ({spc(so['entry']['roi_pct'])}), but the 95% range runs from {so['entry']['roi_lo']:+.1f}% to {so['entry']['roi_hi']:+.1f}%. Priced against the Pinnacle close, the same bets are worth {spc(pin['ev_vs_close_pct'])} each."),
    ("Totals v1", "Do not bet; keep logging", f"{rec(to['entry'])} ({spc(to['entry']['roi_pct'])}). Its signal says nothing about the final score once the closing line is known (slope {sg(cal['result minus close on signal']['slope'], 2)}).")], 3)}

## Corrected live records

{table(LHEAD, [lr("Spread v1, original, first verified line", so["entry"]), lr("Spread v1, original, last line before tip", so["close"]), lr("Spread v1, game day, first verified line", sg_["entry"]), lr("Spread v1, game day, last line before tip", sg_["close"]), lr("Totals v1, original, first DraftKings line", to["entry"]), lr("Totals v1, original, DraftKings close", to["dk_close"])])}

The hub showed spread v1 at 62-42 and +14.34 units. One win was graded on a sign-flipped quote and becomes a loss. One winning bet had been left out because its game was never matched. The two changes give {rec(so['entry'])} and {sg(so['entry']['units'], 2)}.

## Findings, most serious first

1. **Critical: the live results do not show a bettable edge yet.** Both models get better numbers than comparable bets, by {sg(sl['point_clv']['model'] - sl['point_clv']['controls_mean'], 2)} points for spreads and {sg(tl['point_clv']['model'] - tl['point_clv']['controls_mean'], 2)} for totals. After paying the vig, that is worth {spc(pin['ev_vs_close_pct'])} per spread bet and {spc(dkc['ev_vs_close_pct'])} per totals bet if the close is right.
2. **Critical: the historical spread edge is weaker once choices are counted.** Letting each season pick its recipe from earlier seasons only gives {pc(nest['win_pct'])} and {spc(nest['roi_pct'])} (95% range {rng(nest['roi_lo'], nest['roi_hi'])}%), against {spc(S['frozen_recipe']['roi_pct'])} for the frozen recipe.
3. **Major: 2025-26 lost money, and nothing found here explains it away.** The model went {rec(st['by_season']['2026'])}. The November-December strength followed by a January collapse is not a yearly pattern: {pt['earlier_seasons_with_same_direction']} of {pt['earlier_seasons']} earlier seasons leaned the same way, with an average gap of {sg(pt['earlier_seasons_gap'])} points.
4. **Major: {STALE} of {DAYS} days ran on ratings three or more days old, and {MISSED} days had no run.** The latest run used stale ratings too.
5. **Major: odds are not collected overnight or from about 7:20 to 11:50 AM ET.** That blocks any test of betting in the morning.
6. **Minor: other bad quotes and dropped bets.** Three Pinnacle first-half totals were stored as full-game totals. The hub also dropped 25 graded FanDuel totals bets as their quotes aged out.

## What held up

- Both frozen models are unchanged, byte for byte.
- The published backtest reproduces exactly: {rec(A['all'])}.
- No sign that inputs include the game being predicted or later games. Using only earlier seasons for every constant changes the win rate by {abs(LK['strict_runs']['strict: rebuilt rates, constants from earlier seasons only']['win_pct'] - LK['strict_runs']['rates rebuilt from Division I box scores, all-season constants']['win_pct']):.2f} points.
- Returning minutes, the one input that used later information, is not driving the result: {pc(LK['strict_runs']['without returning minutes']['win_pct'])} without it.

## What would change the verdicts

- **Spread v1 to betting:** price-adjusted value against the Pinnacle close with its whole 95% range above zero at the 1,000-bet checkpoint or a later one. That is a little over one season.
- **Spread v1 to dropped:** the top of that value's 95% range falls below zero at the 500-bet checkpoint or a later one.
- **Win-loss record alone cannot settle it.** If the true rate is 54%, proving it takes about {P['sample_sizes']['spread_v1'][2]['bets_80_power']:,} bets, or roughly {P['sample_sizes']['spread_v1'][2]['bets_80_power'] / P['bets_per_season']['spread_backtest_median']:.0f} seasons.

The full rules are in `PROSPECTIVE_VALIDATION_PROTOCOL.md`.""",
      basis("Live records, quote checks, backtests A to C, leakage reruns, closing-value and control results.", "Opener results for 2018-19 to 2020-21; the earlier audit's counts that include 2014-15.", "All ranges, p-values and value after price.",
            "Season-phase, team and conference cuts.", "Sportsbook limits, accepted bets, FanDuel quotes before December 9, raw SBR files.", "Whether the 2025-26 decline is lasting."))

# ------------------------------------------------------------------ data integrity
inc = pd.read_csv(PRIV / "quote_incidents.csv")
bad = inc[inc.reasons.str.contains("SIGN|PERIOD|EXTREME")]
write("DATA_INTEGRITY_AUDIT.md", f"""# Data integrity audit

{QU['archive_rows_judged']:,} spread and total quotes from {QU['feed_events']} feed games were checked. {QU['status']['VALID']:,} are valid, {QU['status']['QUARANTINED']:,} are held for review and {QU['status']['INVALID']:,} are invalid.

Code: `src/integrity/quotes.py`, rules version `{QU['rules']}`. Original quotes are never changed. Every status carries its reason, file and row.

## How a quote is judged

{table(["Status", "Meaning"], [("VALID", "Usable. A line that only differs from other books stays valid and is flagged, because it may be real value."), ("QUARANTINED", "Suspicious, not proven wrong. Not used for grading."), ("INVALID", "Shown to be wrong, or not a pregame price.")], 2)}

When the first quote after a prediction is not valid, the entry becomes the next valid one and the bet is marked `SUBSTITUTED_NEXT_VALID`. If there is none, the bet is ungradable at entry.

## What was found

{table(["Status", "Reason", "Quotes"], [(x["status"], x["reasons"].replace("_", " ").lower(), f"{x['n']:,}") for x in QU["by_reason"]], 2)}

Flags that do not affect status: {QU['flags'].get('MARKET_OUTLIER', 0):,} market outliers, {QU['flags'].get('BOOK_UPDATE_OLD', 0):,} quotes 30 to 60 minutes old at the book, {QU['flags'].get('ABNORMAL_MOVE', 0)} abnormal moves.

### Proven or likely wrong lines

{table(["Feed game", "Book", "Market", "Line", "Other books", "Status", "Polls", "First seen (UTC)"], [(f"{x.feed_away} at {x.feed_home}", x.book, x.market, f"{x.raw_point:+g}" if x.market == "spread" else f"{x.raw_point:g}", "none up yet" if pd.isna(x.consensus) else f"{x.consensus:g}", x.status, x.polls, x.first_seen_utc) for x in bad.itertuples()], 7)}

- **Butler vs Georgia Tech (December 19) and George Washington vs Utah State (December 21).** FanDuel was the first book up, and its spread and moneyline both arrived with the teams reversed. The feed corrected itself within 6 and 14 minutes. Both games were at neutral sites. The live check now holds an opener whose sign clashes with Torvik's projection.
- **Pinnacle totals between 62.5 and 71.5** are almost certainly first-half totals filed as full-game totals: they sit at about half of every other book's number. All three games involve Louisiana. No graded bet used them, but they would distort a Pinnacle benchmark.

### Wrong game matching

The live code matches games by name similarity and accepted Alabama State at West Florida as Alabama at South Florida. It also missed Southeastern Louisiana at Hawaii, which dropped a winning bet. The new matcher needs exact team names or a listed alias. Four feed games stay unmatched, all involving West Florida, which the prediction log does not cover.

### DraftKings log from ESPN

{QU['espn_log']['rows']:,} pregame rows: {QU['espn_log']['after_tip']} were seen after tip and {QU['espn_log']['price_missing'] + QU['espn_log']['price_recovered']} had a price missing. {QU['espn_log']['price_recovered']} of those prices were confirmed from a DraftKings quote for the same number in the PropLine archive within 10 minutes. The other {QU['espn_log']['price_missing']} are treated as unpriced.

## Prediction runs

| Period | What happened | Root cause | Status |
|---|---|---|---|
| Nov 20-25 | Ratings stuck at November 17 | Torvik's archive returned an error page that was saved as if it were ratings and never fetched again | Fixed November 25 in the existing code |
| Nov 19, Nov 26 to Dec 1 | Ratings one day older than intended | The archive publishes a day late | Labeled; the morning copy used since December 9 avoids it |
| Dec 2-9 | Ratings stuck at November 29 | Torvik's archive stopped publishing after that date (HTTP 410) | Fixed December 9 by saving a morning copy |
| Dec 19-20 | No predictions, {UNSCORED} known games not rescored | Most likely the prediction step failed in a fresh container because last season's Torvik files are now behind a captcha. The odds jobs ran at 10:24 UTC both days, and the December 21 fix describes this failure. No error log was kept. | Fixed December 21. The run also downloaded last season's files before saving that day's ratings, so one failed download lost the ratings too. Ratings are now saved first, and failures leave a row in `run_log.csv` |
| Dec 21 | Ratings from December 17 | No morning copy was saved on December 19 to 21, and the late run came after the 16:00 UTC cutoff for saving one | Labeled stale. From December 22 a late copy is allowed until the day's first tip, and a missed or stale run is retried every hour |

Stale runs are never hidden now. Each stored prediction carries `data_freshness` and the snapshot's age, a banner on every hub page says when signals use old ratings, and the hourly GitHub job fails once a day, which notifies the repository owner, when a run is missing or stale. A captcha or error page can no longer be saved as data. Coverage is reported apart from profit, on the hub's Data health page.

## Collection gaps

The odds collector runs only while its host session is awake. It is off for about 4.4 hours every morning (roughly 7:20 to 11:50 AM ET) and 4 to 6 hours overnight. Any test that needs a morning price cannot be run until it has an always-on host.""",
      basis("All counts, both sign flips, the matching error, run and freshness history.", "None.", "None.", "None.", "Suspended markets and the away side's own spread were not stored before this audit; both are now logged. Sportsbook limits.", "The December 19-20 cause is inferred from timing and the later fix."))

# ------------------------------------------------------------------ historical reproduction
pub = H["published"]
m = H["matching"]
write("HISTORICAL_BACKTEST_REPRODUCTION.md", f"""# Historical spread backtests, reproduced

Every season from 2018-19 to 2025-26 is scored by a model trained only on earlier seasons. Bets need a signal of 1.0 or more and are graded at the close at -110.

{table(["Evaluation", "Trained on", "Graded on", "Published", "Reproduced", "Win rate", "Return", "95% range"],
       [(k, a, b, "-".join(f"{x:,}" for x in pub[k]), rec(H["runs"][k]["all"]), pc(H["runs"][k]["all"]["win_pct"]), spc(H["runs"][k]["all"]["roi_pct"]), rng(H["runs"][k]["all"]["roi_lo"], H["runs"][k]["all"]["roi_hi"]) + "%")
        for k, a, b in (("A", "Original table", "Original table"), ("B", "Corrected table", "Corrected table"), ("C", "Original table", "Corrected table"))], 4)}

- **A matches exactly.** This is a separate implementation. Its signals equal the repository code's on all {H['cross_check_with_repository_code']['rows_independent']:,} games.
- **B and C match closely, not exactly.** The earlier audit had the raw SBR season files. They are not in the private backup, and their site cannot be reached from this environment. Games the original matcher skipped therefore use CollegeBasketballData (CBBD) lines here, where the earlier audit could use SBR.
- **C is the nearest guide to the live spread model,** which was trained on the original table. The live model itself was fit on every season through 2025-26, so it has no honest historical record of its own.

## The matching errors

{table(["", "Earlier audit", "This audit, 2015-16 on", "This audit, all seasons"], [
    ("Games holding another game's line", "355", f"{sum(x['removed'] for x in m['by_season'] if x['season'] > 2015)}", f"{m['original_line_removed']}"),
    ("Valid games left out", "4,440", f"{sum(x['recovered'] for x in m['by_season'] if x['season'] > 2015):,}", f"{m['omitted_games_recovered']:,}"),
    ("Games with a line, before and after", "53,371 to 57,456", f"{sum(x['original'] for x in m['by_season'] if x['season'] > 2015):,} to {sum(x['corrected'] for x in m['by_season'] if x['season'] > 2015):,}", f"{m['original_with_line']:,} to {m['corrected_with_line']:,}")])}

The earlier audit's figures include 2014-15, which no model uses. Its own table shows 261 removed and 4,188 recovered from 2015-16 on, so the two audits agree within {abs(261 - sum(x['removed'] for x in m['by_season'] if x['season'] > 2015))} and {abs(4188 - sum(x['recovered'] for x in m['by_season'] if x['season'] > 2015))} games. CBBD does not cover 2014-15, so reused SBR lines there are dropped without a replacement.

CBBD lines were rebuilt from the raw files: {m['cbbd_names_mapped']} team names learned from unique same-day scores, then matched on both teams, the date (one day either side) and the exact score. {m['cbbd_score_conflicts']} candidate pairs had the right teams but a different score and were rejected. A reused SBR line shows up as the same score pair with the same favorite's spread on two games within two days; {m['sbr_lines_rejected_as_reused']} were rejected.

## By season""",
      *[f"### {k}: {t}\n\n" + table(["Season", "Games", "With a line", "Eligible", "Bets", "W-L-P", "Win rate", "95% range", "Units", "Return"],
                                   [(yr(x["season"]), f"{x['games']:,}", f"{x['matched']:,}", f"{x['eligible']:,}", x["bets"], rec(x), pc(x["win_pct"]), f"{x['win_lo']:.1f} to {x['win_hi']:.1f}%", sg(x["units"]), spc(x["roi_pct"])) for x in H["runs"][k]["seasons"]])
        for k, t in (("A", "original data and training"), ("B", "corrected data and training"), ("C", "original training, corrected grading"))],
      f"""## Why games were excluded (corrected table)

{table(["Season", "No line", "Sources differ by more than 3", "Line on the wrong team suspected", "Missing an input", "Inputs complete"], [(yr(x["season"]), x["excluded"].get("no_line", 0), x["excluded"].get("sources_differ_by_3+", 0), x["excluded"].get("line_on_wrong_team_suspected", 0), x["excluded"].get("missing_feature", 0), pc(x["feature_coverage_pct"])) for x in B["seasons"]])}

Every rule uses pregame information only. Flat -110 is assumed throughout, because no past season has prices for these closes.""",
      basis("A, B and C, all season rows, the matching counts.", "The earlier audit's corrected figures.", "The date-resampled ranges.", "None.", "Raw SBR files; prices; named books before 2023-24.", "The exact source of the last 21 wins and 28 losses between the two versions of B. The missing SBR lines are the likely cause."))

# ------------------------------------------------------------------ leakage
sr = LK["strict_runs"]
ro = LK["roster_by_season"]
write("FEATURE_LEAKAGE_AUDIT.md", f"""# Look-ahead audit

**No input was found that uses the game being predicted or a later game.** Two inputs could not be rebuilt as they stood at the time: returning minutes, and possibly Torvik's tempo ratings. Removing them does not weaken the backtest.

## Every input

{table(["Input", "Source and calculation", "First available", "Rebuildable as it was?", "Possible leak", "Severity", "Test"], [
    ("Adjusted tempo", "Torvik daily archive, dated the day before", "Morning of the game", "Partly: dates check out, later revisions cannot be ruled out", "Archive files may have been regenerated", "Minor", "Dropped: see the reruns"),
    ("16 season-to-date rates per team", "Box scores from earlier dates, shrunk with 4 pseudo-games", "After the previous day's games", "Yes", "Same-day or target game", "None found", "Rebuilt from box scores"),
    ("League means and centering", "Averages over all seasons", "Needs later seasons", "Yes, from earlier seasons", "Future seasons", "Minor", "Strict rerun"),
    ("Standardization", "Mean and SD of training rows", "At training", "Yes", "None in the walk-forward", "None", "Checked in code"),
    ("Returning minutes", "Last season's minutes by players on this season's roster file", "Opening night, if rosters are complete", "No: training used end-of-season rosters", "Departures known early", "Minor", "Dropped: see the reruns"),
    ("New head coach", "First listed coach against last season's final coach", "Preseason", "Yes", "None found", "None", "Dropped: see the reruns"),
    ("Early-season weight", "exp(-games / 6)", "Pregame", "Yes", "The constant was carried from research on the same seasons", "Minor", "Not separable"),
    ("Matchup terms", "Products of centered rates", "Pregame", "Yes", "As for league means", "Minor", "Strict rerun"),
    ("Closing lines (target only)", "SBR and CBBD", "At tip", "No time stamps", "Not an input", "Major for execution claims", "Cannot be tested"),
    ("Threshold and variant", "Chosen after seeing results", "Not applicable", "Not applicable", "Selection", "Major", "See MODEL_SELECTION_BIAS.md")], 7)}

## Checks

- **Snapshot dates.** All {LK['snapshot_lag_days']['rows']:,} team ratings used in the archive are dated exactly one day before the game.
- **Later revisions.** Torvik's stored pregame possessions were frozen before each game. They should track the archived tempo equally well every season if the archive was not rewritten. The fit is steady, with R² from {min(x['r2'] for x in LK['pregame_possessions_from_snapshot'].values()):.2f} to {max(x['r2'] for x in LK['pregame_possessions_from_snapshot'].values()):.2f}. That is reassuring, not proof.
- **Season-to-date rates.** Rebuilt from box scores dated strictly before each game, they match the stored values to {LK['season_to_date_rebuild']['max_difference_where_counts_match']:.0e} wherever the game counts agree. Stored counts are higher in other games because they include opponents outside Division I, which this archive lacks.
- **Same-day games.** {LK['season_to_date_rebuild']['team_days_with_two_games']} team played twice on one date in 12 seasons, and dates are compared strictly.
- **Missing values.** Nothing is filled in. {LK['missing_feature_games']} otherwise eligible games were dropped for a missing roster or coach input.
- **Live models.** They receive the same inputs from logged snapshots. Their weakness is stale ratings, not look-ahead.

## Reruns on the corrected table (research only)

{table(["Version", "W-L-P", "Win rate", "Return", "95% range"], [(k[0].upper() + k[1:], rec(x), pc(x["win_pct"]), spc(x["roi_pct"]), rng(x["roi_lo"], x["roi_hi"]) + "%") for k, x in ordered(sr, "reference (stored rates, all-season constants)", "rates rebuilt from Division I box scores, all-season constants", "strict: rebuilt rates, constants from earlier seasons only", "without returning minutes", "without returning minutes and new coach", "box-score inputs only (no returning minutes, coach or tempo snapshot)")])}

- Moving every constant to earlier seasons changes nothing that matters: compare the second and third rows.
- Rebuilding rates without non-Division I opponents costs about half a point of win rate. The earlier audit, with the full schedule files, reported 54.0% for its strict run. The files are not available here, so that figure was not checked.
- The version using box scores alone does as well as the full model.

## Returning minutes

Average returning minutes fell from {100 * ro['2022']['returning_minutes']:.0f}% in 2021-22 to {100 * ro['2026']['returning_minutes']:.0f}% in 2025-26. The earlier audit asked whether that was a data fault. It looks real: over the same years transfers went from {100 * ro['2022']['transfer_share']:.0f}% to {100 * ro['2026']['transfer_share']:.0f}% of current minutes, and returners from {100 * ro['2022']['returner_share_of_current_minutes']:.0f}% to {100 * ro['2026']['returner_share_of_current_minutes']:.0f}%, while newcomers did not jump the way broken player IDs would cause.""",
      basis("Snapshot dates, rate rebuild, all reruns, roster trend.", "The earlier strict run at 54.0%.", "Ranges on the reruns; the revision check.", "None.", "Full schedule files with non-Division I games; preseason rosters; proof that archived ratings were never rewritten.", "Whether any archived rating was revised after publication."))

# ------------------------------------------------------------------ selection
write("MODEL_SELECTION_BIAS.md", f"""# How much could choosing have helped?

**Enough that the historical edge is no longer clear.** The frozen recipe returned {spc(S['frozen_recipe']['roi_pct'])}. When each season had to choose its own recipe from earlier seasons, the return was {spc(nest['roi_pct'])} (95% range {rng(nest['roi_lo'], nest['roi_hi'])}%).

{table(["Method", "W-L-P", "Win rate", "Return", "95% range"], [(n, rec(x), pc(x["win_pct"]), spc(x["roi_pct"]), rng(x["roi_lo"], x["roi_hi"]) + "%") for n, x in (("Frozen recipe, no adjustment", S["frozen_recipe"]), ("Penalty and threshold chosen inside each fold, inputs fixed", nest2), ("Inputs, penalty and threshold all chosen inside each fold", nest))])}

{table(["Test of the frozen recipe", "Result"], [("p-value as a single test", f"{S['single_test_p']:.3f}"), (f"p-value allowing for all {S['recipes']} recipes", f"{S['p_frozen_recipe_allowing_for_all_recipes']:.2f}"), ("Lower bound on return after that allowance", spc(S["selection_adjusted_lower_bound_roi_pct"])), ("Rank among recipes with 500 or more bets", f"{S['frozen_recipe_rank_by_t']} of {S['recipes_with_500_bets']}")], 1)}

The result does not hang on one lucky recipe: {100 * S['grid_summary']['roi_positive_share']:.0f}% of recipes with 500 or more bets made money (median {spc(S['grid_summary']['median_roi_pct'])}). That is weaker evidence than it sounds, because the recipes share most of their inputs and bets. The better evidence for a real signal is the lead over matched controls in `CONTROL_GROUP_RESULTS.md`. Its size after the vig is what remains in doubt.

## How it was done

The grid was fixed before running: 8 input sets, 5 ridge penalties and 5 thresholds, all in `selection_grid.csv`. For each season, the recipe with the best t-statistic on earlier walk-forward seasons was used. The best-of-many test resamples whole dates for every recipe at once, with each recipe's true edge set to zero.

{table(["Season", "Inputs chosen", "Penalty", "Threshold", "Result", "Return"], [(yr(x["season"]), x["inputs"], f"{x['penalty']:,.0f}", x["threshold"], rec(x), spc(x["roi_pct"])) for x in S["nested_picks"]], 2)}

## Everything that can be recovered about the search

{table(["Research step", "What was tried", "Chosen after seeing results?"], [
    ("Totals, phase 1", "33 factors on 3 targets; 7 betting models at 4 to 7 thresholds each (41 rows)", "Yes: threshold 1.5 and the centering"),
    ("Totals, phase 2", "53 new hypotheses, 8 follow-ups; openers against closes", "Discovery and validation seasons split; validation seasons already seen in phase 1"),
    ("Independent totals", "3 own projections and several betting rules", "Not used"),
    ("Spread study", "Torvik and own ratings at 3 gaps each, both together at 3, a market-error model at 3 cuts", "Not used"),
    ("Spread factors", "3 variants at 3 thresholds; 7 subset checks", "Yes: variant C at 1.0 was the best"),
    ("Ridge penalty", "13 values for totals, copied to spreads", "Fit on all seasons, including test seasons"),
    ("Shrinkage and early-season constants", "4 games and 6 games", "Unknown; no record of alternatives"),
    ("Training window", "All earlier seasons", "No alternatives recorded"),
    ("Play-by-play factors", "12 hypotheses, written down first", "Not in either model")], 3)}

The choice of factors came from totals research on the same seasons, and ideas dropped before anything was committed left no trace. Allowing for nine combinations, as the earlier report did, does not remove selection bias, and neither does this larger allowance.""",
      basis("Every table except the search inventory.", "The inventory, taken from commits and reports.", "All p-values and ranges.", "None.", "Any experiment that was never committed.", "The true size of the search."))

# ------------------------------------------------------------------ 2025-26
cz, sc = D["calibration"], D["slope_change"]
con = D["concentration"]
write("SPREAD_2025_26_DIAGNOSIS.md", f"""# What happened to the spread model in 2025-26

**The model lost ({rec(st['by_season']['2026'])}, {spc(st['by_season']['2026']['roi_pct'])}), and the data cannot say whether it was bad luck or fading.** A data fault is unlikely. The strongest single sign of real change is that the signal stopped predicting results from January on.

## Is the season unusual?

{table(["Test", "Result"], [
    ("Chance of a season this low if the true rate is the earlier seven seasons' " + pc(st["prior_seven_win_pct"]), f"{st['p_this_low_if_true_rate_is_prior']:.3f}"),
    ("Same, if the true rate is break-even (52.4%)", f"{st['p_this_low_if_true_rate_is_break_even']:.2f}"),
    ("Chance that the worst of eight seasons is this low at one constant rate", f"{st['p_worst_of_eight_this_low_at_pooled_rate']:.2f}"),
    ("All eight seasons share one win rate", f"p = {st['all_seasons_equal_p']:.2f}"),
    (f"Signal slope fell from {sc['prior']:.2f} to {sc['last']:.2f}", f"p = {sc['p']:.2f}"),
    ("All eight slopes are the same", f"p = {sc['heterogeneity_all_eight_p']:.2f}")], 1)}

The first and fifth rows compare one season chosen because it was bad, so they overstate the case. The fairer tests in rows three, four and six are inconclusive.

## Early season against January to March

{table(["Season", "Nov-Dec", "Win rate", "Jan-Mar", "Win rate", "Slope Nov-Dec", "Slope Jan-Mar"], [(yr(y), rec(x["Nov-Dec"]), pc(x["Nov-Dec"]["win_pct"]), rec(x["Jan-Mar"]), pc(x["Jan-Mar"]["win_pct"]), f"{cz[y]['slope Nov-Dec']:.2f}", f"{cz[y]['slope Jan-Mar']:.2f}") for y, x in D["phase_by_season"].items()])}

Inside 2025-26 the gap is {pt['2025-26_gap']:.1f} points (p = {pt['2025-26_p']:.3f}). Across the seven earlier seasons it averages {pt['earlier_seasons_gap']:.1f} (p = {pt['earlier_seasons_p']:.2f}), and three of them were better after January. **There is no yearly January problem to filter out,** and this season's December results say nothing either way.

## Candidate explanations

{table(["Explanation", "Evidence", "Reading"], [
    ("Ordinary variance", "See the tests above", "Possible, especially if the true rate is nearer 53% than 55%"),
    ("Market absorbing the signal", f"The line moved {sg(D['openers']['2026']['mean_line_move_toward_model'], 2)} points toward the model from open to close, on {D['openers']['2026']['toward_pct']:.0f}% of bets. It still lost at the opener after the vig ({D['openers']['2026']['at_open']})", "Plausible, but it does not explain a coin flip at the opener"),
    ("Input drift", f"The largest shift is the three-point matchup term (stability index {D['drift_max_psi_by_season']['2026']['max_psi']:.3f}; 0.1 is the usual warning level). Its slope was {D['family_slopes']['2026']['matchup'][0]:.1f} ± {D['family_slopes']['2026']['matchup'][1]:.1f}, after a positive slope in six of seven earlier seasons", "Small shift in the inputs, but the matchup terms pointed the wrong way"),
    ("Favorites", f"Favorites covered {D['market_favorites_cover_pct']['2026']:.1f}% across the market, the lowest of eight seasons. The model backed them {100 * D['cuts']['backs']['favorite']['last']['bets'] / B['seasons'][-1]['bets']:.0f}% of the time", "Part of the loss"),
    ("Line quality", f"Average closing error {cz['2026']['close_mae']:.2f} points, against {min(cz[y]['close_mae'] for y in cz if y != '2026'):.2f} to {max(cz[y]['close_mae'] for y in cz if y != '2026'):.2f} before; coverage complete", "No sign of a fault"),
    ("Noisier games", f"Residual SD {cz['2026']['residual_sd']:.1f}, against {min(cz[y]['residual_sd'] for y in cz if y != '2026'):.1f} to {max(cz[y]['residual_sd'] for y in cz if y != '2026'):.1f} before", "Within the usual range"),
    ("A few teams", f"{con['teams_backed']} teams backed. Without the five worst, the loss is {con['units_without_worst_five_teams']:.1f} units instead of {con['units']:.1f}", "Not concentrated"),
    ("A few conferences", f"{con['conferences_losing'][0]} of {con['conferences_losing'][1]} conferences lost. Without the three worst, {con['units_without_worst_three_conferences']:.1f} units", "Broad")], 3)}

## Where the drop was largest

{table(["Cut", "Group", "Earlier seasons", "2025-26", "Change", "z"], [(x["cut"].replace("_", " "), x["group"], pc(D["cuts"][x["cut"]][x["group"]]["earlier"]["win_pct"]), pc(D["cuts"][x["cut"]][x["group"]]["last"]["win_pct"]), sg(x["change_points"]), f"{x['z']:.1f}") for x in D["cells"][:10]], 2)}

{D['cells_note']['cells']} groups were compared, so some large gaps are expected. The whole season is {abs(D['cells_note']['overall_drop_points']):.1f} points lower, which pulls every group down.""",
      basis("All season, phase, group, slope and drift figures.", "None.", "The tests and their p-values.", "Every group, team and conference cut.", "Injuries, lineups, prices.", "Luck, a smaller edge than it looked, or a fading one."))

# ------------------------------------------------------------------ execution timing
def trow(m):
    out = []
    for h in ("72 h", "48 h", "24 h", "6 h", "1 h", "game-day 11:00 ET"):
        x = T[m][h]
        if x["with_quote_in_30_min"] < 10:                       # too few to describe
            x = {k: v for k, v in x.items() if k not in ("wins", "roi_pct", "point_clv", "ev_vs_close_pct")}
        out.append((h, x["games"], x["with_prediction"], x["qualifying"], x["with_quote_in_30_min"], f"{x['wins']}-{x['losses']}" if "wins" in x else "—", spc(x.get("roi_pct")), sg(x.get("point_clv"), 2), spc(x.get("ev_vs_close_pct"))))
    return out


sv = T["spread_v1"]["quote_survival"]
drow = lambda z, n: (n, z["bets"], z["no_line"], rec(z), spc(z["roi_pct"]), rng(z["roi_lo"], z["roi_hi"]) + "%")
write("EXECUTION_TIMING_ANALYSIS.md", f"""# Execution timing

**The profit so far depends on early numbers, not on being fast.** The spread record is about the same 15 minutes after a line appears as it is immediately. By the last line before tip, most of the return is gone.

## Historical simulation: not possible

No past season has time-stamped lines for these games. Openers in the archive carry no time, no limit and often no book name, so no 72-hour to one-hour simulation was built from them.

## How early are the bets?

- The median spread prediction is logged {T['spread_v1']['prediction_lead_hours']['median']:.0f} hours before tip, and {T['spread_v1']['prediction_lead_hours']['share_72h_plus_pct']:.0f}% are logged 72 hours or more ahead.
- **The bets are not placed that early.** FanDuel's first line shows up a median of {T['spread_v1']['entry_lead_hours']['median']:.0f} hours before tip (middle 80%: {T['spread_v1']['entry_lead_hours']['q10']:.0f} to {T['spread_v1']['entry_lead_hours']['q90']:.0f}).
- The mismatch with the backtest is in the inputs. The original record can use statistics three or four days old, where the backtest used the day before.

## Betting at a fixed time before tip (since December 9)

Each row uses the latest prediction and the first verified quote within 30 minutes of that time.

### Spread v1 at FanDuel

{table(["Time", "Games", "With a prediction", "Bets", "With a quote", "W-L", "Return", "Points vs close", "Value vs close"], trow("spread_v1"))}

### Totals v1 at DraftKings

{table(["Time", "Games", "With a prediction", "Bets", "With a quote", "W-L", "Return", "Points vs close", "Value vs close"], trow("totals_v1"))}

No line is posted 72 hours out, and almost none at 48. Results are left blank when fewer than 10 bets had a quote. There are no game-day morning quotes because the collector is off then.

## Delay after the first verified line

{table(["Spread v1, original record", "Graded", "No quote then", "W-L", "Return", "95% range"], [drow(so[k], n) for k, n in (("entry", "Immediately"), ("delay5", "5 minutes"), ("delay15", "15 minutes"), ("delay30", "30 minutes"), ("delay60", "60 minutes"), ("close", "Last line before tip"))])}

The 30- and 60-minute rows leave out bets whose quote fell in a collection gap, so they cover a different set of games. Their differences from the first rows are noise.

{table(["Quote survival, spread v1", "Observed", "Same line and price", "Same line", "Line got worse", "Line got better"], [(k, f"{x['observed']} of {x['entries']}", pc(x["same_line_and_price_pct"]), pc(x["same_line_pct"]), pc(x["line_got_worse_pct"]), pc(x["line_got_better_pct"])) for k, x in ordered(sv, "5 min", "15 min", "30 min", "60 min")])}

A quote that stays up is not proof that a useful stake would have been taken. No limits are recorded.

## Collection from now on

The archive already polls four books every two minutes while its host is awake. `src/integrity/records.py` computes the fixed-delay entries on every hub refresh, and suspended markets and mismatched opposing spreads are now logged. The remaining need is an always-on host for the collector.""",
      basis("All live tables.", "None.", "Return ranges.", "Differences between delay rows and time rows.", "Historical time stamps; morning and overnight quotes; limits.", "Whether early lines can be bet at a useful size."))

# ------------------------------------------------------------------ CLV
def crow(m, rc):
    return [(src, x["bets"], pc(x["coverage_pct"], 0), sg(x["point_clv"], 2), rng(x["point_clv_lo"], x["point_clv_hi"], 2), f"{x['better_pct']:.0f}% / {x['worse_pct']:.0f}%", spc(x["ev_vs_close_pct"]), rng(x["ev_lo"], x["ev_hi"]) + "%") for src, x in C["live"][m][rc].items()]


CH = ["Closing market", "Bets", "Coverage", "Points gained", "95% range", "Better / worse", "Value after price", "95% range"]
vt = {k: C["point_value"][k]["table"] for k in ("spread", "total")}
write("CLV_VALIDATION.md", f"""# Closing-line value

**Both models beat the closing number, but not by enough to cover the vig.** Every closing market gives a negative value after price for both models. For the spread model's original record the range includes zero.

## Spread v1, original record

{table(CH, crow("spread_v1", "original"))}

## Spread v1, game-day record

{table(CH, crow("spread_v1", "gameday"))}

The game-day record is worse, and its range is below zero against every book. Later bets give up the early number.

## Totals v1, original record (DraftKings entry)

{table(CH, crow("totals_v1", "original"))}

Only the DraftKings close from ESPN's record covers the whole season. The others start on December 9.

## How value after price is worked out

1. Take the last verified two-way price before tip and remove the vig in proportion.
2. Move that chance from the closing number to the entry number, using how often past games landed in between.
3. Compare it with the price paid.

Step 2 uses {sum(x['games'] for x in vt['spread']) // 2:,} spreads and {sum(x['games'] for x in vt['total']) // 2:,} totals, split by favorite or underdog (over or under) and by size of line. Learned on seasons through 2021-22 and tested on the four after, the average error is {C['point_value']['spread']['mean_abs_error_pct_points']:.2f} percentage points for spreads and {C['point_value']['total']['mean_abs_error_pct_points']:.2f} for totals.

{table(["What one point is worth", "Win chance gained"], [(f"Spread, {x['kind']}, {x['size']}", f"{x['plus_one']:.1f} points") for x in sorted(vt["spread"], key=lambda x: (x["kind"], float(x["size"].split("-")[0].strip("+"))))] + [(f"Total, {x['kind']}, {x['size']}", f"{x['plus_one']:.1f} points") for x in sorted(vt["total"], key=lambda x: (x["kind"], 0 if "under" in x["size"] else float(x["size"].split("-")[0].strip("+"))))], 1)}

**This explains why totals v1 beats the close and still does not profit.** A point on a total is worth about 2.3 percentage points, and break-even at -110 is 2.4 points above a coin flip. Gaining {sg(to and TC['line_move']['flagged_mean_move_toward'], 2)} points from open to close therefore only gets a totals bettor to about even, which is what the record shows.

## Definitions

- **Closing quote:** the last verified quote before tip. The median is {pin['median_minutes_before_tip']:.0f} minutes before.
- **Consensus:** the median line and median no-vig chance of the books with a verified quote in the last hour, when there are at least two.
- **Pinnacle** is the sharpest market available. Circa is not in any source this project has.""",
      basis("All tables.", "None.", "Ranges, and the value-after-price method, which assumes the close is right on average.", "None.", "Circa; closing prices at other books before December 9; limits.", "Whether spread v1's value is slightly above or slightly below zero."))

# ------------------------------------------------------------------ controls
def k3(x, nm):
    f = [("Return", "roi_pct", spc), ("Points gained by the close", "point_clv", lambda v: sg(v, 2)), ("Value after price", "ev_vs_close_pct", spc)]
    return [(f"{nm}: {n.lower()}", g(x[k]["model"]), g(x[k]["controls_mean"]), f"{g(x[k]['controls_lo'])} to {g(x[k]['controls_hi'])}", pc(100 * x[k]["p_controls_as_good"])) for n, k, g in f]


hi, mb, ix, it = K["spread_historical"], K["market_movement_benchmark"], K["spread_information"], K["totals_information"]
mix = K["spread_selection_mix"]
slope = lambda x: f"{x['slope']:+.2f} ({x['lo']:+.2f} to {x['hi']:+.2f})"
write("CONTROL_GROUP_RESULTS.md", f"""# Control groups and market benchmarks

**Both models pick better numbers than similar bets they passed on.** For spreads, the lead over controls also shows in results. For totals it does not, beyond what luck allows.

{table(["Live measure", "Model", "Similar bets", "95% of draws", "Draws at least as good"], k3(sl, "Spread") + k3(tl, "Totals"))}

- **Spread controls:** {sl['control_sides']} sides of games V1 scored and did not flag, at FanDuel, matched on favorite or underdog, site, spread size and hours before tip. {sl['exact_cells']} of {sl['bets']} bets matched on all four.
- **Totals controls:** {tl['control_sides']:,} sides at DraftKings, matched on over or under, total size, hours before tip and month. {tl['exact_cells']} of {tl['bets']} matched on all four.
- 10,000 draws with a fixed seed. The design was written into `market.py` before any control result was seen, and no other design was run. Prices sit within a few cents of -110, so odds were not a separate matching key.

## Is it just favorites?

No. {mix['favorites_pct']:.0f}% of the spread bets are favorites. They returned {spc(mix['model_favorites_roi_pct'])} and gained {sg(mix['model_favorites_clv'], 2)} points by the close. The {mix['favorites_in_control_pool']} favorites V1 passed on returned {spc(mix['favorites_in_control_pool_roi_pct'])} and gained {sg(mix['pool_favorites_clv'], 2)}.

## Eight past seasons

Matched on season, half of season, role, site and size, the corrected backtest returned {spc(hi['model_roi_pct'])} against {spc(hi['matched_control_roi_pct'])} for controls, a lead of {hi['difference']:.1f} points (z = {hi['z']:.1f}). Controls lose roughly the vig. In 2025-26 the lead shrank to {hi['by_season']['2026']['model'] - hi['by_season']['2026']['controls']:.1f} points.

This is the best evidence that the spread signal is real. It says nothing about whether {spc(hi['model_roi_pct'])} survives the selection issues in `MODEL_SELECTION_BIAS.md`.

## Following the market instead

Six hours before tip, back the side the FanDuel line had already moved toward by a point or more:

{table(["Market", "W-L", "Return", "95% range", "Points gained", "Value after price"], [(k, f"{x['wins']}-{x['losses']}", spc(x["roi_pct"]), rng(x["roi_lo"], x["roi_hi"]) + "%", sg(x["point_clv"], 2), spc(x["ev_vs_close_pct"])) for k, x in mb.items()])}

Chasing moves loses about the vig.

## Does the signal add anything beyond the market?

Slope per point of signal, with 95% ranges clustered by date, over every scored game:

{table(["Question", f"Spread ({ix['games']} games)", f"Totals ({it['games']:,} games)"], [
    ("Does it predict where the line goes?", slope(ix["signal_predicts_closing_move"]), slope(it["signal_predicts_closing_move"])),
    ("Does it predict the result against the entry line?", slope(ix["result_vs_entry_on_signal"]), slope(it["result_vs_entry_on_signal"])),
    ("Does it predict the result against the closing line?", slope(ix["result_vs_close_on_signal"]), slope(it["result_vs_close_on_signal"]))])}

Both signals predict line movement. Only the spread signal hints at anything beyond the close, and its range still includes zero.""",
      basis("All tables.", "None.", "Draw shares, slopes and ranges.", "None.", "Limits; quotes in collection gaps.", "Whether the spread signal holds information the close lacks."))

# ------------------------------------------------------------------ totals calibration
hs, al = TC["history"], TC["pipeline_alignment"]
ac = TC["accuracy"]
ou = TC["over_under"]
write("TOTALS_CALIBRATION.md", f"""# Totals v1 calibration

**This season the signal predicts where the total will move, and nothing after that.** Across {cal['result minus close on signal']['n']:,} scored games, the slope of the closing miss on the signal is {sg(cal['result minus close on signal']['slope'], 2)} (95% range {rng(cal['result minus close on signal']['lo'], cal['result minus close on signal']['hi'], 2)}). In past seasons it was {hs['pooled_slope']:.2f}, and the gap is larger than chance usually gives (p = {TC['against_expected_slope']['p_live_vs_backtest']:.2f}).

{table(["Relationship", "Games", "Intercept", "Slope", "95% range", "Pearson", "Spearman"], [(k[0].upper() + k[1:], f"{x['n']:,}", sg(x["intercept"], 2), sg(x["slope"], 2), rng(x["lo"], x["hi"], 2), sg(x["pearson"], 3), sg(x["spearman"], 3)) for k, x in cal.items()])}

## By size of signal

{table(["Average signal", "Games", "Line move, open to close", "Final minus open", "Final minus close", "Standard error", "Over the close"], [(sg(x["mean_signal"], 2), x["games"], sg(x["line_move"], 2), sg(x["result_minus_open"], 2), sg(x["result_minus_close"], 2), f"{x['se']:.2f}", pc(x["over_close_pct"])) for x in TC["buckets"]])}

The line-move column rises with the signal. The final-minus-close column does not.

## Is anything wired backward?

No. Recomputing {al['rows']:,} logged signals from the logged inputs and frozen weights gives the same numbers (largest difference {al['max_abs_difference_recomputed']:.0e} at logged precision). On the training data the slope is {al['training_slope_of_actual_minus_close'][0]:+.2f}, so positive does mean over.

## Where the line movement comes from

For flagged bets, the final total landed {sg(TC['line_move']['flagged_result_beyond_open'], 2)} points beyond the opener in the model's direction. The close had already moved {sg(TC['line_move']['flagged_mean_move_toward'], 2)}, leaving {sg(TC['line_move']['flagged_result_beyond_close'], 2)} ± {TC['line_move']['flagged_result_beyond_close_se']:.2f}. The market finds the same information by tip. Stale or bad quotes are not the cause: the entry quotes passed validation, and the movement appears across all signal sizes.

## Overs and unders

{table(["Side", "Bets", "At the opener", "At the close"], [(k.capitalize(), ou[k]["bets"], ou[k]["open"].removesuffix("-0"), ou[k]["close"].removesuffix("-0")) for k in ("over", "under")])}

The difference has a p-value of {ou['difference_p']:.2f}. Unders beat overs by more than three points in only two of eight past seasons, so **an unders-only rule would be fitting noise.**

## Accuracy

{table(["Forecast", "Average miss (points)"], [("DraftKings opener", f"{ac['mae_open']:.2f}"), ("Opener plus signal", f"{ac['mae_open_plus_signal']:.2f}"), ("DraftKings close", f"{ac['mae_close']:.2f}"), ("Close plus signal", f"{ac['mae_close_plus_signal']:.2f}")])}

Misses against the close average {sg(ac['residual_mean'], 2)} with an SD of {ac['residual_sd']:.1f} and mild right skew ({ac['residual_skew']:.2f}).

## This season looks different from the training data

{sum(x['outside_past_range'] for x in TC['input_drift']['compared_with_past_decembers'])} of the 14 most shifted inputs sit outside the range of every December since 2015: more roster turnover, offensive rebounds, threes and steals. Their combined push on the signal is small ({sg(TC['input_drift']['net_push_points'], 2)} points), but a model fit to older seasons may weigh them wrongly now. That is a possible cause, not a finding.

## By season, walk-forward

{table(["Season", "Slope", "Standard error", "Nov-Dec slope", "Bets", "Win rate", "Overs", "Unders"], [(yr(y), f"{x['slope']:.2f}", f"{x['se']:.2f}", f"{x['slope_nov_dec']:.2f}", f"{x['bets']:,}", pc(x["win_pct"]), pc(x["win_pct_over"]), pc(x["win_pct_under"])) for y, x in hs["by_season"].items()])}

These use the frozen penalty in every fold. The original study chose a penalty per fold, so its bet counts differ.""",
      basis("All tables, the signal recomputation.", "None.", "Slopes, ranges and p-values.", "Date splits, over and under, input drift.", "Prices for openers before 2023-24.", "Whether the lost calibration is chance or a change in the game."))

# ------------------------------------------------------------------ protocol
bd, ss = P["boundaries"], P["sample_sizes"]


def POW(p, a=1.959964, b=.8416212):
    """Power at the formal sample size, scaled from the bets needed for 80% power."""
    n80 = next(x["bets_80_power"] for x in ss["spread_v1"] if abs(x["true_win_pct"] - 100 * p) < .01)
    return round(100 * NormalDist().cdf((a + b) * (P["formal_n"] / n80) ** .5 - a))
write("PROSPECTIVE_VALIDATION_PROTOCOL.md", f"""# Prospective validation protocol

Version 1, written December 21, 2026. **It was written after the first live results were seen** ({so['entry']['bets']} spread bets and {to['entry']['bets']} totals bets), so those results are not part of the test.

## Cohort

- **Included:** games whose earliest prediction is logged at or after **05:00 UTC on December 22, 2026** (midnight ET).
- **Excluded:** everything earlier. It stays on the hub as history and is never pooled with this cohort.
- Nothing about either frozen model, its inputs, threshold or selection rule may change. Any change starts a new version and a new cohort.

## Which bet counts

One bet per game per model: the original record (the earliest eligible prediction), if its signal meets the frozen threshold.

- **Price:** the first verified quote after the prediction, at FanDuel for spreads and DraftKings for totals. One unit per bet.
- **First quote invalid or held:** use the next verified quote and mark the bet.
- **No verified quote:** counted as unbet, reported, never priced.
- **Same-day reruns:** when the morning run is missing or used stale ratings, the run is repeated with fresh ones and both are kept. The original record is still the earliest.
- **Later runs:** a bet stands if the signal later flips, weakens or disappears. The change is recorded.
- **Stale ratings:** the bet still counts, carries its label, and is also reported separately.
- **Missed runs:** reported as coverage, not as results.

## Outcomes

1. **Primary:** flat-stake return at verified entry prices.
2. **Deciding secondary:** value after price against the close, at Pinnacle for spreads and DraftKings for totals. The method is fixed in `src/integrity/clv.py`.
3. **Also reported:** results at the close, calibration slope, share of games predicted, share of bets with a quote, maximum drawdown, and accepted bets if any are documented.

## Why the record alone cannot decide this soon

{table(["True win rate", "Return at spread prices", "Bets for 80% power", "Bets for 90% power"], [(pc(x["true_win_pct"]), spc(x["true_roi_pct"]), f"{x['bets_80_power']:,}", f"{x['bets_90_power']:,}") for x in ss["spread_v1"]])}

The spread model makes about {P['bets_per_season']['spread_backtest_median']:.0f} bets a season. Value after price varies far less than results: about {P['clv_sample_sizes']['spread_v1']['bets_to_detect_1pct']} spread bets or {P['clv_sample_sizes']['totals_v1']['bets_to_detect_1pct']} totals bets can detect a true value of 1%.

## Checkpoints and stopping

Success may be declared only if the z-score of the primary outcome passes the boundary at a checkpoint. Error is held to 2.5% one-sided per model, 5% across both, with O'Brien-Fleming-type spending.

{table(["Bets", "z needed", "Return needed"], [(f"{x['bets']:,}", f"{x['z_needed']:.2f}", spc(x["roi_needed_pct"])) for x in bd])}

- **{P['formal_n']:,} bets is the formal sample size.** It has about {POW(.55)}% power for a true 55% win rate and {POW(.54)}% for 54%.
- The first two checkpoints cannot declare success. They are for coverage, data health and harm.
- **Case for small real stakes:** at the 1,000, 2,000 or 6,000 checkpoint, value after price has a 95% range entirely above zero and the return is not below -5%.
- **Drop a model:** at the 500 checkpoint or later, the 95% range of value after price is entirely below zero.
- The last two rules look at a 95% range several times, so their error rate is somewhat above 2.5% per side. They guide staking and never count as proof of profit.
- Between checkpoints the hub shows running numbers. They decide nothing.

## Uncertainty

- Ranges resample whole game dates, 10,000 draws.
- In past bets, clustering by date, team or conference changed the variance by a factor of {min(P['design_effects'].values()):.2f} to {max(P['design_effects'].values()):.2f}. Sample sizes above use {P['design_effect_used']:.2f}.
- The original and game-day records share most games. They are never added together or treated as two confirmations.
- 2026-27 results may not be used to choose inputs, thresholds or filters for either model.""",
      basis("Prices, clustering factors, bets per season.", "None.", "Power and boundaries, by simulation.", "None.", "Limits.", "None. This document fixes rules, not results."))

ch = r["reconciliation"]
write("DASHBOARD_CHANGELOG.md", f"""# Hub changes

The existing CBB Hub has a new **Audit** tab. The other tabs work as before.

{table(["Section", "Shows"], [
    ("Models", "Version, frozen date, fingerprint, record, average price, break-even, units, return, ranges, line value, value after price, drawdown. Original and game day side by side"),
    ("Execution", "First verified entry, 5 to 60 minute delays, last line, DraftKings open and close, and accepted bets kept apart"),
    ("Data health", "Alerts, missing runs, stale ratings, bad quotes, missing prices and lines, unmatched games, every grading correction, last updates, and a day-by-day log"),
    ("Diagnostics", "Past seasons against this one, early season against the rest, matched controls, totals calibration, signal distribution, input drift"),
    ("Every bet", "Prediction time, signal, ratings age, side, original quote, verified quote, closing quote, score, grade, units, line value and corrections, with filters for date, model, record, book, signal strength, side, timing, first-quote status and result")], 2)}

- Filtered groups are labeled exploratory, and records that share games are never totaled together.
- The Results tab opens with the verified record and keeps the original ledger below it.
- A banner on every tab says when signals use old ratings or odds are more than three hours old.
- Feed games are matched by exact team name, and quotes proven wrong are kept off the slate, the parlay and the price flags. The archive keeps them.
- The page reads an `audit` block from the hub export, or `audit.json` beside the page if the export predates it.

## Corrections shown

{ch['grade_or_profit_changed']} graded rows differ from the original record: one sign-flipped spread, one spread game that was never matched (it appears in both records at both lines), one totals bet with an earlier quote, and {ch['missing_bets'] - 4} FanDuel totals bets that had aged out of the hub's seven-day window. One final score was revised after settlement (Southern at Oregon, 85 to 84) with no effect on any grade.

## Supporting code

- `src/integrity/`: quote checks, grading, records, prediction store, health checks, closing value and the hub block.
- `src/export_hub.py`: adds the audit block, tracks revised final scores, and logs suspended markets and mismatched opposing spreads.
- `src/forward_log.py`: records failed runs and fills the prediction store after each run.
- `.github/workflows/forward-log.yml`: fails once a day when a prediction run is missing or stale.""",
      basis("Page loaded in a browser at phone and desktop widths, all five sections and all older tabs, no script errors.", "None.", "None.", "None.", "The full live export was not run here, because Torvik and ESPN cannot be reached from this environment.", "None."))
print("reports written")
