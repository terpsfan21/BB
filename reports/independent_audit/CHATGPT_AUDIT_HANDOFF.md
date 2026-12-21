# Audit handoff

Neither model has shown an edge that beats the price paid. Spread v1 is worth tracking on paper. Totals v1 should not be bet. Start with `AUDIT_EXECUTIVE_SUMMARY.md`.

## 1. Branch and commits

- Repository `terpsfan21/BB`, branch `audit/independent-v1`, started from `3ee9c33` on `claude/laughing-einstein-k2b9pr`.

| Commit | Subject |
|---|---|
| c45164f | integrity: quote validation (valid, quarantined, invalid) and an independent grading engine |
| 4a4fdb7 | integrity: separate records, hash-chained prediction store with backfill, corrected ledger |
| 3f5931f | forward log: record failed runs, label stale ratings, fail the hourly job on a missing or stale run |
| e6309d4 | integrity: price-adjusted closing-line value |
| f560145 | hub: Audit tab with corrected records, execution, data health, diagnostics and every bet |
| 68765df | tests: quote, grading, record, store, monitoring and hub checks with the December incidents as fixtures |
| a2650f9 | audit: scripts that reproduce every number in the independent audit |
| f367deb | audit: handoff and test report writer |
| 820fbcf | audit: reports, reconciliation ledger, results file and ChatGPT handoff |
| e189a38 | Fresh ratings every day: save them first, accept late clean copies, reject error pages, retry hourly |

The commit that adds these reports comes after the ones listed.

## 2. Files

- **Changed:** `.github/workflows/forward-log.yml`, `docs/FORWARD_TEST.md`, `reports/cbb_hub/index.html`, `scripts/backup_private.sh`, `src/export_hub.py`, `src/forward_log.py`
- **Added:** `audit/independent/altline.py`, `audit/independent/diagnosis.py`, `audit/independent/export_bets.py`, `audit/independent/historical.py`, `audit/independent/ia_common.py`, `audit/independent/leakage.py`, `audit/independent/live.py`, `audit/independent/market.py`, `audit/independent/protocol.py`, `audit/independent/recalculate.py`, `audit/independent/run_all.sh`, `audit/independent/selection.py`, `audit/independent/totals.py`, `audit/independent/write_handoff.py`, `audit/independent/write_reports.py`, `data/forward/finals_2027.csv`, `data/forward/prediction_store/2026-11.jsonl`, `data/forward/prediction_store/2026-12.jsonl`, `data/forward/run_log.csv`, `reports/independent_audit/AUDIT_EXECUTIVE_SUMMARY.md`, `reports/independent_audit/CHATGPT_AUDIT_HANDOFF.md`, `reports/independent_audit/CLV_VALIDATION.md`, `reports/independent_audit/CONTROL_GROUP_RESULTS.md`, `reports/independent_audit/DASHBOARD_CHANGELOG.md`, `reports/independent_audit/DATA_INTEGRITY_AUDIT.md`, `reports/independent_audit/EXECUTION_TIMING_ANALYSIS.md`, `reports/independent_audit/FEATURE_LEAKAGE_AUDIT.md`, `reports/independent_audit/HISTORICAL_BACKTEST_REPRODUCTION.md`, `reports/independent_audit/LIVE_LEDGER_RECONCILIATION.csv`, `reports/independent_audit/MODEL_SELECTION_BIAS.md`, `reports/independent_audit/PROSPECTIVE_VALIDATION_PROTOCOL.md`, `reports/independent_audit/SPREAD_2025_26_DIAGNOSIS.md`, `reports/independent_audit/TEST_RESULTS.md`, `reports/independent_audit/TOTALS_CALIBRATION.md`, `reports/independent_audit/results.json`, `reports/independent_audit/selection_grid.csv`, `src/integrity/__init__.py`, `src/integrity/clv.py`, `src/integrity/grading.py`, `src/integrity/health.py`, `src/integrity/hub.py`, `src/integrity/live.py`, `src/integrity/point_value.json`, `src/integrity/quotes.py`, `src/integrity/records.py`, `src/integrity/store.py`, `tests/fixtures/december_sign_flips.csv`, `tests/test_integrity.py`, and everything in `reports/independent_audit/`

## 3. Frozen models

