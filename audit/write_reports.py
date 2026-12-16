"""Write the four audit reports from the private result files.  Aggregates only; no game-level rows.
Run: python3 audit/write_reports.py"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "audit")
from common import PRIV, ROOT

J = lambda n: json.load(open(PRIV / n))
BT, DEC, STR, AM, DG, DIST = J("backtest_results.json"), J("backtest_decomposition.json"), J("strict_results.json"), J("alpha_multi_results.json"), J("diagnosis_results.json"), J("distance_results.json")
FW, FD = J("forward/replay_results.json"), J("forward/forward_distance.json")
MA = pd.read_csv(PRIV / "match_audit_by_season.csv")
OUT = ROOT / "reports"
START = "1aa9d70cf115ba8ce3d0eebf67512882c3c0cd8d"


def wl(r):
    if not r or not r.get("bets"):
        return "—"
    return f"{r['wins']:,}–{r['losses']:,}" + (f"–{r['pushes']}" if r.get("pushes") else "")


def pc(r, k="pct", nd=1):
    return "—" if not r or not r.get("bets") or r.get(k) is None else f"{r[k]:.{nd}f}%"


def roi(r):
    return "—" if not r or not r.get("bets") else f"{r['roi']:+.1f}%"


def un(r):
    return "—" if not r or not r.get("bets") else f"{r['units']:+.1f}"


def ci(r, a="lo", b="hi"):
    return "—" if not r or not r.get("bets") else f"{r[a]:.1f} to {r[b]:.1f}"


def full(label, r):
    return f"| {label} | {r['bets']:,} | {wl(r)} | {pc(r)} | {ci(r)} | {un(r)} | {roi(r)} | {ci(r, 'roi_lo', 'roi_hi')} |"


HEAD = "| | Bets | W–L–P | Win rate | 95% range | Units | Return | 95% range |\n|---|---|---|---|---|---|---|---|"
SEASON = lambda s: f"{int(s) - 1}–{str(s)[2:]}"
FOOT = """
## Reproduce

All commands run from the audit worktree (`/home/user/BB_audit`, local branch `audit/spread-v1`, started from commit `%s`). They read existing local files only and make no network calls.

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
""" % START


# ============================================================================ 1. matching
def match_report():
    tot = MA[MA.season == "all"].iloc[0]
    rows = "\n".join(f"| {SEASON(r.season)} | {r.games:,} | {r.orig_matched:,} | {r.corrected_matched:,} | {r.newly_matched:,} | {r.removed} | {r.reused_games} | {r.line_changed} | {r.sign_flipped} | {100 * r.orig_matched / r.games:.1f}% | {100 * r.corrected_matched / r.games:.1f}% |"
                     for r in MA[MA.season != "all"].itertuples())
    d = DEC
    s26 = d["by_season"]["2026"]
    text = f"""# Spread matching audit

Audit of how historical closing spreads were attached to games (`src/build_spreads.py`), a corrected matcher, and what changed. Frozen folders, the original builder, the original table and every original report are untouched; the corrected work lives in new files.

## Summary

- The original matcher could hand one sportsbook record to two different games. It did so for **305 SBR records (612 games) and 257 CBBD records (516 games)**. In all, **716 games** carried a market line taken from a record that was also given to another game.
- Of those, **355 games had a line that belonged to a different game** and are removed. On the games both tables keep, only **8 lines changed, 4 of them with the wrong sign**.
- The larger effect ran the other way: the original matcher refused to match any game whose date-and-score pair appeared twice, so it **left out 4,440 games that have a valid line** (coverage {100 * tot.orig_matched / tot.games:.1f}% → {100 * tot.corrected_matched / tot.games:.1f}%). Because that rule depends on the final score, it removed a non-random slice of games.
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
{rows}
| **All** | {tot.games:,} | {tot.orig_matched:,} | {tot.corrected_matched:,} | {tot.newly_matched:,} | {tot.removed} | {tot.reused_games} | {tot.line_changed} | {tot.sign_flipped} | {100 * tot.orig_matched / tot.games:.1f}% | {100 * tot.corrected_matched / tot.games:.1f}% |

The reuse is concentrated in 2014–15 to 2017–18 (about 140 to 180 games a season), which are training seasons for every test fold, and in 2023–24 (60) and 2024–25 (24). Corrected matches by date: 57,423 on the exact date, 33 adjusted by a day (each with both teams and the score agreeing). Confidence: 57,450 high, 6 medium.

## Effect on scored predictions

Walk-forward test seasons 2018–19 to 2025–26, variant C, after the study's own eligibility rules.

| | Count | Record at signal 1.0+ |
|---|---|---|
| Eligible games, original table | {d['eligible_original']:,} | |
| Eligible games, corrected table | {d['eligible_corrected']:,} | |
| In both | {d['eligible_common']:,} | |
| Removed (line belonged to another game) | {d['eligible_removed']} | {d['qual_removed_games']} |
| Added (valid line, previously left out) | {d['eligible_added']:,} | {d['qual_added_games']} |
| In both, line changed | {d['common_line_changed']} | sign flipped: {d['common_line_sign_flipped']} |
| In both, qualifying before and after, same side | | {d['common_qual_both_same_side']} |
| In both, side switched | {d['common_qual_both_switched_side']} | |
| In both, qualified before, not after retraining | | {d['common_left_threshold']} |
| In both, qualifies only after retraining | | {d['common_entered_threshold']} |

Wrong lines on scored games were rare (36 eligible games in the test seasons). The retraining effect is larger: with the 4,440 recovered games in the training data, coefficients shrink, the signal's spread falls from 0.745 to 0.666 points, and about 2,000 games fall below the 1.0 threshold. The mean absolute change in signal on common games is {d['common_signal_abs_change_mean']:.3f} points (largest {d['common_signal_abs_change_max']:.2f}); original and corrected signals correlate at {d['common_signal_corr']:.3f}.

### Why the left-out games matter

A game was left out when another game on the same date had the same pair of final scores. Common score pairs are more likely to collide, so the excluded games are not a random sample: their closing-line error is smaller on average (mean absolute error 7.3 points against 8.9 for the rest) and the model is 208–219 on the ones that qualify. Excluding them made the training target look slightly more predictable than it is.

### 2025–26 on its own

No reused record, no removed game, no changed line. 408 games recovered. Qualifying predictions: added 21–36, left the threshold after retraining {s26['left']}, entered {s26['entered']}, unchanged {s26['kept']}. Original 471–484 (49.3%); corrected 393–405–5 (49.2%). The matching defect does not explain the season.

## Tests

`tests/test_build_spreads_v2.py`, 20 tests: the original defect (expected failure), identical scores on consecutive days, identical scores on the same day, unnamed ambiguous records quarantined, no reuse in a later pass, both adjacent dates resolved together, exact duplicates collapsed, conflicting duplicates quarantined, a midnight date shift needs team identity, missing identity falls to the legacy tier only when unique, score conflicts quarantined, home and away favourites and underdogs, reversed listing order, neutral sites, pick'em, wrong orientation, push arithmetic, source priority, and name learning. All pass.

