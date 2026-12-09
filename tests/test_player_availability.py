import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.player_availability import attach_team_reports, normalize_snapshot
from src.poll_propline import INJURY_INTERVAL, INTERVAL, run_due_jobs


class AvailabilityTests(unittest.TestCase):
    def test_status_changes_are_seen_once_and_retain_the_source(self):
        start = "2026-12-09T15:00:00Z"
        change = "2026-12-09T15:15:00Z"
        item = {"player_name": "Example Player", "player_id": "example", "team": "Maryland Terrapins",
                "status": "Questionable", "status_code": "questionable", "source": "conference_report"}
        old = normalize_snapshot({"players": [item]}, None, start)
        out = item | {"status": "Out", "status_code": "out"}
        current = normalize_snapshot({"players": [out]}, old, change)
        current = normalize_snapshot({"players": [out]}, current, "2026-12-09T15:30:00Z")
        bundle = attach_team_reports(current, {"Maryland", "Maryland Eastern Shore", "Michigan"})
        # Resolve ambiguous display names using a verified team ID when the feed supplies it.
        self.assertEqual(bundle["by_team"], {})
        aliases = {"Maryland Terrapins": {"Maryland"}}
        bundle = attach_team_reports(current, {"Maryland", "Maryland Eastern Shore"}, aliases=aliases)
        self.assertIn("Maryland", bundle["by_team"])
        current["players"][0]["espn_team_id"] = "120"
        bundle = attach_team_reports(current, {"Maryland", "Maryland Eastern Shore"}, {"120": "Maryland"})
        row = bundle["by_team"]["Maryland"][0]
        self.assertEqual(row["observed_change_at"], change)
        self.assertEqual(row["source"], "conference_report")
        self.assertNotIn("Michigan", bundle["by_team"])

    def test_unique_team_name_prefix_matches_mascot(self):
        row = {"team": "Michigan State Spartans", "player_name": "Example", "status": "Out"}
        snapshot = normalize_snapshot({"players": [row]}, None, "2026-12-09T15:00:00Z")
        bundle = attach_team_reports(snapshot, {"Michigan St.", "Michigan"})
        self.assertEqual(list(bundle["by_team"]), ["Michigan St."])

    def test_injury_request_shares_the_odds_quota_reserve(self):
        now = dt.datetime(2026, 12, 9, 22, tzinfo=dt.timezone.utc).timestamp()
        odds = Mock(return_value=(3, {"X-Daily-Remaining": "40"}))
        injuries = Mock(return_value=(2, {"X-Daily-Remaining": "39"}))
        jobs = (("odds", INTERVAL, odds, "daily"), ("injuries", INJURY_INTERVAL, injuries, "availability"))
        with tempfile.TemporaryDirectory() as temp, patch("src.poll_propline.time.time", return_value=now):
            root = Path(temp)
            run_due_jobs(root, root / "state.json", {}, jobs)
        odds.assert_called_once()
        injuries.assert_not_called()