| Folder | SHA-256 before | SHA-256 after |
|---|---|---|
| `frozen/spread_v1` | `1e8eaef381884d611aeff388cc357715a448fe0ff34a575b35388f69f0177ca4` | `1e8eaef381884d611aeff388cc357715a448fe0ff34a575b35388f69f0177ca4` |
| `frozen/v1` | `d8df2b87756c39ca2ec37db1fec4dd0ef41e3d28e6c011126080cd32eadf5535` | `d8df2b87756c39ca2ec37db1fec4dd0ef41e3d28e6c011126080cd32eadf5535` |

Computed with `cd frozen; find <folder> -type f | grep -v __pycache__ | sort | xargs sha256sum | sha256sum`.

## 4. Grading corrections

| Game | Model | Record | Graded at | Was | Now | Profit was | Profit now | Reason |
|---|---|---|---|---|---|---|---|---|
| Butler vs Georgia Tech | Spread | original | FanDuel first line | W | L | +0.909 | -1.000 | spread sign reversed |
| Denver vs Utah Tech | Totals | original | FanDuel first line | W | W | +0.909 | +0.952 | different quote selected |
| Southeastern Louisiana vs Hawaii | Spread | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: event not matched by live code |
| Southeastern Louisiana vs Hawaii | Spread | original | FanDuel last line | not listed | W | — | +0.833 | bet missing from original: event not matched by live code |
| Southeastern Louisiana vs Hawaii | Spread | gameday | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: event not matched by live code |
| Southeastern Louisiana vs Hawaii | Spread | gameday | FanDuel last line | not listed | W | — | +0.833 | bet missing from original: event not matched by live code |
| Vermont vs Merrimack | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| Iowa St. vs Iowa | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Mercyhurst vs Syracuse | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Colgate vs Iona | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| UMBC vs Wagner | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| UMKC vs Southeast Missouri St. | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| St. Bonaventure vs Temple | Totals | original | FanDuel first line | not listed | W | — | +0.952 | bet missing from original: quote aged out of hub window |
| Indiana St. vs Oregon | Totals | original | FanDuel first line | not listed | W | — | +0.952 | bet missing from original: quote aged out of hub window |
| Miami FL vs Texas | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Missouri vs Nebraska | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Campbell vs Gardner Webb | Totals | original | FanDuel first line | not listed | W | — | +0.952 | bet missing from original: quote aged out of hub window |
| Louisiana vs Oral Roberts | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Northern Illinois vs Lindenwood | Totals | original | FanDuel first line | not listed | W | — | +0.952 | bet missing from original: quote aged out of hub window |
| Central Michigan vs Eastern Michigan | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| Stonehill vs UMass Lowell | Totals | original | FanDuel first line | not listed | W | — | +0.870 | bet missing from original: quote aged out of hub window |
| Alabama vs St. John's | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| Lipscomb vs Eastern Kentucky | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| Abilene Christian vs Utah | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Alcorn St. vs Florida Gulf Coast | Totals | original | FanDuel first line | not listed | W | — | +0.870 | bet missing from original: quote aged out of hub window |
| Monmouth vs Robert Morris | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Central Connecticut vs Loyola MD | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Pepperdine vs Sacramento St. | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |
| Le Moyne vs Fairfield | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Northwestern St. vs Tennessee Martin | Totals | original | FanDuel first line | not listed | L | — | -1.000 | bet missing from original: quote aged out of hub window |
| Albany vs St. Bonaventure | Totals | original | FanDuel first line | not listed | W | — | +0.909 | bet missing from original: quote aged out of hub window |

"Not listed" means the hub's ledger left the bet out. One final score was also revised after settlement (Southern at Oregon, 85 to 84), with no grade affected. The original ledger is unchanged. Every row, changed or not, is in `LIVE_LEDGER_RECONCILIATION.csv`.

## 5. Corrected live records

Through December 20. **These records share games and must not be added together.** No accepted bets are documented, so all of this is theoretical.

| Record | W-L | Win rate | Units | Return | 95% range |
|---|--:|--:|--:|--:|--:|
| Spread v1, original, first verified line | 62-43 | 59.0% | +13.34 | +12.7% | -4.7 to +26.2% |
| Spread v1, original, last line | 57-48 | 54.3% | +3.54 | +3.4% | -13.0 to +16.2% |
| Spread v1, game day, first verified line | 48-36 | 57.1% | +7.38 | +8.8% | -13.8 to +22.5% |
| Spread v1, game day, last line | 44-40 | 52.4% | -0.14 | -0.2% | -23.1 to +14.2% |
| Totals v1, original, first DraftKings line | 124-115 | 51.9% | -2.04 | -0.9% | -12.5 to +11.4% |
| Totals v1, original, DraftKings close | 120-121 | 49.8% | -12.30 | -5.1% | -16.8 to +6.8% |
| Totals v1, original, FanDuel first line | 38-34 | 52.8% | +0.74 | +1.0% | -22.6 to +20.7% |

