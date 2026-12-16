# Spread matching audit

Audit of how historical closing spreads were attached to games (`src/build_spreads.py`), a corrected matcher, and what changed. Frozen folders, the original builder, the original table and every original report are untouched; the corrected work lives in new files.

## Summary

- The original matcher could hand one sportsbook record to two different games. It did so for **305 SBR records (612 games) and 257 CBBD records (516 games)**. In all, **716 games** carried a market line taken from a record that was also given to another game.
- Of those, **355 games had a line that belonged to a different game** and are removed. On the games both tables keep, only **8 lines changed, 4 of them with the wrong sign**.
- The larger effect ran the other way: the original matcher refused to match any game whose date-and-score pair appeared twice, so it **left out 4,440 games that have a valid line** (coverage 81.6% → 87.9%). Because that rule depends on the final score, it removed a non-random slice of games.
- **2025–26 was not affected by wrong lines at all**: no reused record, no removed game, no changed line. It gained 408 games that had been left out.
- On qualifying predictions (variant C, signal of 1.0+): 7 came from games that are now removed (4–3), none changed sides, and 432 new qualifying games entered (208–219–5).

## The defect

`attach()` runs three passes (same date, then the day before, then the day after). After each pass it was meant to remove the source records it had used. The line that does this is switched off:

```
odds = odds.drop(index=m.index.intersection(odds.index)) if False else odds
```

It also indexes by the merged frame rather than the source frame, so it would not have removed the right rows even if switched on. A record matched in the first pass therefore stayed available, and a second game with the same score pair on an adjacent date could take it. Within a pass, games sharing a date and score pair were all dropped, which is the source of the lost coverage. Team names were never used.

`tests/test_build_spreads_v2.py::ReuseBug::test_original_matcher_gives_one_record_to_one_game` reproduces this against the unmodified original function. It is marked as an expected failure so the suite records the defect without editing the original code.

## Corrected method

New files: `src/spread_sources.py` (reads each source into one row per record with a stable id: SBR file, sheet and row pair; CBBD game id) and `src/build_spreads_v2.py`.

1. **Team identities.** Source team names are mapped to schedule names by voting over unambiguous same-date score matches (at least 2 votes and a 90% share). 410 of 419 SBR names and 369 of 428 CBBD names are mapped; the rest never appear against a Division I opponent in an unambiguous game.
2. **Candidates in confidence tiers**, strongest first: A same date, both teams and the score agree; B one day off, both teams and the score agree (a date shift is accepted only with full team corroboration); C same date, one team known and agreeing, score agrees; D same date, score only, no team information; E one day off, one team and score. A source record or a game with two candidates in its best tier is quarantined, not guessed, and never falls through to a weaker tier.
3. **One to one.** A record is consumed when used; both adjacent dates are resolved together inside one tier rather than in sequence; uniqueness is asserted on both sides before anything is written.
4. **Orientation** comes from team identity, not from who is listed first, and is checked against the score.
5. **Unchanged for the main comparison:** SBR is preferred to CBBD where both exist, games where the two sources differ by more than 3 points are dropped by the study's loader, and the Torvik "suspect" rule is applied exactly as before.

Result: SBR 29,722 tier A, 13 tier B, 6 tier C; CBBD 54,389 tier A, 52 tier B; no tier D or E was needed. Quarantined: 43 SBR records (40 where both teams match but the score differs, 3 where the score matches but the teams conflict) and 28 CBBD records (26 and 2). The source's home side is the schedule's home team in 99.8% (SBR) and 99.9% (CBBD) of non-neutral games.

## Before and after, by season

"Reused" counts games whose line came from a record that was also given to another game. "Removed" games had a line in the original table and have none now because that line belonged to a different game.

| Season | Games | Original matched | Corrected matched | Newly matched | Removed | Reused | Line changed | Sign flipped | Coverage before | Coverage after |
|---|---|---|---|---|---|---|---|---|---|---|
| 2014–15 | 5,499 | 2,694 | 2,852 | 252 | 94 | 180 | 0 | 0 | 49.0% | 51.9% |
| 2015–16 | 5,516 | 3,806 | 4,017 | 284 | 73 | 146 | 1 | 1 | 69.0% | 72.8% |
| 2016–17 | 5,535 | 3,781 | 4,018 | 307 | 70 | 138 | 0 | 0 | 68.3% | 72.6% |
| 2017–18 | 5,540 | 3,853 | 4,070 | 288 | 71 | 146 | 2 | 0 | 69.5% | 73.5% |
| 2018–19 | 5,603 | 5,110 | 5,596 | 487 | 1 | 10 | 2 | 1 | 91.2% | 99.9% |
| 2019–20 | 5,328 | 4,894 | 5,325 | 432 | 1 | 2 | 0 | 0 | 91.9% | 99.9% |
| 2020–21 | 3,944 | 3,699 | 3,934 | 236 | 1 | 8 | 3 | 2 | 93.8% | 99.7% |
| 2021–22 | 5,475 | 4,972 | 5,450 | 479 | 1 | 2 | 0 | 0 | 90.8% | 99.5% |
| 2022–23 | 5,714 | 5,284 | 5,714 | 430 | 0 | 0 | 0 | 0 | 92.5% | 100.0% |
| 2023–24 | 5,726 | 4,928 | 5,301 | 404 | 31 | 60 | 0 | 0 | 86.1% | 92.6% |
| 2024–25 | 5,764 | 5,013 | 5,434 | 433 | 12 | 24 | 0 | 0 | 87.0% | 94.3% |
| 2025–26 | 5,752 | 5,337 | 5,745 | 408 | 0 | 0 | 0 | 0 | 92.8% | 99.9% |
| **All** | 65,396 | 53,371 | 57,456 | 4,440 | 355 | 716 | 8 | 4 | 81.6% | 87.9% |

