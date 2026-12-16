"""Regression tests for the corrected closing-spread matcher (src/build_spreads_v2.py)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import build_spreads as OLD          # noqa: E402
import build_spreads_v2 as NEW       # noqa: E402

D = pd.Timestamp


def game(muid, date, t1, t2, p1, p2, neutral=0, season=2020):
    return {"season": season, "muid": muid, "date": D(date), "team1": t1, "team2": t2, "neutral": neutral, "t1_pts": float(p1), "t2_pts": float(p2)}


def rec(src, date, a, b, pa, pb, spread_b, season=2020, open_b=np.nan):
    """a is the visitor / first-listed side, b the home / second side; spread_b is b's line (negative = b favoured)."""
    return {"src_id": src, "season": season, "date": D(date), "name_a": a, "name_b": b, "vh_a": "V", "vh_b": "H",
            "pts_a": float(pa), "pts_b": float(pb), "spread_b": float(spread_b), "open_spread_b": open_b, "books": 1}


IDENT = {n: n for n in ("A", "B", "C", "D", "E", "F", "G", "H")}


def run(games, recs, names=IDENT):
    a, q = NEW.match(pd.DataFrame(games), pd.DataFrame(recs), names)
    return a.set_index("muid"), q


def old_attach(games, recs):
    o = pd.DataFrame(recs)
    o = o.assign(fav_pts=np.where(o.spread_b < 0, o.pts_b, o.pts_a), dog_pts=np.where(o.spread_b < 0, o.pts_a, o.pts_b), spread=o.spread_b.abs())
    return OLD.attach(pd.DataFrame(games), o, ["fav_pts", "dog_pts"], ["fav_pts", "spread", "src_id"])


class ReuseBug(unittest.TestCase):
    """Two different games on consecutive days finish 74-70; the source lists only the first."""
    games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-11", "C", "D", 70, 74)]
    recs = [rec("s1", "2020-01-10", "A", "B", 70, 74, -3.5)]

    @unittest.expectedFailure
    def test_original_matcher_gives_one_record_to_one_game(self):
        # Fails on the original matcher: record s1 is handed to both games.  Kept as a documented failure.
        got = old_attach(self.games, self.recs)
        self.assertFalse(got.src_id.duplicated().any())

    def test_corrected_matcher_gives_one_record_to_one_game(self):
        a, q = run(self.games, self.recs)
        self.assertEqual(list(a.index), ["g1"])
        self.assertEqual(a.loc["g1", "margin"], 3.5)
        self.assertEqual(len(q), 0)          # the record is used once, so the second game is simply left without a line


