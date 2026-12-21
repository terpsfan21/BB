"""Writes TEST_RESULTS.md (from the saved pytest output) and CHATGPT_AUDIT_HANDOFF.md (from results.json and git)."""
import subprocess
import sys
from collections import OrderedDict

from write_reports import A, B, CC, H, K, L, OUT, P, S, T, basis, nest, pc, pin, r, rec, rng, sg, sg_, so, spc, sr, st, table, to, dkc, write

BASE, FROZEN = "3ee9c3382220497177ea9d31b2e098276198c88a", (("frozen/spread_v1", "1e8eaef381884d611aeff388cc357715a448fe0ff34a575b35388f69f0177ca4"), ("frozen/v1", "d8df2b87756c39ca2ec37db1fec4dd0ef41e3d28e6c011126080cd32eadf5535"))
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True, cwd=OUT.parents[1]).stdout.strip()
log = open(sys.argv[1], encoding="utf-8").read().splitlines()
tests = [x.split(" [")[0].strip().split("::", 1) for x in log if "::" in x and (" PASSED" in x or " XFAIL" in x or " FAILED" in x or " SKIPPED" in x)]
last = log[-1].strip("= ")
by = OrderedDict()
for f, t in tests:
    by.setdefault(f, []).append(t)
state = lambda ts, s: sum(t.endswith(s) for t in ts)
now = {f: sh(f"cd frozen && find {f.split('/')[1]} -type f | grep -v __pycache__ | sort | xargs sha256sum | sha256sum").split()[0] for f, _ in FROZEN}
assert all(now[f] == h for f, h in FROZEN), "a frozen model changed"
cover = [("Home and away spread orientation, neutral sites", "test_neutral_site_swap_flips_spread_and_prices_but_not_totals, test_grades"), ("Spread sign reversal", "test_butler_georgia_tech_flip_is_invalid_and_entry_moves_on, test_george_washington_utah_state_flip, test_contemporaneous_reversal_against_two_books_is_invalid"),
         ("Event matching", "test_similar_names_never_match_the_wrong_event"), ("Pushes and American odds", "test_grades, test_missing_things_are_never_priced"),
         ("Missing odds", "test_missing_things_are_never_priced, test_pepperdine_price_comes_from_the_second_archive_or_not_at_all"), ("Missing entry lines", "test_no_valid_quote_is_reported_not_replaced"),
         ("Quotes after tip, duplicates, stale quotes", "test_half_total_after_tip_prices_duplicates_and_stale"), ("Stale features", "test_freshness_labels, test_missing_run_and_stale_alerts"),
         ("Duplicate predictions, immutable ledger", "test_store_is_append_only_and_detects_edits, test_repository_store_is_intact_and_complete"), ("Overlapping records", "test_overlapping_records_are_separate_rows"),
         ("Direction changes and threshold crossings", "test_records_follow_threshold_crossings_and_side_changes"), ("Missing prediction runs", "test_december_19_and_20_show_as_missing_in_the_real_log, test_a_failed_prediction_run_leaves_a_trace"),
         ("Frozen hashes", "test_frozen_models_are_untouched"), ("Hub and ledger agree", "test_published_reconciliation_adds_up, test_hub_audit_block_matches_its_own_bets")]
names = " ".join(t for ts in by.values() for t in ts)
for _, t in cover:
    assert all(x in names for x in t.split(", ")), t
write("TEST_RESULTS.md", f"""# Test results

**{last.split(' in ')[0]}.** Command: `python3 -m pytest tests -v`

The expected failure, `test_original_matcher_gives_one_record_to_one_game`, was there before this audit. It records the known fault in the original line matcher.

{table(["File", "Tests", "Passed", "Expected failure", "Failed"], [(f, len(t), state(t, "PASSED"), state(t, "XFAIL"), state(t, "FAILED")) for f, t in by.items()])}

## Coverage of the audit's list

{table(["Requirement", "Tests in `tests/test_integrity.py`"], [(a, ", ".join(f"`{x}`" for x in b.split(", "))) for a, b in cover], 2)}

The Butler, George Washington, Pepperdine and Alabama State incidents are permanent fixtures.

## Other checks

{table(["Check", "Result"], [
    ("`python3 frozen/v1/check.py` and `python3 frozen/spread_v1/check.py`", "Both reproduce the stored training signals"),
    ("`recalculate.py` on the exported bets (standard library only, none of the project's code)", "Every exported grade matches, and 67 published records match"),
    ("`python3 src/integrity/store.py verify`", "Hash chain intact"),
    ("`python3 src/integrity/health.py --strict`", "Exits with an error, correctly: the latest run used December 17 ratings"),
    ("Hub page in a browser at 390 and 1280 pixels", "All sections draw, no script errors")], 2)}

## Not tested

- The full live export and the GitHub workflow were not run here. Torvik and ESPN cannot be reached from this environment.""",
      basis("All results above.", "None.", "None.", "None.", "A live run of the export and workflow.", "None."))

