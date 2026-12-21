# Test results

**109 passed, 1 xfailed.** Command: `python3 -m pytest tests -v`

The expected failure, `test_original_matcher_gives_one_record_to_one_game`, was there before this audit. It records the known fault in the original line matcher.

| File | Tests | Passed | Expected failure | Failed |
|---|--:|--:|--:|--:|
| tests/test_build_spreads_v2.py | 20 | 19 | 1 | 0 |
| tests/test_integrity.py | 36 | 36 | 0 | 0 |
| tests/test_model_margin_watch.py | 1 | 1 | 0 | 0 |
| tests/test_player_availability.py | 3 | 3 | 0 | 0 |
| tests/test_player_impact.py | 4 | 4 | 0 | 0 |
| tests/test_propline_daily.py | 3 | 3 | 0 | 0 |
| tests/test_spread_forward.py | 30 | 30 | 0 | 0 |
| tests/test_team_ratings.py | 6 | 6 | 0 | 0 |
| tests/test_track_record.py | 7 | 7 | 0 | 0 |

## Coverage of the audit's list

| Requirement | Tests in `tests/test_integrity.py` |
|---|---|
| Home and away spread orientation, neutral sites | `test_neutral_site_swap_flips_spread_and_prices_but_not_totals`, `test_grades` |
| Spread sign reversal | `test_butler_georgia_tech_flip_is_invalid_and_entry_moves_on`, `test_george_washington_utah_state_flip`, `test_contemporaneous_reversal_against_two_books_is_invalid` |
| Event matching | `test_similar_names_never_match_the_wrong_event` |
| Pushes and American odds | `test_grades`, `test_missing_things_are_never_priced` |
| Missing odds | `test_missing_things_are_never_priced`, `test_pepperdine_price_comes_from_the_second_archive_or_not_at_all` |
| Missing entry lines | `test_no_valid_quote_is_reported_not_replaced` |
| Quotes after tip, duplicates, stale quotes | `test_half_total_after_tip_prices_duplicates_and_stale` |
| Stale features | `test_freshness_labels`, `test_missing_run_and_stale_alerts` |
| Duplicate predictions, immutable ledger | `test_store_is_append_only_and_detects_edits`, `test_repository_store_is_intact_and_complete` |
| Overlapping records | `test_overlapping_records_are_separate_rows` |
| Direction changes and threshold crossings | `test_records_follow_threshold_crossings_and_side_changes` |
| Missing prediction runs | `test_december_19_and_20_show_as_missing_in_the_real_log`, `test_a_failed_prediction_run_leaves_a_trace` |
| Frozen hashes | `test_frozen_models_are_untouched` |
| Hub and ledger agree | `test_published_reconciliation_adds_up`, `test_hub_audit_block_matches_its_own_bets` |

The Butler, George Washington, Pepperdine and Alabama State incidents are permanent fixtures.

## Other checks

| Check | Result |
|---|---|
| `python3 frozen/v1/check.py` and `python3 frozen/spread_v1/check.py` | Both reproduce the stored training signals |
| `recalculate.py` on the exported bets (standard library only, none of the project's code) | Every exported grade matches, and 67 published records match |
| `python3 src/integrity/store.py verify` | Hash chain intact |
| `python3 src/integrity/health.py --strict` | Exits with an error, correctly: the latest run used December 17 ratings |
| Hub page in a browser at 390 and 1280 pixels | All sections draw, no script errors |

## Not tested

- The full live export and the GitHub workflow were not run here. Torvik and ESPN cannot be reached from this environment.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All results above. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | None. |
| **Exploratory** | None. |
| **Missing data** | A live run of the export and workflow. |
| **Unresolved** | None. |