## 6 and 7. Historical results against the published ones

| Evaluation | Published | Reproduced | Win rate | Return | 95% range |
|---|--:|--:|--:|--:|--:|
| A: original data and training | 3,621-3,068-54 | 3,621-3,068-54 | 54.13% | +3.32% | +1.2 to +5.5% |
| B: corrected data and training | 2,945-2,508-47 | 2,966-2,536-46 | 53.91% | +2.89% | +0.5 to +5.4% |
| C: original training, corrected grading | 3,884-3,362-60 | 3,885-3,370-58 | 53.55% | +2.21% | +0.1 to +4.3% |

A is exact. B and C differ slightly, most likely because the raw SBR files are unavailable and recovered games use another source.

## 8. Leakage

- No use of the predicted game or later games was found.
- Strict constants from earlier seasons: 53.4%, against 53.4% with all-season constants on the same rebuilt inputs.
- Returning minutes cannot be rebuilt as they stood. Without them: 53.8%, +2.7%.
- Whether Torvik revised old tempo ratings cannot be proven either way.

## 9. Execution and closing value

- Spread v1 gains +0.52 points on the Pinnacle close, worth -0.6% after price (-3.1 to +1.7%).
- Totals v1 gains +0.78 points on the DraftKings close, worth -1.1% after price (-2.4 to +0.3%).
- 94% of spread entry lines were still up 15 minutes later. Limits are unknown.
- No historical execution test was possible, because past lines have no time stamps.

## 10. Controls

- Spread v1 returned +12.7% against -5.0% for matched bets it passed on (2.3% of draws did as well).
- Totals v1 returned -0.9% against -4.9% (25% of draws did as well).
- Past seasons, spread: +2.9% against -5.6% (z = 6.3).

## 11. Uncertainty

- Live ranges resample whole dates. They cover about four weeks for totals and 11 days for spreads.
- After allowing for choices, the historical return falls from +2.9% to +1.0% (-1.9 to +3.8%). The frozen recipe's p-value rises from 0.011 to 0.25.
- 2025-26 (396-402) cannot be put down to luck or to decline with confidence.
- Value after price assumes the closing market is right on average.
- Settling a true 54% win rate takes about 9,353 bets.

## 12. Tests

`python3 -m pytest tests -v`: **119 passed, 1 xfailed**. Details are in `TEST_RESULTS.md`.

## 13. Blockers

| Blocked | Why | What would clear it |
|---|---|---|
| Exact match of B and C | Raw SBR season files are not in the backup, and the site cannot be reached | The original files |
| Historical execution timing | Past lines have no time stamps | A paid historical odds archive |
| Morning and overnight prices | The odds collector stops when its host sleeps | An always-on host |
| Limits and accepted bets | Never recorded | Fill in `data/raw/wagers/accepted_wagers.csv` when a bet is placed |
| Circa closing lines | Not in the paid feed | Another source |
| Proof of the December 19-20 failure | No error log was kept | Nothing; future failures are logged |
| Live run of the new export and alerts | Torvik and ESPN cannot be reached from the audit environment, and GitHub runs scheduled jobs only from the default branch | Watch the first morning run |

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

| File | Holds |
|---|---|
| `live_bets.csv` | Every qualifying live bet in every record, with line, price, time, status, score and grade at each pricing moment |
| `historical_spread_bets.csv` | All bets in backtests A, B and C |
| `closing_line_value.csv` | Closing lines, no-vig chances and value for each bet and market |
| `ledger_reconciliation_full.csv` | Original against independent grade for every row |
| `quote_incidents.csv` | Rejected and flagged quotes |
| `results.json`, `selection_grid.csv` | All computed results; the 200 recipes |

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
- Does the 200-recipe grid fairly stand in for the original search?

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Sections 3 to 6, 8 to 10 and 12. |
| **Previously reported, not rerun** | Published backtest figures in section 7. |
| **Statistical inference** | Section 11 and all ranges. |
| **Exploratory** | None. |
| **Missing data** | See section 13. |
| **Unresolved** | Whether spread v1 has any value after price; whether 2025-26 marks a lasting change. |