class Matching(unittest.TestCase):
    def test_identical_scores_on_consecutive_days_each_get_their_own_record(self):
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-11", "C", "D", 70, 74)]
        recs = [rec("s1", "2020-01-10", "A", "B", 70, 74, -3.5), rec("s2", "2020-01-11", "C", "D", 70, 74, 6.0)]
        a, _ = run(games, recs)
        self.assertEqual((a.loc["g1", "src_id"], a.loc["g2", "src_id"]), ("s1", "s2"))
        self.assertEqual((a.loc["g1", "margin"], a.loc["g2", "margin"]), (3.5, -6.0))

    def test_identical_scores_on_the_same_day_are_separated_by_team(self):
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-10", "C", "D", 70, 74)]
        recs = [rec("s1", "2020-01-10", "A", "B", 70, 74, -3.5), rec("s2", "2020-01-10", "C", "D", 70, 74, 6.0)]
        a, _ = run(games, recs)
        self.assertEqual((a.loc["g1", "src_id"], a.loc["g2", "src_id"]), ("s1", "s2"))
        # the original matcher drops both as ambiguous
        self.assertEqual(len(old_attach(games, recs)), 0)

    def test_identical_scores_on_the_same_day_without_names_are_quarantined(self):
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-10", "C", "D", 70, 74)]
        recs = [rec("s1", "2020-01-10", "x", "y", 70, 74, -3.5), rec("s2", "2020-01-10", "z", "w", 70, 74, 6.0)]
        a, q = run(games, recs)
        self.assertEqual(len(a), 0)
        self.assertEqual(set(q.reason), {"ambiguous_tier_D"})

    def test_a_matched_record_is_not_available_to_a_later_pass(self):
        # g2 has the same teams and score a day later (a rematch); the single record belongs to the exact date only
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-11", "A", "B", 70, 74)]
        a, _ = run(games, [rec("s1", "2020-01-10", "A", "B", 70, 74, -3.5)])
        self.assertEqual(list(a.index), ["g1"])

    def test_adjacent_dates_are_resolved_together_not_by_loop_order(self):
        # one record dated the 11th; candidate games on the 10th and the 12th with the same teams and score
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-12", "A", "B", 70, 74)]
        a, q = run(games, [rec("s1", "2020-01-11", "A", "B", 70, 74, -3.5)])
        self.assertEqual(len(a), 0)
        self.assertEqual(set(q.reason), {"ambiguous_tier_B"})

    def test_duplicate_records_collapse_and_conflicting_duplicates_are_quarantined(self):
        games = [game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-10", "C", "D", 60, 65)]
        recs = [rec("s1", "2020-01-10", "A", "B", 70, 74, -3.5), rec("s1b", "2020-01-10", "A", "B", 70, 74, -3.5),
                rec("s2", "2020-01-10", "C", "D", 60, 65, -2.0), rec("s2b", "2020-01-10", "C", "D", 60, 65, 4.0)]
        a, q = run(games, recs)
        self.assertEqual(list(a.index), ["g1"])
        self.assertEqual(a.loc["g1", "dup_ids"], "s1,s1b")
        self.assertEqual(sorted(q[q.reason == "conflicting_source_records"].src_id), ["s2", "s2b"])

    def test_midnight_date_difference_needs_team_identity(self):
        games = [game("g1", "2020-01-10", "A", "B", 70, 74)]
        a, _ = run(games, [rec("s1", "2020-01-11", "A", "B", 70, 74, -3.5)])
        self.assertEqual((a.loc["g1", "tier"], a.loc["g1", "shift"]), ("B", -1))
        a, q = run(games, [rec("s1", "2020-01-11", "x", "y", 70, 74, -3.5)])
        self.assertEqual(len(a), 0)
        self.assertEqual(set(q.reason), {"date_shift_without_team_identity"})
        a, _ = run(games, [rec("s1", "2020-01-13", "A", "B", 70, 74, -3.5)])      # two days out is never matched
        self.assertEqual(len(a), 0)

    def test_missing_team_identity_falls_back_to_score_only_and_is_labelled(self):
        a, _ = run([game("g1", "2020-01-10", "A", "B", 70, 74)], [rec("s1", "2020-01-10", "x", "y", 70, 74, -3.5)])
        self.assertEqual((a.loc["g1", "tier"], a.loc["g1", "confidence"], a.loc["g1", "margin"]), ("D", "legacy", 3.5))
        a, _ = run([game("g1", "2020-01-10", "A", "B", 70, 74)], [rec("s1", "2020-01-10", "A", "y", 70, 74, -3.5)])
        self.assertEqual((a.loc["g1", "tier"], a.loc["g1", "confidence"]), ("C", "medium"))

    def test_teams_match_but_score_differs_is_quarantined(self):
        a, q = run([game("g1", "2020-01-10", "A", "B", 70, 74)], [rec("s1", "2020-01-10", "A", "B", 70, 75, -3.5)])
        self.assertEqual(len(a), 0)
        self.assertEqual(set(q.reason), {"teams_match_score_differs"})


class Orientation(unittest.TestCase):
    """margin is the market's team2 minus team1; team2 is the home side in the games table."""

    def one(self, g, r):
        a, _ = run([g], [r])
        return a.iloc[0].margin

    def test_home_favourite_and_home_underdog(self):
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 60, 70), rec("s", "2020-01-10", "A", "B", 60, 70, -6.5)), 6.5)
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 60, 70), rec("s", "2020-01-10", "A", "B", 60, 70, 4.0)), -4.0)

    def test_away_favourite_and_away_underdog(self):
        # away favourite: the home side's line is positive
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 80, 70), rec("s", "2020-01-10", "A", "B", 80, 70, 7.0)), -7.0)
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 80, 70), rec("s", "2020-01-10", "A", "B", 80, 70, -2.5)), 2.5)

    def test_reversed_team_order_in_the_source(self):
        # the source lists the games-table home team first; identity, not position, decides the sign
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 60, 70), rec("s", "2020-01-10", "B", "A", 70, 60, 6.5)), 6.5)

    def test_neutral_site(self):
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 60, 70, neutral=1), rec("s", "2020-01-10", "B", "A", 70, 60, 3.0)), 3.0)

    def test_pick_em(self):
        self.assertEqual(self.one(game("g", "2020-01-10", "A", "B", 60, 70), rec("s", "2020-01-10", "A", "B", 60, 70, 0.0)), 0.0)

    def test_wrong_orientation_cannot_come_from_a_score_coincidence(self):
        # same score pair but the source has the points on the other teams: identity says the score does not fit
        a, q = run([game("g", "2020-01-10", "A", "B", 60, 70)], [rec("s", "2020-01-10", "A", "B", 70, 60, -6.5)])
        self.assertEqual(len(a), 0)
        self.assertEqual(set(q.reason), {"teams_match_score_differs"})

    def test_push_and_cover_arithmetic(self):
        margin = self.one(game("g", "2020-01-10", "A", "B", 60, 67), rec("s", "2020-01-10", "A", "B", 60, 67, -7.0))
        self.assertEqual(np.sign((67 - 60) - margin), 0)            # push
        margin = self.one(game("g", "2020-01-10", "A", "B", 60, 67), rec("s", "2020-01-10", "A", "B", 60, 67, -7.5))
        self.assertEqual(np.sign((67 - 60) - margin), -1)           # home favourite fails to cover


