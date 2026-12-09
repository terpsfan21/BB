"""Regression checks for the locked prediction and correct signed final margin."""
import csv
from dataclasses import dataclass
from pathlib import Path
import tempfile
import unittest

from src.model_margin_watch import build_margin_watch


@dataclass
class Forecast:
    model: str
    margin: str
    captured_utc: str


class ModelMarginWatchTests(unittest.TestCase):
    def test_first_pregame_margin_and_correct_score_orientation(self):
        game = {"gid": "g", "espn_id": "1", "tip_utc": "2026-12-12T19:30:00Z",
                "team": "Oklahoma", "opponent": "Oklahoma St."}
        final = {"gid": "g", "away": "Oklahoma St.", "home": "Oklahoma", "away_pts": 80, "home_pts": 72}
        forecasts = [
            Forecast("Torvik", "-8.2", "2026-12-09T19:05:14Z"),
            Forecast("Torvik", "-8", "2026-12-12T17:00:00Z"),
            Forecast("KenPom", "-3", "2026-12-12T19:30:00Z"),
            Forecast("KenPom", "", ""),
            Forecast("EvanMiya", "-7", "2026-12-11T18:00:00Z"),
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.csv"

            def run(rows):
                with path.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, [*game, "model", "margin", "captured_utc", "source", "note"])
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(game | vars(row))
                return build_margin_watch([path], [final])[0]

            watch = run(forecasts)
            self.assertEqual(watch["actual_margin"], -8)
            self.assertEqual(watch["forecasts"][0]["margin"], -8.2)
            self.assertEqual(watch["forecasts"][0]["absolute_error"], .2)
            self.assertIsNone(watch["forecasts"][1]["margin"])
            self.assertEqual(watch["graded_count"], 2)
            self.assertEqual(watch["closest"], ["Torvik"])
            single = run([f for f in forecasts if f.model != "EvanMiya"])
            self.assertEqual(single["graded_count"], 1)
            self.assertEqual(single["closest"], [])
            watch = run(forecasts + [Forecast("KenPom", "-8", "2026-12-12T19:00:00Z")])
            self.assertEqual(watch["graded_count"], 3)
            self.assertEqual(watch["closest"], ["KenPom"])