## Limits and open items

- Team-name mapping is learned from the data, not from a hand-checked table. 9 SBR and 59 CBBD names stay unmapped; they belong to non-Division I teams or teams with no unambiguous game.
- 71 source records are quarantined rather than resolved. They are listed privately with reasons.
- SBR covers 2014–15 to 2020–21 only; later seasons rest on CBBD alone, so the cross-source disagreement filter cannot operate there.
- The totals dataset is attached by a different function (`build_dataset.attach_by_score`), which drops both games when a date-and-score pair repeats. It cannot reuse a record, but it has the same score-dependent exclusion. It was not audited here and the frozen totals model was not touched.
- Changed files for this part: new `src/spread_sources.py`, `src/build_spreads_v2.py`, `tests/test_build_spreads_v2.py`, `audit/common.py`, `audit/reproduce_original.py`, `audit/match_audit.py`. `src/build_spreads.py` and the stored table are unchanged (hashes in the private start manifest).
{FOOT}"""
    (OUT / "SPREAD_MATCH_AUDIT.md").write_text(text)


# ============================================================================ 2. backtest
def backtest_report():
    o, c, og, om = BT["orig"], BT["corr"], BT["corr_origgames"], BT["corr_origmodel"]
    pub = {"0.5": "18,350 bets, 9,616–8,734, 52.4%", "1.0": "6,689 bets, 3,621–3,068, 54.1%, +3.3%", "1.5": "1,817 bets, 1,006–811, 55.4%, +5.7%"}
    nine = []
    for v, name in (("A", "A: 33 factors, home side"), ("B", "B: 33 factors, favourite"), ("C", "C: 24 signed inputs, home side")):
        for cut in ("0.5", "1.0", "1.5"):
            a, b = o[v]["cuts"][cut], c[v]["cuts"][cut]
            nine.append(f"| {name} | {cut}+ | {wl(a)} | {pc(a)} | {roi(a)} | {wl(b)} | {pc(b)} | {ci(b)} | {un(b)} | {roi(b)} | {ci(b, 'roi_lo', 'roi_hi')} |")
    seasons = []
    for cut in ("0.5", "1.0", "1.5"):
        seasons.append(f"\n### Signal of {cut}+ points\n\n| Season | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range | Avg signal | Avg cover margin |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
        for s in sorted(c["C"]["seasons"][cut]):
            a, b = o["C"]["seasons"][cut][s], c["C"]["seasons"][cut][s]
            seasons.append(f"| {SEASON(s)} | {wl(a)} | {pc(a)} | {roi(a)} | {wl(b)} | {pc(b)} | {ci(b)} | {un(b)} | {roi(b)} | {ci(b, 'roi_lo', 'roi_hi')} | {b.get('abs_signal', 0):.2f} | {b.get('cover_margin', 0):+.2f} |")
        a, b = o["C"]["cuts"][cut], c["C"]["cuts"][cut]
        seasons.append(f"| **All eight** | {wl(a)} | {pc(a)} | {roi(a)} | {wl(b)} | {pc(b)} | {ci(b)} | {un(b)} | {roi(b)} | {ci(b, 'roi_lo', 'roi_hi')} | {b['abs_signal']:.2f} | {b['cover_margin']:+.2f} |")
    bands = "\n".join(f"| {k.replace('-99', '+').replace('1.5+', '1.5 and up')} | {wl(o['C']['bands'][k])} | {pc(o['C']['bands'][k])} | {roi(o['C']['bands'][k])} | {wl(c['C']['bands'][k])} | {pc(c['C']['bands'][k])} | {ci(c['C']['bands'][k])} | {roi(c['C']['bands'][k])} | {ci(c['C']['bands'][k], 'roi_lo', 'roi_hi')} |" for k in c["C"]["bands"])
    steps = "\n".join(full(lab, x["C"]["cuts"]["1.0"]) for lab, x in (
        ("Original table, original training (published)", o), ("Corrected lines, original set of games, retrained", og),
        ("Corrected table, models trained on the original table", om), ("Corrected table, retrained (the corrected result)", c)))
    st = lambda k: STR[k]["C"]["1.0"]
    strict = "\n".join(full(lab, st(k)) for lab, k in (
        ("Original table, constants from all seasons (as published)", "orig_rebuild"), ("Original table, strict, K=4", "orig_strict_K4"),
        ("Corrected table, constants from all seasons", "corr_rebuild"), ("Corrected table, strict, K=2", "corr_strict_K2"),
        ("**Corrected table, strict, K=4**", "corr_strict_K4"), ("Corrected table, strict, K=8", "corr_strict_K8")))
    ss = STR["corr_strict_K4"]["C_seasons"]
    strict_seasons = " · ".join(f"{SEASON(s)} {ss[s]['wins']}–{ss[s]['losses']}" for s in sorted(ss))
    al = AM["alpha_corr"]
    arows = "\n".join(f"| {k}{' (inherited)' if k.startswith('2154') else ''} | {v['sd']:.2f} | {wl(v['1.0'])} | {pc(v['1.0'])} | {roi(v['1.0'])} | {wl(v['top_share'])} | {pc(v['top_share'])} | {roi(v['top_share'])} |" for k, v in al["grid"].items())
    chosen = ", ".join(f"{SEASON(s)}: {float(a):,.0f}" for s, a in al["nested"]["chosen"].items())
    mo, mc = AM["multi_orig"], AM["multi_corr"]
    mrows = "\n".join(f"| {k[0]} at {k[1:]}+ | {mo['combos'][k]['roi']:+.1f}% | {mo['combos'][k]['p_single']:.3f} | {mo['combos'][k]['p_family']:.3f} | {mc['combos'][k]['bets']:,} | {mc['combos'][k]['roi']:+.1f}% | {mc['combos'][k]['se']:.1f} | {mc['combos'][k]['p_single']:.3f} | {mc['combos'][k]['p_family']:.3f} |" for k in mc["combos"])
    g = DIST["groups"]
    drow = lambda name, lab: (lambda t: f"| {name} | {lab} | {t['n']:,} | {wl(t['open'])} | {pc(t['open'])} | {roi(t['open'])} | {wl(t['close'])} | {pc(t['close'])} | {roi(t['close'])} | {t['mean_clv']:+.2f} | {100 * t['moved_toward']:.0f}% / {100 * t['moved_away']:.0f}% |")(g[name][lab])
    drows = "\n".join(drow(n, l) for n in g for l in ("1.0+", "1.5+", "0.5-1.0") if l in g[n])
    allg = g["all with an opener"]
    bm = "\n".join(f"| {k} | {wl(v)} | {pc(v)} | {roi(v)} |" for k, v in allg["by_move"].items())
    cc = c["C"]["cuts"]["1.0"]
    text = f"""# Spread backtest, corrected

