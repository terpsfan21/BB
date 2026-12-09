"""Regression checks for the prediction cutoff and venue orientation."""
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.team_ratings import RatingSeason, completed, make_snapshot, opening_day_retention, walk_forward


def sample_games():
    rows = [
        (2026, "a", "2025-11-01", "A", "B", 0, 70, 80, 70, 70),
        (2026, "b", "2025-11-02", "A", "B", 1, 70, 73, 68, 68),
        (2026, "c", "2025-11-02", "B", "A", 1, 73, 70, 68, 68),
        (2026, "d", "2025-11-03", "A", "C", 0, 68, 77, 67, 67),
    ]
    columns = "season muid date team1 team2 neutral t1_pts t2_pts poss poss_40".split()
    return completed(pd.DataFrame(rows, columns=columns))


class TeamRatingsTests(unittest.TestCase):
    def test_each_day_is_excluded_from_its_own_training(self):
        games = sample_games()
        changed = games.copy()
        changed.loc[1:, ["t1_pts", "t2_pts", "poss", "poss_40"]] += 5
        columns = ["model_away", "model_home", "model_tempo"]
        original = walk_forward(games).loc[:2, columns]
        replay = walk_forward(changed).loc[:2, columns]
        pd.testing.assert_frame_equal(original, replay)
        self.assertNotEqual(walk_forward(games).loc[3, "model_tempo"],
                            walk_forward(changed).loc[3, "model_tempo"])

    def test_neutral_forecasts_mirror_when_team_order_reverses(self):
        season = RatingSeason(sample_games(), (102, 67))
        away, home, tempo = season.forecast(1, 3, *season.fit(1))
        self.assertAlmostEqual(away[0], home[1])
        self.assertAlmostEqual(home[0], away[1])
        self.assertAlmostEqual(tempo[0], tempo[1])

    def test_snapshot_excludes_cutoff_date_and_unseen_teams(self):
        games = sample_games()
        snapshot = make_snapshot(games, games.iloc[:0], 2026, "2025-11-03")
        self.assertEqual(snapshot["trained_through"], "2025-11-02")
        self.assertEqual({row["team"]: row["games"] for row in snapshot["teams"]}, {"A": 3, "B": 3})


    def test_prior_scales_offense_and_defense_by_retention(self):
        model = RatingSeason(sample_games(), (102, 67))
        past = pd.DataFrame({"offense": [10.0, -8.0], "defense": [-6.0, 2.0]}, index=["A", "B"])
        shares = pd.Series({"A": .8, "B": .25, "C": 1.0})
        values, pace = model.fit(0, model.efficiency_center(past, shares))
        self.assertAlmostEqual(values[1], 8.0)
        self.assertAlmostEqual(values[2], -2.0)
        self.assertAlmostEqual(values[4], -4.8)
        self.assertAlmostEqual(values[5], .5)
        self.assertEqual(values[3], 0)
        self.assertAlmostEqual(pace[0], 67)

    def test_opening_day_roster_file_rejects_late_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "returning.csv"
            header = "season,team,returning_minutes,snapshot_date\n"
            file.write_text(header + "2026,A,0.8,2025-11-01\n")
            cutoff = pd.Timestamp("2025-11-01")
            with self.assertRaises(ValueError):
                opening_day_retention(file, 2026, cutoff)
            file.write_text(header + "2026,A,0.8,2025-10-31\n")
            shares, stamp = opening_day_retention(file, 2026, cutoff)
            self.assertEqual(stamp, "2025-10-31")
            self.assertAlmostEqual(shares["A"], .8)


if __name__ == "__main__":
    unittest.main()


def test_project_game_uses_home_edge_only_off_neutral_floors():
    from team_ratings import project_game
    snapshot = {"baseline_efficiency": 100.0, "baseline_tempo": 70.0, "home_edge": 2.0, "teams": [
        {"team": "A", "adj_o": 110.0, "adj_d": 95.0, "tempo": 72.0},
        {"team": "B", "adj_o": 105.0, "adj_d": 100.0, "tempo": 68.0}]}
    home = project_game(snapshot, "A", "B")
    neutral = project_game(snapshot, "A", "B", neutral=True)
    assert neutral == {"away": 77.0, "home": 70.0, "total": 147.0, "spread": 7.0, "tempo": 70.0}
    assert home["spread"] == 4.2 and home["total"] == 147.0
    assert project_game(snapshot, "A", "Nobody") is None
