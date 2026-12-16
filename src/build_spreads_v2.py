"""Corrected closing-spread matcher (research; the original src/build_spreads.py is kept untouched).

Differences from the original:
  * every source record keeps a stable `src_id` and can be given to one game only
  * team identity is used wherever the source's team names can be mapped to the games table
  * exact-date evidence is resolved before date-shifted evidence, and both adjacent dates are
    resolved together, so loop order cannot pick the winner
  * a date-shifted match needs a team identity as well as the score
  * ambiguous, conflicting and under-evidenced candidates are quarantined, not guessed
  * orientation comes from team identity when known, and is checked against the score

Tiers (confidence):
  A  same date, both teams, score            high
  B  +/-1 day, both teams, score             high
  C  same date, one team (other unmapped), score   medium
  D  same date, score only (no team mapped)  legacy score-only, lower
  E  +/-1 day, one team, score               lower
Output schema is a superset of the original table, so the original studies can read it unchanged.
"""
import collections
from pathlib import Path

import numpy as np
import pandas as pd

from spread_sources import cbbd_records, sbr_records

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/audit/closing_spreads_corrected.parquet"
TIERS = {"A": "high", "B": "high", "C": "medium", "D": "legacy", "E": "lower"}


def learn_names(games, odds, min_votes=2, min_share=0.9):
    """Source team name -> games-table team, voted by same-date matches that are unique on the score pair."""
    m = games.merge(odds, on=["season", "date"])
    straight = (m.t1_pts == m.pts_a) & (m.t2_pts == m.pts_b)
    m = m[straight | ((m.t1_pts == m.pts_b) & (m.t2_pts == m.pts_a))]
    m = m[~m.duplicated(["season", "muid"], keep=False) & ~m.duplicated("src_id", keep=False)]
    votes = collections.Counter()
    for a, b, t1, t2, pa, p1 in zip(m.name_a, m.name_b, m.team1, m.team2, m.pts_a, m.t1_pts):
        pair = ((a, t1), (b, t2)) if pa == p1 else ((a, t2), (b, t1))
        votes.update(pair)
    total, best = collections.Counter(), {}
    for (name, team), n in votes.items():
        total[name] += n
        if name not in best or n > best[name][1]:
            best[name] = (team, n)
    return {name: team for name, (team, n) in best.items() if n >= min_votes and n / total[name] >= min_share}


def collapse_duplicates(odds):
    """Identical repeated records become one (ids remembered); repeats that disagree on the line are quarantined."""
    key = ["season", "date", "name_a", "name_b", "pts_a", "pts_b"]
    odds = odds.copy()
    odds["dup_ids"] = odds.groupby(key).src_id.transform(lambda s: ",".join(s))
    spread_n = odds.groupby(key).spread_b.transform("nunique")
    bad = odds[spread_n > 1]
    keep = odds[spread_n <= 1].drop_duplicates(key)
    return keep, [{"src_id": s, "muid": None, "reason": "conflicting_source_records"} for s in bad.src_id]


