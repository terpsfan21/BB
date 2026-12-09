"""Regression checks for the prediction cutoff and venue orientation."""
import unittest

import pandas as pd

from src.team_ratings import RatingSeason, completed, make_snapshot, walk_forward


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


if __name__ == "__main__":
    unittest.main()