The full walk-forward backtest of the frozen spread model's research, rerun on corrected closing spreads, with the additional validation asked for: exact reproduction first, a strict walk-forward, an audit of the inherited ridge penalty, uncertainty after the nine combinations that were tried, and the signal at the opening line. The frozen model, its coefficients and its threshold are not changed, and nothing here was tuned on results.

## Summary

- **The original backtest reproduces exactly** from the stored inputs: every published count matches to the game.
- **Corrected headline (variant C, signal of 1.0+): {wl(cc)}, {pc(cc)} (95% range {ci(cc)}), {un(cc)} units, {roi(cc)} at −110 (95% range {ci(cc, 'roi_lo', 'roi_hi')})**, against the published 3,621–3,068–54, 54.1%, +3.3%. Win rate and return barely move; the number of qualifying games falls by 18% because the corrected training data yields a smaller signal.
- A **strict walk-forward**, where league averages, centring constants and standardisation use only earlier seasons, gives {wl(st('corr_strict_K4'))}, {pc(st('corr_strict_K4'))}, {roi(st('corr_strict_K4'))}. The look-ahead in those constants was real in the code but worth nothing in the results.
- The **inherited ridge penalty** did not create the result: the top-ranked share of games wins 53.2% to 54.2% at every penalty across four orders of magnitude, and a penalty chosen from earlier seasons only gives {pc(al['nested']['1.0'])}.
- **After allowing for the nine combinations**, the chance of a best result this strong with no real edge is about {mc['combos']['C1.0']['p_family']:.2f} on corrected data (it was {mo['combos']['C1.0']['p_family']:.2f} on the original data). The selection-adjusted lower bound on the return is {mc['C1.0_family_lower_roi']:+.1f}%: the evidence for a positive return is suggestive, not established.
- **The signal is worth more at the opening line than at the close.** Where an opener exists, the same games win {pc(allg['1.0+']['open'])} at the opener against {pc(allg['1.0+']['close'])} at the close, and the line moves toward the model's side by {allg['1.0+']['mean_clv']:.2f} points on average.
- 2025–26 remains a losing season after every correction: {wl(c['C']['seasons']['1.0']['2026'])}, {pc(c['C']['seasons']['1.0']['2026'])}.

## 1. Reproduction before any change

`audit/reproduce_original.py` reruns the original builder (identical to the stored table: 65,396 rows, 53,371 with a spread) and the original study code unchanged.

| | Published | Reproduced |
|---|---|---|
| C, 0.5+ | {pub['0.5']} | {wl(o['C']['cuts']['0.5'])}, {pc(o['C']['cuts']['0.5'])} |
| C, 1.0+ | {pub['1.0']} | {wl(o['C']['cuts']['1.0'])}, {pc(o['C']['cuts']['1.0'])}, {roi(o['C']['cuts']['1.0'])} |
| C, 1.5+ | {pub['1.5']} | {wl(o['C']['cuts']['1.5'])}, {pc(o['C']['cuts']['1.5'])}, {roi(o['C']['cuts']['1.5'])} |
| C, 1.0+, 2025–26 | 471–484, 49.3%, −5.8% | {wl(o['C']['seasons']['1.0']['2026'])}, {pc(o['C']['seasons']['1.0']['2026'])}, {roi(o['C']['seasons']['1.0']['2026'])} |

The published "bets" counts exclude pushes. Throughout this report the win rate excludes pushes and the return counts every stake, pushes included, at −110. Ranges are 95% bootstrap intervals that resample whole dates.

## 2. All nine combinations

Same 24 signed inputs (or 33 frozen factors), definitions, shrinkage, centring, stored penalty, eligibility rules and target as the original study. Test seasons 2018–19 to 2025–26; training from 2015–16.

| Rule | Signal | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Units | Return | 95% range |
|---|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(nine)}

Eligible games: {o['C']['eligible']:,} original, {c['C']['eligible']:,} corrected. Variants A and B are at or below break-even before and after. Only variant C shows anything.

## 3. Variant C by season
{chr(10).join(seasons)}