class Combine(unittest.TestCase):
    def test_sources_stay_separate_and_sbr_has_priority(self):
        games = pd.DataFrame([game("g1", "2020-01-10", "A", "B", 70, 74), game("g2", "2020-01-10", "C", "D", 60, 65)])
        s, _ = NEW.match(games, pd.DataFrame([rec("sbr1", "2020-01-10", "A", "B", 70, 74, -3.5)]), IDENT)
        c, _ = NEW.match(games, pd.DataFrame([rec("c1", "2020-01-10", "A", "B", 70, 74, -8.0), rec("c2", "2020-01-10", "C", "D", 60, 65, -1.0)]), IDENT)
        g = NEW.combine(games, s, c).set_index("muid")
        self.assertEqual((g.loc["g1", "market_margin"], g.loc["g1", "spread_source"], g.loc["g1", "cbbd_margin"]), (3.5, "sbr", 8.0))
        self.assertEqual((g.loc["g2", "market_margin"], g.loc["g2", "spread_source"]), (1.0, "cbbd"))

    def test_name_learning_needs_agreeing_votes(self):
        games = pd.DataFrame([game(f"g{i}", f"2020-01-{10 + i}", "A", "B", 60 + i, 70 + i) for i in range(3)])
        odds = pd.DataFrame([rec(f"s{i}", f"2020-01-{10 + i}", "Alpha", "Beta", 60 + i, 70 + i, -3.0) for i in range(3)])
        self.assertEqual(NEW.learn_names(games, odds), {"Alpha": "A", "Beta": "B"})
        self.assertEqual(NEW.learn_names(games.head(1), odds.head(1)), {})


if __name__ == "__main__":
    unittest.main()
