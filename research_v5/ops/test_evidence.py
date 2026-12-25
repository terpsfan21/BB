"""No service, credentials, production files or provider connections."""
import csv
import gzip
import io
import json
import os
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from .__main__ import main
from .evidence import END, HEADER, compare, host, window

SECRET = "must-not-appear"
NOW = datetime(2027, 2, 1, 0, 0, 1, tzinfo=timezone.utc)


class EvidenceTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "source"
        self.dst = self.base / "recovered"
        self.table = self.base / "locks"
        self.root.mkdir()
        (self.root / "availability").mkdir()
        (self.root / "daily").mkdir()
        self.polls = self.root / "quote_polls.txt"
        self.times = [(NOW - timedelta(seconds=120*i)).isoformat()
                      for i in range(720, -1, -1)]
        self.polls.write_text("\n".join(self.times) + "\n")
        self.state = self.root / "collector_state.json"
        self.state.write_text(json.dumps(dict(odds_slot=int(NOW.timestamp()//120),
                                              injuries_slot=int(NOW.timestamp()//900),
                                              pause_until=0, ignored=SECRET)))
        (self.root / "availability" / "injuries_latest.json").write_text(
            json.dumps(dict(captured_utc=NOW.isoformat(), players=[SECRET])))
        lock = self.root / "collector.lock"
        lock.touch()
        st = lock.stat()
        key = f"{os.major(st.st_dev):x}:{os.minor(st.st_dev):x}:{st.st_ino}"
        self.table.write_text(f"4: FLOCK ADVISORY WRITE 200 {key} 0 EOF\n")
        self.legacy = self.root / "quotes.csv"
        with self.legacy.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerow([self.times[0], SECRET, "a", "h", "", "DraftKings", "total",
                             "155", "-110", "-110", ""])
        self.daily = self.root / "daily" / "2027-02-01.csv.gz"
        with gzip.open(self.daily, "wt", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerow([self.times[-1], "id", "a", "h", "", "BetMGM", "total",
                             "152", "100", "-115", ""])
        shutil.copytree(self.root, self.dst)

    def inspect(self, now=NOW):
        with patch("research_v5.ops.evidence.shutil.disk_usage",
                   return_value=SimpleNamespace(free=9000000)):
            return host(self.root, now, self.table)

    def test_clean_fixture(self):
        r = self.inspect()
        self.assertTrue(r["checks_passed"])
        self.assertEqual(r["previous_utc_day"]["occupied"], 720)
        self.assertNotIn(SECRET, json.dumps(r))

    def test_slots(self):
        self.assertTrue(window(set(range(713)), 720)["meets_target"])
        self.assertFalse(window(set(range(712)), 720)["meets_target"])
        self.assertEqual(window(set(range(712)), 720)["longest_gap_slots"], 8)

    def test_shutdown_stale_future_and_silence(self):
        self.assertFalse(self.inspect(END)["before_shutdown"])
        self.assertFalse(self.inspect(NOW + timedelta(seconds=241))["local_checks"]["recent_poll"])
        self.assertFalse(self.inspect(NOW - timedelta(seconds=1))["local_checks"]["recent_poll"])
        self.assertEqual(self.inspect(NOW + timedelta(days=1))["previous_utc_day"]["occupied"], 1)

    def test_lock_pause_and_duplicates(self):
        self.table.write_text("")
        self.assertFalse(self.inspect()["checks_passed"])
        self.state.write_text(json.dumps(dict(pause_until=NOW.timestamp()+1)))
        self.assertFalse(self.inspect()["local_checks"]["pause_clear"])
        self.polls.write_text(self.polls.read_text() + self.times[-1] + "\n")
        self.assertFalse(self.inspect()["local_checks"]["ordered_markers"])

    def test_match_and_same_inode_refusal(self):
        report = compare(self.root, self.dst)
        self.assertTrue(report["checks_passed"])
        self.assertEqual(report["source"]["rows"], 2)
        self.assertNotIn(SECRET, json.dumps(report))
        with self.assertRaises(ValueError):
            compare(self.root, self.root)
        target = self.dst / "quotes.csv"
        target.unlink()
        os.link(self.legacy, target)
        with self.assertRaises(ValueError):
            compare(self.root, self.dst)

    def test_tamper_and_missing_poll(self):
        self.legacy.write_text(self.legacy.read_text().replace("155", "157"))
        self.assertFalse(compare(self.root, self.dst)["checks_passed"])
        (self.dst / "quote_polls.txt").write_text("\n".join(self.times[1:]))
        (self.dst / "quotes.csv").unlink()
        self.assertEqual(compare(self.root, self.dst)["missing_polls"], 1)

    def test_corruption_no_leak(self):
        self.daily.write_bytes(b"broken")
        for args in (["compare", str(self.root), str(self.dst)], [SECRET]):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(args), 1)
            data = json.loads(out.getvalue())
            self.assertFalse(data["activation"])
            self.assertFalse(data["order_capability"])
            self.assertNotIn(SECRET, out.getvalue())
            self.assertNotIn(str(self.root), out.getvalue())

    def test_orphan_quotes(self):
        self.polls.write_text("\n".join(self.times[:-1]))
        with self.assertRaises(ValueError):
            compare(self.root, self.dst)