Seven of eight corrected seasons are above 52.4% at 1.0+; none of the seven is individually distinguishable from break-even (every season's range includes 52.4%).

## 4. Signal bands that do not overlap

| Band | Original W–L–P | Win rate | Return | Corrected W–L–P | Win rate | 95% range | Return | 95% range |
|---|---|---|---|---|---|---|---|---|
{bands}

The return rises with signal size in both tables, which is what a real signal should do, but the 0.5–1.0 band is a loser at −110 and the 1.5+ band is small.

## 5. What each correction did (variant C, 1.0+)

{HEAD}
{steps}

- **Corrected lines on the same games** (row 2): almost nothing, because only 36 eligible games had another game's line.
- **Wider coverage with the old models** (row 3): the recovered games drag the rate down. They are 208–219 at 1.0+.
- **Retraining on corrected data** (row 4): signals shrink, about 2,000 marginal games drop out, and the rate returns to 54.0%.
- Side switches among games that qualify both ways: 0. Games that left the threshold: {DEC['common_left_threshold']}. Games that entered: {DEC['common_entered_threshold']}.

## 6. Look-ahead audit

| Item | Finding |
|---|---|
| Ridge fit and standardisation | Earlier seasons only in every fold. Clean. |
| Season-to-date team rates | Built from games strictly before each game's date. Clean. |
| Tempo ratings | Snapshot dated strictly before the game day. Clean. |
| Returning minutes, new coach | Fixed before the season. Clean by construction; the source files were not re-derived here. |
| League means used for shrinkage and for centring the matchup terms | **Computed from all seasons, including the test season and later.** Tested below: no effect. |
| Ridge penalty | **Inherited from the totals model, which chose it using every season.** Tested below: not material. |
| Shrinkage weight (4 games) and early-season constant | Fixed constants carried over from the totals research, which had seen these seasons. Sensitivity below. |
| Choice of variant C and the 1.0 threshold | **Made after seeing all nine results, 2025–26 included.** Addressed in section 9. |
| Eligibility filters | Use the two market sources and Torvik's pre-game line only, never the result. Clean. |
| The frozen model itself | Trained on every season through 2025–26, so it has no clean historical test. Only the forward record tests it. |

## 7. Strict walk-forward

For each test season, the league averages used for shrinkage, the centring constants and the standardisation are rebuilt from earlier seasons only, and every team rate is recomputed from raw box scores with those averages (`audit/strict.py`). A rebuild with the frozen constants reproduces the standard run to 1e-6, so differences below come from the constants alone.

{HEAD}
{strict}

Strict, corrected, by season: {strict_seasons}.

The shrinkage weight is a fixed number, not something estimated from data, so "using only earlier information" means showing the result does not depend on it: 2, 4 and 8 pseudo-games give 54.0%, 54.0% and 54.3%. Variants A and B stay at or below break-even under the strict rules. (Their strict rebuild centres tempo on a slightly different set of same-day games, which moves their counts by under 1%; variant C is exact.)

## 8. The inherited ridge penalty

The penalty (2,154) came from the totals model. It was not tuned on spread results, so the risk is indirect. Two checks on corrected data:

| Penalty | Signal spread | W–L–P at 1.0+ | Win rate | Return | W–L–P, same share of games | Win rate | Return |
|---|---|---|---|---|---|---|---|
{arows}

A fixed 1.0-point threshold means different things at different penalties (a heavier penalty shrinks the signal, so fewer games qualify), so the right-hand columns hold the share of games constant at the 13% that qualify under the inherited value. On that fair comparison the win rate sits between 53.2% and 54.2% everywhere. The inherited value is neither the best nor an outlier.

Nested choice: for each test season the penalty that minimises leave-one-season-out error on earlier seasons was used ({chosen}). Result at 1.0+: {wl(al['nested']['1.0'])}, {pc(al['nested']['1.0'])}, {roi(al['nested']['1.0'])} (95% range {ci(al['nested']['1.0'], 'roi_lo', 'roi_hi')}). The nested procedure prefers roughly twice the inherited penalty in seven of eight folds, which trims the signal further and leaves fewer qualifying games. **The inherited penalty adds no measurable selection bias; the fixed threshold's dependence on it is the weaker point.**

## 9. Uncertainty after nine combinations

Three rules by three thresholds were tried and the best-looking one was frozen. The bootstrap below resamples whole dates for all nine at once, which keeps their dependence, and asks how often the best of nine would look this good if none had an edge.

| Combination | Original return | One-test p | Best-of-nine p | Corrected bets | Corrected return | Std. error | One-test p | Best-of-nine p |
|---|---|---|---|---|---|---|---|---|
{mrows}

- Corrected C at 1.0+: one-test p = {mc['combos']['C1.0']['p_single']:.3f}; **allowing for nine tries, p = {mc['combos']['C1.0']['p_family']:.3f}**. On the original data the same figures were {mo['combos']['C1.0']['p_single']:.3f} and {mo['combos']['C1.0']['p_family']:.3f}, so the matching defect made the evidence look stronger than it is.
- Lower bound on the return of C at 1.0+: {mc['C1.0_single_lower_roi']:+.1f}% as a single test (one-sided 95%), **{mc['C1.0_family_lower_roi']:+.1f}% after allowing for selection**.
- Winner's curse: in resamples the best-of-nine return overstates that combination's own long-run return by about {mc['winners_curse_pts']:.1f} points on average, mostly because the small 1.5+ cells swing widely.
- This covers the nine combinations only. Choices made earlier in the research (the factor list, the shrinkage weight, dropping the first season) are not counted and would widen the uncertainty further.

## 10. Distance from the closing line (historical)

Variant C's signal does not use the line, so the same games can be graded at an earlier number. Openers exist for 2018–19 to 2020–21 (SBR), part of 2024–25 and 2025–26 (CBBD providers); nothing for 2021–22 to 2023–24. CLV here is points the line moved toward the model's side between open and close.

| Seasons | Signal | Games | At the opener | Win rate | Return | At the close | Win rate | Return | Avg CLV | Moved toward / away |
|---|---|---|---|---|---|---|---|---|---|---|
{drows}

- For each point of signal the closing line moves {allg['slopes']['move_on_signal'][0]:.2f} points (± {allg['slopes']['move_on_signal'][1]:.2f}) toward the model. The market is absorbing the same information between open and close.
- The signal's slope against the opener's error is {allg['slopes']['open_err_on_signal'][0]:.2f} (± {allg['slopes']['open_err_on_signal'][1]:.2f}); against the close it is {allg['slopes']['close_err_on_signal'][0]:.2f} (± {allg['slopes']['close_err_on_signal'][1]:.2f}). About 40% of the signal's value is gone by the close.
- By how the line moved (1.0+ games with an opener, graded at the close):

| Line movement | W–L–P | Win rate | Return |
|---|---|---|---|
{bm}

When the market moved a full point toward the model, nothing was left at the close. The profitable cells are the ones where the line did not move or moved slightly away. In 2025–26 the line moved toward the model more than in any earlier period (+0.67 points, 65% of games) and the model lost even at the opener (400–394).

## Limits

- Flat −110 pricing. Real FanDuel prices on the forward leans so far average close to that (break-even between 52.3% and 52.8% depending on the record), but individual prices range from about −122 to +100.
- Closing lines for 2023–24 and 2024–25 come from one provider whose stored spreads are never whole numbers; in 2025–26 two providers are averaged, so 43% of "closes" sit on a quarter point. Compared with a second provider on the same games the half-point differences run both ways about equally, so this adds noise rather than bias, but it cannot be fully checked from local data. Grading 2025–26 against each provider alone gives 345–349–20 and 313–326.
- No opener for three of the eight seasons.
- Eight seasons is eight draws. Season-level ranges all include break-even.
- Changed files for this part: new `audit/core.py`, `audit/backtest.py`, `audit/strict.py`, `audit/alpha_multi.py`, `audit/distance.py`. Original study code and reports are unchanged.
{FOOT}"""
    (OUT / "SPREAD_BACKTEST_CORRECTED.md").write_text(text)


# ============================================================================ 3. forward
def forward_report():
    cards = {(c["record"], c["line"]): c for c in FW["scorecards"]}
    hub = {(c["record"], c["line"]): c for c in FW["scorecards_hub_matching"]}
    names = {"original": "Original (earliest prediction)", "gameday": "Game day (latest prediction on game day)", "first_gameday": "First game-day prediction, previous-day ratings"}
    lines = {"first": "first FanDuel spread after the prediction", "last": "last FanDuel spread before tip"}

    def row(c):
        r = f"{c['wins']}–{c['losses']}" + (f"–{c['pushes']}" if c["pushes"] else "")
        return (f"| {names[c['record']]} | {lines[c['line']]} | {c['predictions']} | {c['qualifying']} | {c['lines_available']} | {c['lines_missing']} | {c['prices_missing']} | "
                f"{c['settled']} | {c['pending']} | {r} | {c['win_pct']}% | {c['win_pct_ci'][0]} to {c['win_pct_ci'][1]} | {c['units']:+.2f} | {c['roi_pct']:+.1f}% | {c['roi_ci'][0]} to {c['roi_ci'][1]} | {c['coverage_pct']}% |")
    table = "\n".join(row(cards[k]) for k in (("original", "first"), ("original", "last"), ("gameday", "first"), ("gameday", "last")))
    t4 = "\n".join(row(cards[k]) for k in (("first_gameday", "first"), ("first_gameday", "last")))
    clv = "\n".join(f"| {names[r]} | {cards[(r, 'first')]['clv_n']} | {cards[(r, 'first')]['clv_mean']:+.2f} | {cards[(r, 'first')]['beat_close_pct']}% | {cards[(r, 'first')]['matched_close_pct']}% | {cards[(r, 'first')]['lost_to_close_pct']}% |" for r in ("original", "gameday"))
    reg, w = FW["regression"], FW["window_test"]
    w7 = {(a, b): (s, x, y, u) for a, b, s, x, y, u in w["7"]["rebuilt_from_scratch"]}
    fd = "\n".join(f"| {('last seen before tip' if h == '0' else h + ' hours before tip')} | " + " | ".join(
        f"{FD[r][h]['n']} | {FD[r][h]['wins']}–{FD[r][h]['losses']} | {FD[r][h]['units']:+.2f} | {FD[r][h]['mean_points_vs_close'] if FD[r][h]['mean_points_vs_close'] is not None else '—'}" for r in ("original", "gameday")) + " |" for h in ("24", "12", "6", "3", "1", "0"))
    text = f"""# Spread forward testing: which prediction counts, and how it is graded

Review and repair of the forward test of the frozen spread model. The frozen model, its signal, sides and 1.0 threshold are read as logged and not changed. The repaired code is in the audit worktree and has **not** been deployed: the live hub still runs the old logic.

All figures are prospective (logged before tip) and cover predictions logged from December 9, 2026 and games through the evening of December 15, evaluated at {FW['as_of']}. The sample is a week old and far too small to judge the model.

## Summary

- The hub showed the **latest** prediction on the slate while the track record graded the **earliest**. A game could show no lean on the slate and still be counted as a lean in the record, or the reverse. Between December 9 and 15 this happened in **11 of 228 games**.
- The two are now separate, named records built by one shared function: **Original** (earliest eligible prediction, never replaced) and **Game day** (latest eligible prediction logged on the game's Eastern date, locked at tip). They are scored separately and never added together.
- The live track record **loses results as quotes age out of the hub's 7-day window**. As of this audit it is already missing 4 graded leans from December 9, and 5 more leans are graded at the wrong first line because their real first quote has left the window. A **permanent settlement ledger** fixes this; a test rebuilds it with 7, 3 and 1 days of quotes and gets identical results every time.
- **16 of 276 games in the odds feed never match a schedule game** because of spellings such as "uconn" and "ole miss". Every game-day lean with no line but one came from this. An alias table recovers 15 of the 16.
- Prices: grading uses the actual FanDuel price on the backed side. The old silent fall-back to −110 is removed; a lean with no usable price is counted and reported, not graded. No lean in this week lacked a price.
- Record so far (aliases on, full archive): original at the first line **{cards[('original', 'first')]['wins']}–{cards[('original', 'first')]['losses']}** ({cards[('original', 'first')]['units']:+.2f} units), original at the last line **{cards[('original', 'last')]['wins']}–{cards[('original', 'last')]['losses']}** ({cards[('original', 'last')]['units']:+.2f}), game day at the first line **{cards[('gameday', 'first')]['wins']}–{cards[('gameday', 'first')]['losses']}** ({cards[('gameday', 'first')]['units']:+.2f}), game day at the last line **{cards[('gameday', 'last')]['wins']}–{cards[('gameday', 'last')]['losses']}** ({cards[('gameday', 'last')]['units']:+.2f}). Every range comfortably includes a losing record.

## The two records

`src/spread_forward.py`, function `select()`. One function feeds the slate, the results page and the ledger, so they cannot disagree.

A logged row is **eligible** when it is a prospective row of the frozen spread model with a readable log time, a readable tip time, a readable signal, a log time strictly before tip, and a logged side that agrees with its logged signal. Reconstructions and rows logged at or after tip never count. A row whose time cannot be verified is quarantined with a reason.

| Record | Which eligible row | Changes afterwards? |
|---|---|---|
| **Original** | The earliest | Never. Passes are kept too. |
| **Game day** | The latest one logged on the game's Eastern calendar date, as of the time of evaluation | Updates through the day, locked at tip. No game-day row means the game is not in this record. |
| Preview | The latest one, for a game on a future date | Shown on the slate, counted in neither record. |

The row is selected first; the threshold (exactly 1.0, on the logged value, no rounding) is applied to the selected row afterwards. One game counts once per record. If a game's tip moves, the latest logged tip is used; a game moved to another date gets a new id in the schedule and is a new game.

### Regression check, December 9–15

| | Expected | Got |
|---|---|---|
| Unique prospective games | 228 | 228 |
| Original qualifying (before sportsbook filters) | 55 | 55 |
| Latest qualifying | 62 | 62 |
| Qualification changes | 11 | 11 (9 became a lean, 2 stopped being one, 0 switched sides) |
| Clemson at South Carolina, original | −1.158, qualifies | {reg['clemson_south_carolina']['original']}, qualifies |
| Clemson at South Carolina, latest | −0.974, pass | {reg['clemson_south_carolina']['latest']}, pass |

Quarantined rows: {FW['quarantined']} (tip time missing). Games with a game-day prediction: {FW['with_gameday']} of {FW['games']}; future previews: {FW['previews']}.

## Grading

For each record, each lean is graded twice, at real FanDuel prices, one unit each:

- **First line:** the first valid FanDuel spread seen at or after the prediction's log time and before tip.
- **Last line:** the last valid FanDuel spread seen after the prediction's log time and before tip.

Details that changed:

- **True poll times.** The hub compresses quotes into runs with a first and last time. Grading now reads the raw private archive, where every two-minute poll is its own row, so the quote time is the real time it was seen.
- **No assumed price.** A missing or impossible price on the backed side excludes the lean from grading and adds one to "No price".
- **Valid line:** a number, in half-point steps, within 60 points.
- **Flags, not exclusions:** a last quote seen 30 or more minutes before tip is flagged as a stale close; a quote whose own book timestamp is 30 or more minutes older than our poll is flagged. This week: none of either.
- **Closing-line value:** the backed team's first number minus its last number, so positive means the first line was the better one.

## The four scorecards

| Record | Graded at | Predictions | Leans | With a line | No line | No price | Settled | Pending | W–L | Win rate | 95% range | Units | Return | 95% range | Line coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
{table}

The original record's coverage is lower only because it includes games on future dates that FanDuel has not posted yet. Win-rate ranges are Wilson intervals; return ranges resample the six playing dates and are very wide.

| Record | Leans with both lines | Avg CLV (points) | Beat the close | Matched | Lost to the close |
|---|---|---|---|---|---|
{clv}

The line has moved toward the model's side on balance, as it does in the backtest, and both records do better at the first line than at the last. That pattern is the main thing worth watching as the sample grows.

## First game-day prediction from the previous day's ratings

This is the forward record closest to the backtest, which scores each game once from data through the day before. It takes the first eligible prediction logged on the game's Eastern date whose ratings snapshot is the previous day and is listed in `data/forward/ratings_sources.csv` as a saved morning copy.

| Record | Graded at | Predictions | Leans | With a line | No line | No price | Settled | Pending | W–L | Win rate | 95% range | Units | Return | 95% range | Line coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
{t4}

So far it is identical to the game-day record, because the log runs once each morning and the single evening run added one row. The two will separate if a later same-day run is added. Of {FW['games']} games, {FW['with_first_gameday']} have such a prediction.

## The settlement ledger

Private file `data/raw/leans/spread_v1_ledger.csv` (the audit's replayed copy is `data/raw/audit/forward/spread_v1_ledger_replay.csv`). One row per game per record, passes included, holding the selected prediction (log time, ratings snapshot, signal, side), both observed quotes (time seen, line, price, flags), the final score, both results and units, CLV, and when the row was locked and settled.

- The original prediction and its first quote are fixed the moment they are first written.
- At tip the row is **locked**: prediction, quotes and prices are frozen from the archive as it stood and never recomputed.
- When the final score arrives the row is **settled** and never touched again.

Verification: the ledger was built from the full archive, then updated again with only the newest 7, 3 and 1 daily files. All six scorecards were unchanged each time. Rebuilding from scratch with only 7 days (what the live hub effectively does) gives original first-line {w7[('original', 'first')][1]}–{w7[('original', 'first')][2]} in {w7[('original', 'first')][0]} leans against the ledger's {cards[('original', 'first')]['wins']}–{cards[('original', 'first')]['losses']} in {cards[('original', 'first')]['settled']}; with 3 days it keeps 3 leans. Unit tests cover the same property (`Ledger.test_results_survive_a_shorter_quote_window_and_rebuilds`).

## Does the signal hold at different distances from the close?

Each settled lean graded at the FanDuel spread that stood a given number of hours before tip (only where the prediction already existed and a quote was seen within 3 hours of that mark). The last column of each group is the average number of points better than the closing number.

| Line taken | Original: leans | W–L | Units | Points better than close | Game day: leans | W–L | Units | Points better than close |
|---|---|---|---|---|---|---|---|---|
{fd}

Earlier lines were better numbers by a quarter to a third of a point, a full point a day out, and the record is weakest at the last line. With 45 to 51 leans none of this is evidence yet; it is here so the same table can be read again in January. The historical version of this question, with thousands of games, is in `SPREAD_BACKTEST_CORRECTED.md`, section 10.

## Hub changes (in the worktree only)

- **Slate.** The spread cell shows the game-day prediction with "game day, updating" or "game day, locked" and its log time; for a future game it shows a preview; the original prediction is listed underneath whenever it differs, with "became a lean", "no longer a lean" or "switched sides".
- **Results.** A three-way switch (Original, Game day, First game-day). Each view has its own two scorecards with predictions, leans, with a line, no line, no price, settled, pending, record, win rate with range, units and return, then CLV, then that record's leans with log time, both lines, prices and results.
- The exporter builds both from `spread_forward.select()` and writes the ledger from the whole archive, not the 7-day page window.

Tested: 30 unit tests in `tests/test_spread_forward.py`; the modified exporter run end to end on an isolated copy of the private data (855 ledger rows, 579 settled); the page loaded in a headless browser with that bundle, both tabs rendered, the record switch clicked, no script errors. The existing totals, parlay and rankings sections rendered as before and the full suite passes.

**Not tested:** phone-width layout; the page inside the published Artifact; a bundle written by the old exporter loaded into the new page beyond the code path that handles it; behaviour across a real tip (locking was tested with fixtures and by replay, not live).

## Remaining discrepancies and open items

- **Not deployed.** Until it is, the live hub's spread record keeps dropping results older than seven days and mislabels some first lines. On deployment the replayed ledger should be copied into place first so the December 9 results are kept.
- Live hub at 04:48 UTC December 16 showed 21–16 (first line) and 19–18 (last line) from 37 settled. The replay with the hub's own name matching gives {hub[('original', 'first')]['wins']}–{hub[('original', 'first')]['losses']} and {hub[('original', 'last')]['wins']}–{hub[('original', 'last')]['losses']} from {hub[('original', 'first')]['settled']}: the same games plus the four the window dropped, with five first lines corrected, and games that finished later. With aliases it is {cards[('original', 'first')]['wins']}–{cards[('original', 'first')]['losses']} and {cards[('original', 'last')]['wins']}–{cards[('original', 'last')]['losses']} from {cards[('original', 'first')]['settled']}.
- One feed game still has no schedule match after aliases, and one game-day lean has no FanDuel spread.
- The quote archive starts at 17:47 UTC on December 9. Nothing earlier can be graded.
- The collector stops when its host session ends, so some closes are older than they should be. None crossed the 30-minute flag this week, but it will happen.
- The alias table is hand-written from this week's misses and will need additions as new spellings appear; unmatched feed games should be printed by the exporter so they are noticed.
- Changed files for this part: new `src/spread_forward.py`, `tests/test_spread_forward.py`, `audit/forward_replay.py`, `audit/forward_distance.py`; modified in the worktree only: `src/export_hub.py`, `reports/cbb_hub/index.html`. `src/track_record.py` is unchanged (its old `spread_leans` is no longer called). The append-only prediction log was read, never written.
{FOOT}"""
    (OUT / "SPREAD_FORWARD_TIMING.md").write_text(text)


# ============================================================================ 4. diagnosis
def diagnosis_report():
    R = DG
    b, A, B, C, D, E = R["baseline"], R["A"], R["B"], R["C"], R["D"], R["E"]
    def tab(dim, order=None, names=None):
        t = C[dim]["table"]
        keys = order or sorted(t)
        out = ["| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |", "|---|---|---|---|---|---|---|"]
        for k in keys:
            if k not in t:
                continue
            v = t[k]
            out.append(f"| {(names or {}).get(k, k)} | {wl(v['prior'])} | {pc(v['prior'])} | {100 * v['share_prior']:.0f}% | {wl(v['last'])} | {pc(v['last'])} | {100 * v['share_last']:.0f}% |")
        out.append(f"\nMix effect {C[dim]['composition_pts']:+.1f} points; within-group effect {C[dim]['within_pts']:+.1f} points.")
        return "\n".join(out)
    brow = "\n".join(f"| {SEASON(s)} | {v['n']:,} | {v['slope']:.2f} ± {v['slope_se']:.2f} | {v['corr']:.3f} | {v['mae_close']:.3f} | {v['mae_adj']:.3f} | {100 * v['share_q']:.0f}% | {v['mean_cover_margin_q']:+.2f} | {v['narrow_3'][0]}–{v['narrow_3'][1]} | {v['wide_10'][0]}–{v['wide_10'][1]} | {v['ot'][0]}–{v['ot'][1]} |"
                     for s, v in B.items() if s != "prior7")
    fam = "\n".join(f"| {k} | " + " | ".join(f"{v[s]['slope']:+.1f}" for s in sorted(v)) + " |" for k, v in D["families"].items() if k != "roster")
    drop = "\n".join(f"| {('nothing (full model)' if k == 'none' else k)} | {wl(v['top_share_prior7'])} | {pc(v['top_share_prior7'])} | {wl(v['top_share_2026'])} | {pc(v['top_share_2026'])} |" for k, v in D["drop_one_family"].items())
    only = "\n".join(f"| {k} only | {wl(v['top_share_prior7'])} | {pc(v['top_share_prior7'])} | {wl(v['top_share_2026'])} | {pc(v['top_share_2026'])} |" for k, v in D["only_one_family"].items())
    flips = [k for k, v in D["factors"].items() if not v["same_sign_as_beta_2026"] and abs(v["beta"]) >= 0.1]
    frow = "\n".join(f"| {k} | {v['beta']:+.2f} | {v['uni_slope_prior']:+.2f} ± {v['uni_slope_prior_se']:.2f} | {v['prior_season_min']:+.2f} to {v['prior_season_max']:+.2f} | {v['uni_slope_2026']:+.2f} ± {v['uni_slope_2026_se']:.2f} | {'yes' if v['same_sign_as_beta_2026'] else '**no**'} | {v['feature_sd_ratio']:.2f} |"
                     for k, v in sorted(D["factors"].items(), key=lambda kv: -abs(kv[1]["beta"])))
    nine = "\n".join(f"| {k[0]} at {k[1:]}+ | {wl(v['prior7'])} | {pc(v['prior7'])} | {wl(v['2026'])} | {pc(v['2026'])} |" for k, v in E["nine"].items())
    cont = " · ".join(f"{SEASON(s)} {100 * v['mean_ret_min']:.0f}%" for s, v in C["continuity_by_season"].items())
    g26, gall = DIST["groups"]["2026 (CBBD provider opener)"], DIST["groups"]["2019-2021 (SBR opener)"]
    p7, l26 = b["prior7"], b["2026"]
    drop_pts = p7["pct"] - l26["pct"]
    text = f"""# Why 2025–26 lost: a diagnosis

The published backtest won 54.9% over seven seasons and 49.3% in 2025–26. This report asks why, on the corrected data and corrected walk-forward (variant C, signal of 1.0+). It is a diagnosis only: nothing here selects, changes or tunes a model, and the subgroup cuts below must not be used to build rules.

Corrected baseline: prior seven seasons **{wl(p7)}, {pc(p7)}, {roi(p7)}**; 2025–26 **{wl(l26)}, {pc(l26)}, {roi(l26)}**. The decline to explain is **{drop_pts:.1f} points**.

## Ranked explanations

| Rank | Explanation | Evidence | Share of the {drop_pts:.1f}-point decline |
|---|---|---|---|
| 1 | **The earlier seasons overstated the true edge and 2025–26 was also unlucky.** | Pooled over eight seasons the rate is 54.0%. From that level, the chance that the worst of eight seasons is as low as 49.2% is {E['p_worst_of_8_at_or_below']:.2f}; season-to-season differences are not statistically distinguishable (p = {E['season_heterogeneity_p']:.2f}). After allowing for nine combinations the whole backtest is borderline (p ≈ 0.06). | Not separable from the rows below; plausibly most of it |
| 2 | **The market priced this information by the close, more than before.** | The closing line moved toward the model's side by 0.67 points in 2025–26 (65% of leans) against 0.47 in 2018–21. Where it moved a full point toward the model, the model went 165–185. Signal slope against the close fell to {B['2026']['slope']:.2f} ± {B['2026']['slope_se']:.2f} from {B['prior7']['slope']:.2f} ± {B['prior7']['slope_se']:.2f}. | Unquantified; consistent with most of the within-group loss |
| 3 | **Favourites had a poor year against the spread and the model backs favourites 71% of the time.** | Market-wide, favourites covered 48.1% (47.2% from January), the lowest of eight seasons; the prior average was about 50%. | About 0.9 points |
| 4 | **The matchup interaction terms pointed the wrong way.** | Their combined slope was −2.0 ± 0.7 in 2025–26 after being positive in six of seven earlier seasons. Without them the same share of games goes 383–365 (51.2%) instead of 393–405 (49.2%). | About 1 to 2 points |
| 5 | **Overtime games.** | 9–33 in overtime, against a usual 41% (overtime compresses margins and hurts favourites). Overlaps with row 3. | About 1 point |
| 6 | Newly covered games | The recovered games went 21–36 at 1.0+. Without them 2025–26 is 372–369 (50.2%). These are valid games, so this is a correction, not an excuse. | 1.0 point of the level; none of the published decline |
| 7 | Matching errors | No reused record, removed game or changed line in 2025–26. | 0 |
| 8 | Bad closing lines in 2025–26 | Graded against each provider alone: 345–349–20 and 313–326. A half point in the model's favour on every game would still give 51.2%. | 0 |

Rows 3 to 5 overlap and together account for roughly 2 to 3 of the {drop_pts:.1f} points. **About half of the decline has no specific explanation** beyond rows 1 and 2, which cannot be told apart with one season.

## A. Data quality

- **Source and match quality.** All 5,699 eligible 2025–26 games are CBBD, 5,698 matched on exact date, both teams and score (tier A, high confidence). High-confidence-only therefore changes nothing.
- **Sanity of the lines.** The closing line's correlation with the final margin was {A['market_actual_corr']['2026']:.3f} in 2025–26 (range {min(A['market_actual_corr'].values()):.3f} to {max(A['market_actual_corr'].values()):.3f} across seasons) and with Torvik's pre-game line {A['market_torvik_corr']['2026']:.3f}. Mean absolute closing error {A['close_mae']['2026']:.2f} points against {min(v for k, v in A['close_mae'].items() if k != '2026'):.2f} to {max(v for k, v in A['close_mae'].items() if k != '2026'):.2f}. Nothing unusual.
- **Half-point sensitivity.** Moving every line half a point against the model: 2025–26 {wl(A['line_half_point_against']['2026'])} ({A['line_half_point_against']['2026']['pct']:.1f}%), prior seasons {A['line_half_point_against']['prior7']['pct']:.1f}%. Half a point in favour: {wl(A['line_half_point_in_favour']['2026'])} ({A['line_half_point_in_favour']['2026']['pct']:.1f}%), prior {A['line_half_point_in_favour']['prior7']['pct']:.1f}%. A half point is worth about 1.7 points of win rate in either direction, so execution matters as much as the model, but no plausible line error turns 2025–26 into a typical season.
- **Provider quirk.** Stored spreads for two providers are never whole numbers. In 2025–26 the close is the middle of two providers, so 43% of closes sit on a quarter point and cannot push. Leans where the providers agreed within half a point: {wl(A['2026_providers_agree_within_half'])}; where they differed by a point or more: {wl(A['2026_providers_disagree_1plus'])}. Graded on each provider alone the season is still a loser.
- **Coverage.** 2025–26 gained 408 games from the corrected matching. See row 6 above.

## B. Signal quality

| Season | Games | Slope of result on signal | Correlation | MAE, close | MAE, close + signal | Share at 1.0+ | Avg cover margin at 1.0+ | Decided by 3 or fewer (W–L) | Decided by 10+ (W–L) | Overtime (W–L) |
|---|---|---|---|---|---|---|---|---|---|---|
{brow}

A perfectly calibrated signal would have a slope of 1. Prior seasons pooled: {B['prior7']['slope']:.2f} ± {B['prior7']['slope_se']:.2f}. In 2025–26 it was {B['2026']['slope']:.2f} ± {B['2026']['slope_se']:.2f} over all games and {B['2026']['slope_q']:.2f} ± {B['2026']['slope_q_se']:.2f} among qualifying games: the signal carried almost no information that season. Adding the signal to the close made the forecast slightly worse (MAE {B['2026']['mae_adj']:.3f} against {B['2026']['mae_close']:.3f}); 2019–20 is the only other season where that happened.

The loss was not a run of bad beats. Games decided by 3 points or fewer went {B['2026']['narrow_3'][0]}–{B['2026']['narrow_3'][1]} in the model's favour. The damage was in games decided by 10 or more ({B['2026']['wide_10'][0]}–{B['2026']['wide_10'][1]}; every earlier season was clearly positive there) and in overtime ({B['2026']['ot'][0]}–{B['2026']['ot'][1]}).

## C. Where it lost

In every cut below the mix of games barely changed; the loss is inside the groups.

### Month
{tab('month_name', ['Nov', 'Dec', 'Jan', 'Feb', 'Mar', 'Apr'])}

November and December were normal (183–150). January to March was 209–255.

### Phase
{tab('phase', ['non-conference', 'conference', 'tournaments'])}

### Games each team had played
{tab('games_played', ['0-4', '5-9', '10-19', '20+'])}

The 20+ bucket was also the weakest before 2025–26.

### Venue and side
{tab('venue')}

### Favourite or underdog
{tab('bet_type', ['favourite', 'underdog', "pick'em"])}

### Size of the spread
{tab('spread_size', ['0-3', '3.5-6.5', '7-10', '10.5-15', '15.5+'])}

### Signal strength
{tab('band')}

Stronger signals did worse in 2025–26, the reverse of every pooled result.

### Conference level
{tab('conf_tier')}

### Coaching change
{tab('new_coach_game')}

### Returning minutes of the backed team
{tab('bet_team_continuity', ['<30%', '30-50%', '50-70%', '70%+'])}

Average returning minutes across all games, by season: {cont}. The fall to 27% in 2025–26 is steep. It may be real (transfers) or a gap in the roster source for that season; **this needs checking against the source and is unresolved**. The roster inputs carry almost no weight in the model (coefficients near zero), so they did not drive the signal directly, but a league where three-quarters of minutes are new is one where season-to-date team statistics mean something different.

**Caution on subgroups.** {E['subgroups']['cells']} cells were examined. {E['subgroups']['abs_z_ge_1.96']} show a change of two standard errors or more against {E['subgroups']['expected_by_chance']:.1f} expected by chance, but they are not independent tests: the whole season sits {drop_pts:.1f} points lower, so most large cells look "significant" for that reason alone. No cell did significantly better than its own history. This points to a broad failure, not a pocket.

## D. Individual factors

Coefficients are from the fold that predicts 2025–26 (trained on all earlier seasons). "Slope alone" is the result regressed on that one standardised input.

| Input | Coefficient | Slope alone, earlier seasons | Range across earlier seasons | Slope alone, 2025–26 | Same sign as coefficient? | Spread of input vs earlier (ratio) |
|---|---|---|---|---|---|---|
{frow}

- Every input's single-season slope has a standard error near 0.15, so one season cannot show that any individual factor "broke". Only **x_3par** (the three-point-rate matchup term) moved by more than two standard errors, and its spread across games was 33% wider than in training.
- Inputs with a meaningful coefficient whose 2025–26 slope had the opposite sign: {', '.join(flips)}.
- The inputs that held up: offensive three-point percentage, offensive and defensive rebounding, assists.

Combined slope of each family's contribution, by season (1 = as strong as the model assumes):

| Family | {' | '.join(SEASON(s) for s in sorted(D['families']['tempo']))} |
|---|---|---|---|---|---|---|---|---|
{fam}

(The roster family is omitted: its contribution is too small for a stable slope.)

Diagnostic walk-forwards with one family removed, holding the share of games constant so the comparison is fair. **These are diagnostics, not candidate models.**

| Removed | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
{drop}

| Kept | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
{only}

Offence and defence rates carry the result in earlier seasons. The matchup terms added about 0.2 points before and cost about 2 points in 2025–26. Roster inputs alone are below break-even in both periods. No family alone would have made 2025–26 profitable.

## E. How unusual was it?

- Against the prior seven seasons' rate ({100 * E['prior_rate']:.1f}%), {E['w_2026']} wins in {E['n_2026']} is {abs(E['z_clustered']):.1f} standard errors low (p = {E['p_clustered_one_season']:.4f}). Date-level resampling gives a 2025–26 range of {E['boot_2026_ci'][0]:.1f}% to {E['boot_2026_ci'][1]:.1f}% and a decline of {abs(E['boot_diff_ci'][1]):.1f} to {abs(E['boot_diff_ci'][0]):.1f} points. Same-day results are not positively correlated (design effect {E['design_effect']:.2f}).
- That comparison flatters the model, because the prior rate was the benchmark only after 2025–26 came in low. Asking instead whether eight seasons could come from one constant rate: the chance that the worst of eight is this bad is {E['p_worst_of_8_at_or_below']:.2f}, and the test for any difference between seasons gives p = {E['season_heterogeneity_p']:.2f}.
- So 2025–26 is **unusual if the true rate is 54.8%, and unremarkable if the true rate is nearer 52 to 53%**. The data cannot separate "the edge was always smaller than it looked" from "the edge faded".
- All nine combinations were worse in 2025–26 than before:

| Combination | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
{nine}

## Limits

- One season. Every factor-level and subgroup statement has a wide error.
- No play-by-play, injuries or lineup data were used.
- Opening lines exist for 2025–26 and 2018–21 only, so the "market absorbed it" explanation rests on comparing those two periods.
- The returning-minutes series for 2025–26 has not been verified against its source.
- Changed files for this part: new `audit/diagnosis.py`. Nothing else.
{FOOT}"""
    (OUT / "SPREAD_2025_26_DIAGNOSIS.md").write_text(text)


if __name__ == "__main__":
    match_report(); backtest_report(); forward_report(); diagnosis_report()
    for n in ("SPREAD_MATCH_AUDIT.md", "SPREAD_BACKTEST_CORRECTED.md", "SPREAD_FORWARD_TIMING.md", "SPREAD_2025_26_DIAGNOSIS.md"):
        print(n, len((OUT / n).read_text()))