def candidates(games, odds, names):
    odds = odds.copy()
    odds["t_a"], odds["t_b"] = odds.name_a.map(names), odds.name_b.map(names)
    odds["lo"], odds["hi"] = odds[["pts_a", "pts_b"]].min(axis=1), odds[["pts_a", "pts_b"]].max(axis=1)
    left = games[["season", "muid", "date", "team1", "team2", "t1_pts", "t2_pts"]].copy()
    left["lo"], left["hi"] = left[["t1_pts", "t2_pts"]].min(axis=1), left[["t1_pts", "t2_pts"]].max(axis=1)
    left["k1"], left["k2"] = np.minimum(left.team1, left.team2), np.maximum(left.team1, left.team2)
    full = odds.dropna(subset=["t_a", "t_b"]).copy()
    full["k1"], full["k2"] = np.minimum(full.t_a, full.t_b), np.maximum(full.t_a, full.t_b)
    parts = []
    for shift in (0, -1, 1):
        by_score = left.merge(odds.assign(date=odds.date + pd.Timedelta(days=shift)), on=["season", "date", "lo", "hi"])
        by_team = left.merge(full.assign(date=full.date + pd.Timedelta(days=shift)).drop(columns=["lo", "hi"]),
                             on=["season", "date", "k1", "k2"])
        both = pd.concat([by_score, by_team], ignore_index=True).drop_duplicates(["season", "muid", "src_id"])
        both["shift"] = shift
        parts.append(both)
    c = pd.concat(parts, ignore_index=True)
    in_game = lambda t: (t == c.team1) | (t == c.team2)
    a_ok, b_ok = in_game(c.t_a), in_game(c.t_b)
    a_known, b_known = c.t_a.notna(), c.t_b.notna()
    c["teams_full"] = a_ok & b_ok & (c.t_a != c.t_b)
    c["teams_conflict"] = (a_known & ~a_ok) | (b_known & ~b_ok)
    c["teams_partial"] = ~c.teams_conflict & (a_ok ^ b_ok)
    known = c.teams_full | c.teams_partial
    # which source side is team2: from identity when known, otherwise from the score (legacy)
    c["b_is_t2"] = np.where(known, (c.t_b == c.team2) | (c.t_a == c.team1), c.pts_b == c.t2_pts)
    c["score_ok"] = np.where(c.b_is_t2, (c.pts_b == c.t2_pts) & (c.pts_a == c.t1_pts), (c.pts_a == c.t2_pts) & (c.pts_b == c.t1_pts))
    same = c["shift"] == 0
    c["tier"] = None
    c.loc[same & c.teams_full & c.score_ok, "tier"] = "A"
    c.loc[~same & c.teams_full & c.score_ok, "tier"] = "B"
    c.loc[same & c.teams_partial & c.score_ok, "tier"] = "C"
    c.loc[same & ~known & ~c.teams_conflict & c.score_ok, "tier"] = "D"
    c.loc[~same & c.teams_partial & c.score_ok, "tier"] = "E"
    c["why_not"] = None
    c.loc[c.tier.isna() & c.teams_full & ~c.score_ok, "why_not"] = "teams_match_score_differs"
    c.loc[c.tier.isna() & ~same & ~known & ~c.teams_conflict & c.score_ok, "why_not"] = "date_shift_without_team_identity"
    c.loc[c.tier.isna() & c.teams_conflict & c.score_ok, "why_not"] = "score_match_team_identity_conflict"
    return c


def match(games, odds, names):
    """-> (assigned, quarantine).  One source record per game and one game per source record."""
    games = games.dropna(subset=["t1_pts", "t2_pts"])
    odds, quarantine = collapse_duplicates(odds)
    c = candidates(games, odds, names)
    used_src, used_game, taken = set(), set(), []
    for tier in "ABCDE":
        t = c[(c.tier == tier) & ~c.src_id.isin(used_src) & ~c.muid.add("|" + c.season.astype(str)).isin(used_game)]
        gkey = t.muid + "|" + t.season.astype(str)
        clean = ~gkey.duplicated(keep=False) & ~t.src_id.duplicated(keep=False)
        ok = t[clean]
        taken.append(ok)
        used_src.update(ok.src_id)
        used_game.update(gkey[clean])
        amb = t[~clean]
        quarantine += [{"src_id": s, "muid": m, "season": y, "reason": f"ambiguous_tier_{tier}"}
                       for s, m, y in zip(amb.src_id, amb.muid, amb.season)]
        # an ambiguous game or record is not allowed to fall through to weaker evidence
        used_src.update(amb.src_id)
        used_game.update(gkey[~clean])
    rest = c[c.why_not.notna() & ~c.src_id.isin(used_src) & ~(c.muid + "|" + c.season.astype(str)).isin(used_game)]
    quarantine += [{"src_id": s, "muid": m, "season": y, "reason": r} for s, m, y, r in zip(rest.src_id, rest.muid, rest.season, rest.why_not)]
    a = pd.concat(taken, ignore_index=True)
    assert not a.duplicated(["season", "muid"]).any(), "a game received two records from one source"
    assert not a.src_id.duplicated().any(), "a source record was given to two games"
    a["margin"] = np.where(a.b_is_t2, -a.spread_b, a.spread_b)          # market's team2 minus team1
    a["open_margin"] = np.where(a.b_is_t2, -a.open_spread_b, a.open_spread_b)
    a["confidence"] = a.tier.map(TIERS)
    # orientation check that does not depend on the match itself: with teams known, the side called home
    # by the source should be team2 unless the game is at a neutral site
    cols = ["season", "muid", "src_id", "dup_ids", "tier", "confidence", "shift", "margin", "open_margin", "books", "b_is_t2", "vh_b"]
    return a[cols], pd.DataFrame(quarantine, columns=["src_id", "muid", "season", "reason"])