files = [x.split("\t") for x in sh(f"git diff --name-status $(git merge-base HEAD origin/claude/laughing-einstein-k2b9pr) HEAD").splitlines()]
mine = [(s, f) for s, f in files]
chg = r["reconciliation"]["changes"]
one = lambda c: (f"{c['away']} vs {c['home']}", "Spread" if c["model"] == "spread_v1" else "Totals", c["record"], c["graded_at"], c.get("original_grade") or "not listed", c["independent_grade"], sg(c.get("original_profit"), 3), sg(c["corrected_profit"], 3), c["discrepancy_source"].replace("_", " ").lower().replace(":", ": "))
lr = lambda n, z: (n, rec(z), pc(z["win_pct"]), sg(z["units"], 2), spc(z["roi_pct"]), rng(z["roi_lo"], z["roi_hi"]) + "%")
commits = sh(f"git log --no-merges --first-parent --reverse --format='%h|%s' {BASE}..HEAD").splitlines()
write("CHATGPT_AUDIT_HANDOFF.md", f"""# Audit handoff

Neither model has shown an edge that beats the price paid. Spread v1 is worth tracking on paper. Totals v1 should not be bet. Start with `AUDIT_EXECUTIVE_SUMMARY.md`.

## 1. Branch and commits

- Repository `terpsfan21/BB`, branch `audit/independent-v1`, started from `{BASE[:7]}` on `claude/laughing-einstein-k2b9pr`.

{table(["Commit", "Subject"], [x.split("|", 1) for x in commits], 2)}

The commit that adds these reports comes after the ones listed.

## 2. Files

- **Changed:** {', '.join(f'`{f}`' for s, f in mine if s == 'M')}
- **Added:** {', '.join(f'`{f}`' for s, f in mine if s == 'A')}, and everything in `reports/independent_audit/`

## 3. Frozen models

{table(["Folder", "SHA-256 before", "SHA-256 after"], [(f"`{f}`", f"`{h}`", f"`{now[f]}`") for f, h in FROZEN], 3)}

Computed with `cd frozen; find <folder> -type f | grep -v __pycache__ | sort | xargs sha256sum | sha256sum`.

## 4. Grading corrections

{table(["Game", "Model", "Record", "Graded at", "Was", "Now", "Profit was", "Profit now", "Reason"], [one(c) for c in chg], 9)}

"Not listed" means the hub's ledger left the bet out. One final score was also revised after settlement (Southern at Oregon, 85 to 84), with no grade affected. The original ledger is unchanged. Every row, changed or not, is in `LIVE_LEDGER_RECONCILIATION.csv`.

## 5. Corrected live records

Through December 20. **These records share games and must not be added together.** No accepted bets are documented, so all of this is theoretical.

{table(["Record", "W-L", "Win rate", "Units", "Return", "95% range"], [lr("Spread v1, original, first verified line", so["entry"]), lr("Spread v1, original, last line", so["close"]), lr("Spread v1, game day, first verified line", sg_["entry"]), lr("Spread v1, game day, last line", sg_["close"]), lr("Totals v1, original, first DraftKings line", to["entry"]), lr("Totals v1, original, DraftKings close", to["dk_close"]), lr("Totals v1, original, FanDuel first line", L["totals_v1_fanduel"]["original"]["entry"])])}

## 6 and 7. Historical results against the published ones

{table(["Evaluation", "Published", "Reproduced", "Win rate", "Return", "95% range"], [(n, "-".join(f"{x:,}" for x in H["published"][k]), rec(z["all"]), pc(z["all"]["win_pct"], 2), spc(z["all"]["roi_pct"], 2), rng(z["all"]["roi_lo"], z["all"]["roi_hi"]) + "%") for k, n, z in (("A", "A: original data and training", A), ("B", "B: corrected data and training", B), ("C", "C: original training, corrected grading", CC))])}

A is exact. B and C differ slightly, most likely because the raw SBR files are unavailable and recovered games use another source.

## 8. Leakage

- No use of the predicted game or later games was found.
- Strict constants from earlier seasons: {pc(sr['strict: rebuilt rates, constants from earlier seasons only']['win_pct'])}, against {pc(sr['rates rebuilt from Division I box scores, all-season constants']['win_pct'])} with all-season constants on the same rebuilt inputs.
- Returning minutes cannot be rebuilt as they stood. Without them: {pc(sr['without returning minutes']['win_pct'])}, {spc(sr['without returning minutes']['roi_pct'])}.
- Whether Torvik revised old tempo ratings cannot be proven either way.

## 9. Execution and closing value

- Spread v1 gains {sg(pin['point_clv'], 2)} points on the Pinnacle close, worth {spc(pin['ev_vs_close_pct'])} after price ({rng(pin['ev_lo'], pin['ev_hi'])}%).
- Totals v1 gains {sg(dkc['point_clv'], 2)} points on the DraftKings close, worth {spc(dkc['ev_vs_close_pct'])} after price ({rng(dkc['ev_lo'], dkc['ev_hi'])}%).
- {T['spread_v1']['quote_survival']['15 min']['same_line_pct']:.0f}% of spread entry lines were still up 15 minutes later. Limits are unknown.
- No historical execution test was possible, because past lines have no time stamps.

## 10. Controls

- Spread v1 returned {spc(K['spread_live']['roi_pct']['model'])} against {spc(K['spread_live']['roi_pct']['controls_mean'])} for matched bets it passed on ({100 * K['spread_live']['roi_pct']['p_controls_as_good']:.1f}% of draws did as well).
- Totals v1 returned {spc(K['totals_live']['roi_pct']['model'])} against {spc(K['totals_live']['roi_pct']['controls_mean'])} ({100 * K['totals_live']['roi_pct']['p_controls_as_good']:.0f}% of draws did as well).
- Past seasons, spread: {spc(K['spread_historical']['model_roi_pct'])} against {spc(K['spread_historical']['matched_control_roi_pct'])} (z = {K['spread_historical']['z']:.1f}).

## 11. Uncertainty

- Live ranges resample whole dates. They cover about four weeks for totals and 11 days for spreads.
- After allowing for choices, the historical return falls from {spc(S['frozen_recipe']['roi_pct'])} to {spc(nest['roi_pct'])} ({rng(nest['roi_lo'], nest['roi_hi'])}%). The frozen recipe's p-value rises from {S['single_test_p']:.3f} to {S['p_frozen_recipe_allowing_for_all_recipes']:.2f}.
- 2025-26 ({rec(st['by_season']['2026'])}) cannot be put down to luck or to decline with confidence.
- Value after price assumes the closing market is right on average.
- Settling a true 54% win rate takes about {P['sample_sizes']['spread_v1'][2]['bets_80_power']:,} bets.

## 12. Tests

`python3 -m pytest tests -v`: **{last.split(' in ')[0]}**. Details are in `TEST_RESULTS.md`.

## 13. Blockers

{table(["Blocked", "Why", "What would clear it"], [
    ("Exact match of B and C", "Raw SBR season files are not in the backup, and the site cannot be reached", "The original files"),
    ("Historical execution timing", "Past lines have no time stamps", "A paid historical odds archive"),
    ("Morning and overnight prices", "The odds collector stops when its host sleeps", "An always-on host"),
    ("Limits and accepted bets", "Never recorded", "Fill in `data/raw/wagers/accepted_wagers.csv` when a bet is placed"),
    ("Circa closing lines", "Not in the paid feed", "Another source"),
    ("Proof of the December 19-20 failure", "No error log was kept", "Nothing; future failures are logged"),
    ("Live run of the new export and alerts", "Torvik and ESPN cannot be reached from the audit environment, and GitHub runs scheduled jobs only from the default branch", "Watch the first morning run")], 3)}

## 14. Reproducing everything

```bash
git clone https://github.com/terpsfan21/BB && cd BB && git checkout audit/independent-v1
# private odds archive (owner access), cloned beside the repository
git clone https://github.com/terpsfan21/bb-private-data ../bb-private-data
BB_PRIVATE_BACKUP=../bb-private-data scripts/backup_private.sh --restore
pip install pandas numpy scipy pyarrow pytest
audit/independent/run_all.sh
python3 -m pytest tests -v
```

Without the private archive, use the bet-level files supplied with this handoff:

```bash
python3 recalculate.py .                 # rebuilds every record from the CSV files
python3 recalculate.py . results.json    # and compares them with the published numbers
```

{table(["File", "Holds"], [
    ("`live_bets.csv`", "Every qualifying live bet in every record, with line, price, time, status, score and grade at each pricing moment"),
    ("`historical_spread_bets.csv`", "All bets in backtests A, B and C"),
    ("`closing_line_value.csv`", "Closing lines, no-vig chances and value for each bet and market"),
    ("`ledger_reconciliation_full.csv`", "Original against independent grade for every row"),
    ("`quote_incidents.csv`", "Rejected and flagged quotes"),
    ("`results.json`, `selection_grid.csv`", "All computed results; the 200 recipes")], 2)}

The bet files hold quotes from a paid feed. They are kept out of the public repository, and `LIVE_LEDGER_RECONCILIATION.csv` there leaves routine lines blank.

## 15. Next steps

1. Check the next morning run. It should clear the stale-ratings alert. The branch was merged into the live one on December 21.
2. Confirm that the longer odds schedule (6 AM to midnight Eastern) closes the morning gap.
3. Move the odds collector to an always-on host to cover the rest of the night.
4. Follow `PROSPECTIVE_VALIDATION_PROTOCOL.md` unchanged. The cohort begins with games first predicted at or after 05:00 UTC on December 22.
5. Record any real bet in the accepted-bets file, with the line, price and stake actually taken.

## Questions worth checking

- Is the value-after-price method in `CLV_VALIDATION.md` sound, given that it leans on past games to price a half point or more?
- Are the matched controls close enough to the model's bets?
- Does the 200-recipe grid fairly stand in for the original search?""",
      basis("Sections 3 to 6, 8 to 10 and 12.", "Published backtest figures in section 7.", "Section 11 and all ranges.", "None.", "See section 13.", "Whether spread v1 has any value after price; whether 2025-26 marks a lasting change."))
print("handoff written")
