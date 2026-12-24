# Historical schedule repair

From the repository root, use the research Python environment with pandas, pyarrow and pytest. Supply the original processed games.parquet and odds_books.parquet. In an authorized private checkout of bb-private-data at d5619c75c32e500da843ee3865ced4e1f8abc505, point to 2016–26 CBBD lines JSONs and 2018–22 CBBD games parquet files. The full run verified Git blob hashes for 29 line files and 710 daily games files.

```bash
python -m pytest -q research_v3/identity
python -m research_v3.identity.run \
  --lines ../bb-private-data/data/raw/cbbd/lines \
  --games ../bb-private-data/data/raw/cbbd/games \
  --processed data/processed --out work3/identity
```

The optional games folder supplies direct ESPN IDs from play-by-play headers. Omitting it reduces coverage and changes verification counts. Never publish these archive outputs. Nothing reads the 2027 cohort.

## Identity and verification

* The schedule projection permits only season, schedule key, date, both teams and neutral flag. The reviewed historical dictionary uses season-bounded CBBD team IDs plus exact names. Its two LIU records handle the overlapping 2016–19 Brooklyn identifier. It rejects ambiguous punctuation matches such as Missouri S&T for Missouri State. Historical scope ends in 2026. Review new team identities before extending it.
* Resolve a unique unordered opponent pair by season and Eastern date. Quarantine duplicates and midnight date shifts. Cross-check nonneutral roles. A separate resolver infers aliases from unique calendar and opponent pairs with at least four votes. Prior-year and same-year results are reported separately. Same-season confirmation is retrospective identity QA only. Neither resolver uses a final score, line, inherited ESPN mapping or future result. Against 59,800 exact fixtures the same-season resolver confirmed 59,798 and contradicted none.
* When available, independent CBBD game headers must agree on both team IDs and UTC date for ESPN linkage. All 19 incomplete checks involved a missing team ID. Those rows remain in review. One uncovered scheduling gap has a curated supplement using the [Kentucky pregame notice](https://ukathletics.com/news/2017/11/16/mens-basketball-still-learning-cats-return-to-action-vs-etsu/) and the [ESPN schedule](https://www.espn.com.au/mens-college-basketball/team/schedule/_/id/96/season/2018) link to event 400987177. The Australian schedule displays the next calendar day. November 17 at 7 p.m. Eastern equals November 18 at 00:00 UTC. The supplement cannot override a candidate.
* Save events.parquet and mapping.csv with SHA-256 before loading betting fields or reconstructing the original collision label for denominator accounting. This diagnostic never changes identity. The verified flag excludes ambiguous roles, offsets, failed source checks and unsupported mappings. Coverage uses reported totals within 80–250 points. The 4,604 collisions produced 4,604 candidates. Eleven require review, comprising five offsets, three missing source team IDs, two role conflicts and one unsupported map. Of 4,593 verified links, 4,171 have a total in at least one archive and 560 have both CBBD fields at a common book. No market receipt or execution follows from this linkage.
* Review coverage.csv and book_coverage.csv for season splits. The collision_audit.csv diagnostic is forbidden as a model feature. Review.csv contains quarantined schedule rows and orphans.parquet includes unmatched CBBD events, often outside the D1 population. Join lines.parquet and espn_books.parquet by canonical_game_id, always filtering verified_identity. Reported archive totals lack proof of offer time. No V1/V2 artifact or historical grade is rewritten.