The reuse is concentrated in 2014–15 to 2017–18 (about 140 to 180 games a season), which are training seasons for every test fold, and in 2023–24 (60) and 2024–25 (24). Corrected matches by date: 57,423 on the exact date, 33 adjusted by a day (each with both teams and the score agreeing). Confidence: 57,450 high, 6 medium.

## Effect on scored predictions

Walk-forward test seasons 2018–19 to 2025–26, variant C, after the study's own eligibility rules.

| | Count | Record at signal 1.0+ |
|---|---|---|
| Eligible games, original table | 38,308 | |
| Eligible games, corrected table | 41,492 | |
| In both | 38,272 | |
| Removed (line belonged to another game) | 36 | 4-3-0 |
| Added (valid line, previously left out) | 3,220 | 208-219-5 |
| In both, line changed | 1 | sign flipped: 0 |
| In both, qualifying before and after, same side | | 2580-2151-35 |
| In both, side switched | 0 | |
| In both, qualified before, not after retraining | | 1037-914-19 |
| In both, qualifies only after retraining | | 157-138-7 |

Wrong lines on scored games were rare (36 eligible games in the test seasons). The retraining effect is larger: with the 4,440 recovered games in the training data, coefficients shrink, the signal's spread falls from 0.745 to 0.666 points, and about 2,000 games fall below the 1.0 threshold. The mean absolute change in signal on common games is 0.134 points (largest 0.87); original and corrected signals correlate at 0.977.

### Why the left-out games matter

A game was left out when another game on the same date had the same pair of final scores. Common score pairs are more likely to collide, so the excluded games are not a random sample: their closing-line error is smaller on average (mean absolute error 7.3 points against 8.9 for the rest) and the model is 208–219 on the ones that qualify. Excluding them made the training target look slightly more predictable than it is.

### 2025–26 on its own

No reused record, no removed game, no changed line. 408 games recovered. Qualifying predictions: added 21–36, left the threshold after retraining 123-137-1, entered 24-22-1, unchanged 348-347-4. Original 471–484 (49.3%); corrected 393–405–5 (49.2%). The matching defect does not explain the season.

## Tests

`tests/test_build_spreads_v2.py`, 20 tests: the original defect (expected failure), identical scores on consecutive days, identical scores on the same day, unnamed ambiguous records quarantined, no reuse in a later pass, both adjacent dates resolved together, exact duplicates collapsed, conflicting duplicates quarantined, a midnight date shift needs team identity, missing identity falls to the legacy tier only when unique, score conflicts quarantined, home and away favourites and underdogs, reversed listing order, neutral sites, pick'em, wrong orientation, push arithmetic, source priority, and name learning. All pass.

## Limits and open items

- Team-name mapping is learned from the data, not from a hand-checked table. 9 SBR and 59 CBBD names stay unmapped; they belong to non-Division I teams or teams with no unambiguous game.
- 71 source records are quarantined rather than resolved. They are listed privately with reasons.
- SBR covers 2014–15 to 2020–21 only; later seasons rest on CBBD alone, so the cross-source disagreement filter cannot operate there.
- The totals dataset is attached by a different function (`build_dataset.attach_by_score`), which drops both games when a date-and-score pair repeats. It cannot reuse a record, but it has the same score-dependent exclusion. It was not audited here and the frozen totals model was not touched.
- Changed files for this part: new `src/spread_sources.py`, `src/build_spreads_v2.py`, `tests/test_build_spreads_v2.py`, `audit/common.py`, `audit/reproduce_original.py`, `audit/match_audit.py`. `src/build_spreads.py` and the stored table are unchanged (hashes in the private start manifest).

## Reproduce

All commands run from the audit worktree (`/home/user/BB_audit`, local branch `audit/spread-v1`, started from commit `1aa9d70cf115ba8ce3d0eebf67512882c3c0cd8d`). They read existing local files only and make no network calls.

```
python3 audit/reproduce_original.py     # rerun the original builder and study, compare with stored and published numbers
python3 src/build_spreads_v2.py         # corrected matching -> private corrected table
python3 audit/match_audit.py            # original matcher traced, compared with corrected, by season
python3 audit/backtest.py               # nine combinations on original and corrected data, with the decomposition
python3 audit/strict.py                 # strict walk-forward (about 11 minutes)
python3 audit/alpha_multi.py            # alpha audit and best-of-nine uncertainty
python3 audit/diagnosis.py              # 2025-26 diagnosis
python3 audit/distance.py               # opening line against closing line
python3 audit/forward_replay.py         # replay the private quote archive through the shared selection and ledger
python3 audit/forward_distance.py       # forward leans graded at lines from different hours before tip
python3 audit/write_reports.py          # these reports
python3 -m pytest tests -q              # 73 passed, 1 expected failure (the test that documents the original defect)
python3 frozen/spread_v1/check.py && python3 frozen/v1/check.py
```

Game-level audit trails are in ignored private storage, `data/raw/audit/` (start manifest with file hashes, original and corrected tables, match and quarantine tables, every scored frame, result files, the replayed ledger). Nothing in this report is game-level.
