import csv
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.player_impact import (REGULATION, build_player_impact, log_scenarios, match_players,
                               scenario_minutes, team_change, team_rotation)


def logs_for(team, minutes_by_player, bpm):
    """minutes_by_player: {name: [minutes per game]}; bpm: {name: (obpm, dbpm)}."""
    rows = []
    for name, games in minutes_by_player.items():
        for i, minutes in enumerate(games):
            if minutes:
                rows.append({"date": f"2026-11-{i + 1:02d}", "muid": f"{team}{i}", "minutes": float(minutes),
                             "obpm": bpm[name][0], "dbpm": bpm[name][1], "team": team, "player": name, "pid": name})
    return pd.DataFrame(rows)


class PlayerImpactTests(unittest.TestCase):
    def setUp(self):
        self.minutes = {"Star": [34] * 8, "Guard": [32] * 8, "Wing": [30] * 8, "Forward": [30] * 8, "Big": [30] * 8,
                        "Sixth": [20] * 8, "Seventh": [14] * 8, "Eighth": [10] * 8}
        self.bpm = {"Star": (6.0, 2.0), "Guard": (2, 1), "Wing": (1, 1), "Forward": (0, 1), "Big": (0, 2),
                    "Sixth": (-1, 0), "Seventh": (-2, -1), "Eighth": (-3, -1)}
        self.roles = {"Star": "Combo G", "Guard": "Pure PG", "Wing": "Wing G", "Forward": "Wing F", "Big": "C",
                      "Sixth": "Combo G", "Seventh": "Wing F", "Eighth": "C"}

    def rotation(self, minutes=None, reported=()):
        return team_rotation(logs_for("Home", minutes or self.minutes, self.bpm), self.roles, "Home", "2026-12-01", reported)

    def test_rotations_total_200_and_missing_minutes_go_to_similar_players(self):
        rot = self.rotation()
        self.assertAlmostEqual(rot.normal.sum(), REGULATION)
        self.assertAlmostEqual(rot.reference.sum(), REGULATION)
        minutes, gains = scenario_minutes(rot, ["Star"])
        self.assertAlmostEqual(minutes.sum(), REGULATION)
        self.assertEqual(minutes["Star"], 0)
        self.assertLessEqual(minutes.max(), 38.0 * REGULATION / 199.99)
        self.assertGreater(gains["Sixth"], gains["Eighth"])       # the other combo guard gains more than the backup centre
        offence, defence = team_change(rot, minutes)
        self.assertLess(offence, -1.5)                           # losing a +6 offensive player hurts scoring
        self.assertLess(defence, 0)

    def test_a_player_already_out_is_not_deducted_again(self):
        gone = dict(self.minutes, Star=[34, 34] + [0] * 6, Sixth=[20, 20] + [30] * 6, Seventh=[14, 14] + [22] * 6)
        rot = self.rotation(gone, reported=["Star"])
        self.assertLess(rot.reference["Star"], 10)                # the projection has mostly forgotten him
        minutes, gains = scenario_minutes(rot, ["Star"])
        offence, _ = team_change(rot, minutes)
        fresh, _ = team_change(self.rotation(), scenario_minutes(self.rotation(), ["Star"])[0])
        self.assertLess(abs(offence), abs(fresh) / 2)             # far smaller than a fresh absence
        self.assertEqual(gains.index[0], "Sixth")                 # observed replacement minutes lead
        back, _ = team_change(rot, scenario_minutes(rot, [])[0])
        self.assertGreater(back, 0.5)                            # and his return is a gain over the projection

    def test_limited_minutes_are_shrunk_and_names_match(self):
        few = dict(self.minutes, Eighth=[2] * 8)
        rot = self.rotation(few)
        self.assertGreater(rot.obpm["Eighth"], -3 + 1.0)          # pulled most of the way to the -1.5 prior
        self.assertLess(abs(rot.obpm["Star"] - 6.0), 2.5)
        named = match_players(rot, ["star", "Seventh Jr.", "Nobody Here"])
        self.assertEqual((named["star"], named["Seventh Jr."], named["Nobody Here"]), ("Star", "Seventh", None))

    def test_game_scenarios_move_the_home_spread_the_right_way_and_log_before_tip_only(self):
        away = {name.replace("", "") + " A": games for name, games in self.minutes.items()}
        logs = pd.concat([logs_for("Home", self.minutes, self.bpm),
                          logs_for("Away", away, {n + " A": v for n, v in self.bpm.items()})])
        data = {"logs": logs, "roles": self.roles, "fetched_utc": "2026-12-01T10:00:00Z"}
        game = {"gid": "g1", "date": "2026-12-01", "tip_utc": "2026-12-02T00:00:00Z", "away": "Away", "home": "Home",
                "t_spread": -4.0, "t_total": 140.0, "t_tempo": 70.0}
        report = {"captured_utc": "2026-12-01T18:00:00Z", "by_team": {"Home": [
            {"player_name": "Star", "status": "Questionable", "status_code": "questionable"},
            {"player_name": "Eighth", "status": "Out", "status_code": "out"}]}}
        impact = build_player_impact([game], report, data, "2026-12-01T19:00:00Z")
        s = {x["key"]: x for x in impact["g1"]["scenarios"]}
        self.assertEqual(set(s), {"all_available", "reported_out", "questionable_sit"})
        self.assertGreater(s["questionable_sit"]["spread"], s["reported_out"]["spread"] + 1)   # home favourite gets weaker
        self.assertLess(s["questionable_sit"]["home_points_change"], s["reported_out"]["home_points_change"])
        self.assertEqual(s["reported_out"]["teams"]["home"]["out"], ["Eighth"])
        self.assertAlmostEqual(sum(s["questionable_sit"]["teams"]["home"]["minutes"].values()), 200, delta=0.5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenarios.csv"
            self.assertEqual(log_scenarios(path, [game], impact, "2026-12-01T19:00:00Z"), 3)
            self.assertEqual(log_scenarios(path, [game], impact, "2026-12-01T19:30:00Z"), 0)     # unchanged: not repeated
            self.assertEqual(log_scenarios(path, [game], impact, "2026-12-02T00:00:00Z"), 0)     # at tip: never logged
            with path.open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({r["baseline_spread"] for r in rows}, {"-4.0"})
            self.assertTrue(all(r["logged_utc"] < r["tip_utc"] for r in rows))


if __name__ == "__main__":
    unittest.main()
