import datetime as dt
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.daily_parlay import daily_parlay
from src.export_hub import fetch_propline
from src.poll_propline import INJURY_INTERVAL, INTERVAL, pause_until


class PropLineDailyTests(unittest.TestCase):
    def test_combined_request_saves_all_three_markets(self):
        event = {"id": "game", "away_team_key": "away", "home_team_key": "home",
                 "away_team": "Away", "home_team": "Home", "commence_time": "2026-12-10T20:00:00Z"}
        markets = [
            {"key": "totals", "outcomes": [{"name": "Over", "point": 145, "price": -110},
                                         {"name": "Under", "point": 145, "price": -110}]},
            {"key": "spreads", "outcomes": [{"side": "home", "point": -5, "price": -110},
                                           {"side": "away", "point": 5, "price": -110}]},
            {"key": "h2h", "outcomes": [{"name": "Home", "price": -210}, {"name": "Away", "price": 180}]},
        ]
        event["bookmakers"] = [{"key": "fanduel", "markets": [m | {"line_type": "main"} for m in markets]}]
        response = io.BytesIO(json.dumps([event]).encode())
        response.headers = {"X-Daily-Remaining": "999"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.export_hub.PL_DIR", directory), \
                 patch("src.export_hub.utc_now", return_value="2026-12-10T19:00:00Z"), \
                 patch("src.export_hub.urllib.request.urlopen", return_value=response) as http:
                count, _ = fetch_propline(root / "daily")
                http.assert_called_once()
                self.assertIn("markets=spreads,totals,h2h", http.call_args.args[0].full_url)
            self.assertEqual(count, 3)
            with gzip.open(root / "daily/2026-12-10.csv.gz", "rt") as stream:
                text = stream.read()
            self.assertIn(",spread,-5,-110,-110,", text)
            self.assertIn(",moneyline,0,-210,180,", text)

    def test_quota_reserve_and_retry(self):
        now = dt.datetime(2026, 12, 9, 23, 0, tzinfo=dt.timezone.utc).timestamp()
        reset = now + 3600
        self.assertEqual(86400 // INTERVAL + 86400 // INJURY_INTERVAL, 816)
        self.assertEqual(pause_until({"X-Daily-Remaining": "41"}, now), 0)
        self.assertEqual(pause_until({"X-Daily-Remaining": "40", "X-Daily-Reset": str(int(reset))}, now),
                         reset + 1)
        self.assertEqual(pause_until({"Retry-After": "150"}, now, 429), now + 150)

    def test_parlay_uses_one_book_and_current_distinct_games(self):
        date, now = "2026-12-09", "2026-12-09T20:00:00Z"
        slate = [{"gid": str(i), "date": date, "tip_utc": "2026-12-09T21:00:00Z",
                  "home": f"H{i}", "away": f"A{i}", "t_home_wp": 83, "t_away_wp": 17} for i in range(3)]
        quotes = [{"gid": str(i), "book": "FanDuel", "mkt": "moneyline", "last": "2026-12-09T19:59:00Z",
                   "p1": -400, "p2": 325} for i in range(3)]
        pick = daily_parlay(slate, quotes, now, date)
        self.assertEqual(pick["american"], -105)
        self.assertEqual({leg["gid"] for leg in pick["legs"]}, {"0", "1", "2"})
        self.assertGreater(pick["ev"], 0)
        self.assertTrue(all(leg["ev"] >= 0 for leg in pick["legs"]))
        filler = dict(slate[0], gid="9", t_home_wp=99.5, t_away_wp=0.5)
        short = {"gid": "9", "book": "FanDuel", "mkt": "moneyline", "last": "2026-12-09T19:59:00Z", "p1": -30000, "p2": 5000}
        self.assertNotIn("9", {leg["gid"] for leg in daily_parlay(slate + [filler], quotes + [short], now, date)["legs"]})
        slate[0]["t_home_wp"] = 70          # -400 at 70% is a losing price: that leg, and so the parlay, drops out
        self.assertIsNone(daily_parlay(slate, quotes, now, date))
        slate[0]["t_home_wp"] = 83
        quotes[2]["book"] = "BetMGM"
        self.assertIsNone(daily_parlay(slate, quotes, now, date))
        quotes[2].update(book="FanDuel", last="2026-12-09T19:40:00Z")
        self.assertIsNone(daily_parlay(slate, quotes, now, date))
