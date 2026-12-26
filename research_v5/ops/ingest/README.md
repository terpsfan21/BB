# Basketball ingestion

Seals what was known about each upcoming slate and stores the frozen V3 model states before any opening total appears.
It uses `research_v4.pregame` unchanged: same contract, same validator, same exclusive writer.

    python -m research_v5.ops.ingest run [--days 4]        # hourly; one summary line, exit 0 or 1
    python -m pytest -q research_v5/ops/ingest             # no network
    python -m research_v5.ops.ingest.checks {parity,forecasts,semantics} --archive <worktree with work3 and work4>

A slate on day D uses games through D-4, so it can be built from the morning of D-3 (Eastern). A pass covers D+0 to D+3 and lists games to D+6.
If another run holds the lock, a second one does nothing and exits 0. With a failed download the pass continues on held data, reports the error and exits 1.

## Interfaces

    from research_v5.ops.ingest import load_states, match, schedule, retrospective_states, final_totals
    load_states(slate=None, before=None, ops=None) -> {game_id: state}    # newest valid ready state completed strictly before `before`
    match(away, home, commence_utc, path=None) -> dict | None             # game_id, tip_utc, team1, team2, date, muid, neutral, flipped, neutral_flip
    schedule(path=None) -> [dict]                                         # 2 days back to 6 days ahead, same keys without the flips
    retrospective_states(date) -> [state]                                 # simulation=True, synthetic receipts; for fitting only
    final_totals() -> {game_id: float}                                    # outcomes: only the April 2027 evaluator may call it

`match` needs exact names or listed aliases, and a time within 6 hours of the tip or on the same Eastern date. Two candidates give None.

## Files in `data/raw/v5_ops/` (private)

| Path | Content |
|---|---|
| `states/<slate>/<stamp>.jsonl` | published states and abstentions, never replaced |
| `bundles/<slate>/<stamp>/` | manifest, meta and hard links to the four tables |
| `store/<sha256>.parquet` | each table once; `bundle.materialise(folder)` rebuilds a bundle from store and manifest |
| `rejected/<slate>/` | a bundle the contract refused although that slate already had ready states |
| `ratings/`, `frozen/` | daily ratings copies; the two pinned model files |
| `receipts.csv` | when each row's present content was first in hand here (append-only) |
| `final_clocks.csv` | per game: the source of its final time and of its box |
| `box_corrections.jsonl` | each corrected box value once (append-only) |
| `identity.json`, `ingest_status.json`, `ingest_log.jsonl` | games and names; last pass; one line per pass |
| `raw/` | downloads, can be fetched again, not backed up |

A new revision is made only when facts change (schedule, boxes, ratings, history, model, correction note). A new receipt of the same facts is not a change.

## Rules

- **Receipts** are this host's clock after the download arrived. Nothing is backfilled; mornings without a ratings copy stay missing.
- **Final time**: ESPN's last play clock when it is plausible. Otherwise the first time it was seen final here, if that is by the next day.
  Otherwise 23:59:59 ET of the next day, which is an upper bound and not an observation (9 of 2,234 games on 2026-12-25).
- **Completeness**: every D1 final through D-4 must be in both Torvik and ESPN with the same score. A missing game, a score conflict or an
  unresolved box blocks every slate that needs that day. The contract is never loosened.
- **Sources**: Torvik gives boxes, league date, home/away order and neutral flag, as in training. ESPN gives tips, venues, halves and clocks.
- **Abstentions**: unknown opponent, venue or tip, the two sources naming different dates or home teams, or a game in only one source.
- **Ratings copies** are saved only between 5 AM Eastern and the first tip (16:00 UTC at the latest when no tip is known), and only while the UTC and
  Eastern dates agree. A copy stamped earlier is set aside: it stays where it is, is never renamed or used, and is listed in
  `ingest_status.json` as `excluded_ratings_clocks`. This also covers copies that arrive in `data/forward`.
- **The ratings receipt is rounded up to a whole second**, so a pass waits for it before it seals. A refusal over the clock alone is tried again.
- **A refused revision is an error.** The pass exits 1 and says so on every run until a newer revision is accepted. `ready` counts the games that
  have a usable state from any revision; `newest_revision` says how the latest one did.

## Departure from V3 training: corrected boxes

In 3 of 2,234 games one team's made shots add up to 2 points less than its own score, in Torvik and ESPN alike. V3's training left such boxes
out of the team rates; the real-clock contract refuses the whole slate. Here the short team gets one more made two-pointer (FGM and FGA +1), only when
ESPN's play-by-play adds up exactly to the final score of both teams and agrees with every other shot in the box. Otherwise the slate stays blocked.

Corrected: Colgate-Washington 2026-11-02, Wofford-Queens 2026-11-14, Western Carolina-Wake Forest 2026-11-21. The manifest, `meta.json`,
`box_corrections.jsonl` and `ingest_status.json` all record it. Measured against leaving the boxes out, at a line of 145: 22 December mean 0.008 and
largest 0.31 points (Western Carolina-Wofford); 28 December mean 0.005 and largest 0.04. The V3A total does not change.

## The early ratings copy of December 26, 2026

`ratings/20261226T0024Z.json.gz` was downloaded at 00:24 UTC, 7:24 PM Eastern on December 25. No game was played that day, so the window had no tip to
close it and ran to 16:00 of the UTC date, which was already the next day. The contract refused the December 28 revision `20261226T002418Z` built from it;
the 11 games kept their states from `20261225T214204Z`. No forecast used it. The file and the refused revision are kept as they were.
`src/forward_log.py` (V1) has the same window rule. This host runs V1 at 10:23 and 21:23 UTC only, when the rule is right, so V1 was left unchanged.

## Limits

- There are no D1-vs-D1 games on 25, 26 and 27 December 2026 in either source, so those slates have no states.
- Retrospective states start with 2026-12-08: the first ratings copy held is effective 2026-12-04.
- They use today's schedule and boxes. Two archived V3A forecasts differ by 2.18 points because Torvik changed the neutral flag afterwards.
- Games that tip after midnight Eastern abstain, because Torvik files them under the previous day.
- `d1_finals_expected` is ESPN's count, so a game missing from both sources would not be noticed.