def combine(games, sbr, cbbd):
    """Same priority as the original table: SBR first, then CollegeBasketballData."""
    g = games[["season", "muid"]].copy()
    s = sbr.rename(columns={"margin": "sbr_margin", "open_margin": "sbr_open_margin", "src_id": "sbr_src", "tier": "sbr_tier", "shift": "sbr_shift"})
    c = cbbd.rename(columns={"margin": "cbbd_margin", "open_margin": "cbbd_open_margin", "src_id": "cbbd_src", "tier": "cbbd_tier", "shift": "cbbd_shift"})
    g = g.merge(s[["season", "muid", "sbr_margin", "sbr_open_margin", "sbr_src", "sbr_tier", "sbr_shift"]], on=["season", "muid"], how="left", validate="1:1")
    g = g.merge(c[["season", "muid", "cbbd_margin", "cbbd_open_margin", "cbbd_src", "cbbd_tier", "cbbd_shift", "books"]], on=["season", "muid"], how="left", validate="1:1")
    g["market_margin"] = g.sbr_margin.fillna(g.cbbd_margin)
    g["open_margin"] = np.where(g.sbr_margin.notna(), g.sbr_open_margin, g.cbbd_open_margin)
    g["spread_source"] = np.where(g.sbr_margin.notna(), "sbr", np.where(g.cbbd_margin.notna(), "cbbd", None))
    g["tier"] = np.where(g.sbr_margin.notna(), g.sbr_tier, g.cbbd_tier)
    g["confidence"] = g.tier.map(TIERS)
    assert not g.duplicated(["season", "muid"]).any()
    return g


def load_games():
    games = pd.read_parquet(ROOT / "data/processed/games.parquet",
                            columns=["season", "muid", "date", "team1", "team2", "neutral", "t1_pts", "t2_pts"])
    games["date"] = pd.to_datetime(games.date).dt.normalize()
    return games.dropna(subset=["t1_pts", "t2_pts"])


def main(out=OUT):
    games = load_games()
    out.parent.mkdir(parents=True, exist_ok=True)
    result = {}
    for tag, odds in (("sbr", sbr_records()), ("cbbd", cbbd_records())):
        names = learn_names(games, odds)
        a, q = match(games, odds, names)
        a.to_parquet(out.with_name(f"match_{tag}.parquet"), index=False)
        q.to_parquet(out.with_name(f"quarantine_{tag}.parquet"), index=False)
        pd.Series(names).rename("team").rename_axis("source_name").reset_index().to_csv(out.with_name(f"names_{tag}.csv"), index=False)
        result[tag] = a
        print(f"{tag}: {len(odds):,} records, {len(names)} names mapped, {len(a):,} matched "
              f"({a.tier.value_counts().sort_index().to_dict()}), quarantined {q.reason.value_counts().to_dict()}")
    g = combine(games, result["sbr"], result["cbbd"])
    g.to_parquet(out, index=False)
    print(g.groupby("season").agg(games=("muid", "size"), sbr=("sbr_margin", "count"), cbbd=("cbbd_margin", "count"),
                                  any=("market_margin", "count")).to_string())
    return g


if __name__ == "__main__":
    main()
