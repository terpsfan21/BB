"""Selection, grading and ledger rules for the frozen spread model's forward test."""
import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import spread_forward as SF

T = SF.parse_ts
TIP = "2026-12-16T00:00:00Z"          # 7 pm Eastern on Dec 15


def pred(run, signal, side=None, gid="AB12-15", tip=TIP, kind="prospective", snap=None, **kw):
    side = SF.expected_side(float(signal)) if side is None else side
    return {"model": "frozen_spread_v1", "run_ts_utc": run, "kind": kind, "muid": gid, "game_date": "2026-12-15",
            "team1_away": "A", "team2_home": "B", "tip_utc": tip, "ratings_snapshot": snap or run[:10], "signal": str(signal), "side": side, **kw}


def poll(ts, pt, p1=-110, p2=-110, book_ts=None):
    return {"ts": T(ts), "pt": pt, "p1": p1, "p2": p2, "book_ts": T(book_ts) if book_ts else None}


class Selection(unittest.TestCase):
    def test_original_is_earliest_and_gameday_is_latest_on_game_day(self):
        rows = [pred("2026-12-11T10:23:44Z", -1.158), pred("2026-12-13T10:23:52Z", -0.976),
                pred("2026-12-15T10:23:43Z", -0.974), pred("2026-12-15T21:23:00Z", -0.990)]
        g = SF.select(rows, "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertEqual(g["original"]["signal"], "-1.158")
        self.assertEqual(g["gameday"]["signal"], "-0.99")
        self.assertTrue(SF.qualifies(g["original"]))
        self.assertFalse(SF.qualifies(g["gameday"]))
        self.assertEqual(SF.changes(g), {"changed": True, "entered": False, "left": True, "side_switched": False})

    def test_selection_happens_before_the_threshold(self):
        # the earliest row is a pass, a later row qualifies: the original record stays a pass
        rows = [pred("2026-12-12T10:00:00Z", 0.40), pred("2026-12-15T10:00:00Z", 1.30)]
        g = SF.select(rows, "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertFalse(SF.qualifies(g["original"]))
        self.assertTrue(SF.qualifies(g["gameday"]))
        self.assertTrue(SF.changes(g)["entered"])

    def test_no_rounding_into_qualification(self):
        for s, ok in ((0.9996, False), (-0.9999, False), (1.0, True), (-1.0, True), (0.995, False)):
            g = SF.select([pred("2026-12-15T10:00:00Z", s)], "2026-12-16T08:00:00Z")[0]["AB12-15"]
            self.assertEqual(SF.qualifies(g["original"]), ok, s)

    def test_reconstructions_and_post_tip_rows_never_count(self):
        rows = [pred("2026-12-15T10:00:00Z", 2.0, kind="reconstruction"), pred("2026-12-16T00:00:00Z", 2.0), pred("2026-12-16T03:00:00Z", 2.0)]
        games, quarantined = SF.select(rows, "2026-12-16T08:00:00Z")
        self.assertIsNone(games["AB12-15"]["original"])
        self.assertEqual(quarantined, [])

    def test_gameday_unavailable_when_nothing_logged_on_game_day(self):
        g = SF.select([pred("2026-12-13T10:00:00Z", 1.4)], "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertIsNotNone(g["original"])
        self.assertIsNone(g["gameday"])
        self.assertIsNone(g["preview"])                      # the game is over: not a preview either

    def test_future_game_is_a_preview_not_a_gameday_record(self):
        g = SF.select([pred("2026-12-13T10:00:00Z", 1.4)], "2026-12-14T12:00:00Z")[0]["AB12-15"]
        self.assertIsNone(g["gameday"])
        self.assertEqual(g["preview"]["signal"], "1.4")
        self.assertFalse(g["locked"])

    def test_eastern_date_decides_game_day(self):
        # tip 00:00 UTC Dec 16 is Dec 15 Eastern; a row at 04:30 UTC Dec 15 is still Dec 14 Eastern
        rows = [pred("2026-12-15T04:30:00Z", 1.2), pred("2026-12-15T05:30:00Z", 1.1)]
        g = SF.select(rows, "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertEqual(g["gameday"]["signal"], "1.1")
        self.assertEqual(g["original"]["signal"], "1.2")

    def test_evaluation_time_hides_later_rows_and_locks_at_tip(self):
        rows = [pred("2026-12-15T10:00:00Z", 1.2), pred("2026-12-15T21:00:00Z", 0.2)]
        early = SF.select(rows, "2026-12-15T12:00:00Z")[0]["AB12-15"]
        late = SF.select(rows, "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertEqual(early["gameday"]["signal"], "1.2")
        self.assertFalse(early["locked"])
        self.assertEqual(late["gameday"]["signal"], "0.2")
        self.assertTrue(late["locked"])

    def test_unreadable_times_are_quarantined(self):
        rows = [pred("not a time", 1.5), pred("2026-12-15T10:00:00Z", 1.5, gid="CD12-15", tip="")]
        games, quarantined = SF.select(rows, "2026-12-16T08:00:00Z")
        self.assertEqual(games, {})
        self.assertEqual(sorted(q["reason"] for q in quarantined), ["log time cannot be read", "tip time cannot be verified"])

    def test_logged_side_must_agree_with_signal(self):
        rows = [pred("2026-12-15T10:00:00Z", 1.5, side="team1"), pred("2026-12-15T11:00:00Z", 0.3, side="team2")]
        games, quarantined = SF.select(rows, "2026-12-16T08:00:00Z")
        self.assertIsNone(games["AB12-15"]["original"])
        self.assertEqual(len(quarantined), 2)

    def test_moved_tip_uses_latest_known_tip(self):
        # first logged for a 7 pm tip, later moved to noon the same day: a 1 pm row is now after tip
        rows = [pred("2026-12-14T10:00:00Z", 1.5), pred("2026-12-15T10:00:00Z", 1.4, tip="2026-12-15T17:00:00Z"),
                pred("2026-12-15T18:00:00Z", 0.1, tip="2026-12-15T17:00:00Z")]
        g = SF.select(rows, "2026-12-16T08:00:00Z")[0]["AB12-15"]
        self.assertEqual(g["gameday"]["signal"], "1.4")
        self.assertEqual(g["tip"], T("2026-12-15T17:00:00Z"))

    def test_one_count_per_game_per_record(self):
        rows = [pred(f"2026-12-15T{h:02d}:00:00Z", 1.5) for h in (6, 8, 10, 12)]
        games, _ = SF.select(rows, "2026-12-16T08:00:00Z")
        self.assertEqual(len(games), 1)

    def test_first_gameday_needs_previous_day_verified_snapshot(self):
        rows = [pred("2026-12-15T10:00:00Z", 1.5, snap="2026-12-13"), pred("2026-12-15T12:00:00Z", 1.4, snap="2026-12-14"),
                pred("2026-12-15T21:00:00Z", 1.3, snap="2026-12-14")]
        g = SF.select(rows, "2026-12-16T08:00:00Z", verified_snapshots={"2026-12-14"})[0]["AB12-15"]
        self.assertEqual(g["first_gameday"]["signal"], "1.4")
        g = SF.select(rows, "2026-12-16T08:00:00Z", verified_snapshots={"2026-12-13"})[0]["AB12-15"]
        self.assertIsNone(g["first_gameday"])


class Quotes(unittest.TestCase):
    def test_first_at_or_after_prediction_last_before_tip(self):
        obs = [poll("2026-12-15T09:00:00Z", -3.5), poll("2026-12-15T10:00:00Z", -4.0, -105, -115), poll("2026-12-15T20:00:00Z", -4.5, -112, -108),
               poll("2026-12-15T23:58:00Z", -5.0, -110, -110), poll("2026-12-16T00:00:00Z", -6.0), poll("2026-12-16T00:10:00Z", -7.0)]
        got = SF.pick_quotes(obs, T("2026-12-15T10:00:00Z"), T(TIP), back_home=True)
        self.assertEqual((got["first"]["home_spread"], got["first"]["price"]), (-4.0, -105))
        self.assertEqual((got["last"]["home_spread"], got["last"]["price"]), (-5.0, -110))
        away = SF.pick_quotes(obs, T("2026-12-15T10:00:00Z"), T(TIP), back_home=False)
        self.assertEqual((away["first"]["line"], away["first"]["price"]), (4.0, -115))

    def test_true_poll_time_is_used_not_a_run_edge(self):
        # the same number was on the board before and after the prediction: the quote time is the first poll at/after it
        obs = [poll("2026-12-15T09:58:00Z", -3.5), poll("2026-12-15T10:02:00Z", -3.5), poll("2026-12-15T10:04:00Z", -3.5)]
        got = SF.pick_quotes(obs, T("2026-12-15T10:00:00Z"), T(TIP), True)
        self.assertEqual(got["first"]["ts"], T("2026-12-15T10:02:00Z"))
        self.assertEqual(got["last"]["ts"], T("2026-12-15T10:04:00Z"))

    def test_missing_or_impossible_price_is_flagged_never_defaulted(self):
        for bad in (None, float("nan"), 0, 50, "", 5000):
            got = SF.pick_quotes([poll("2026-12-15T11:00:00Z", -3.5, bad, -110)], T("2026-12-15T10:00:00Z"), T(TIP), True)
            self.assertIn("price_missing", got["first"]["flags"], bad)
            self.assertEqual(SF.grade(True, -3.5, 60, 70, bad), ("W", None))
        self.assertIsNone(SF.payout(None))

    def test_invalid_lines_are_skipped(self):
        obs = [poll("2026-12-15T11:00:00Z", None), poll("2026-12-15T11:02:00Z", 99.5), poll("2026-12-15T11:04:00Z", -3.25), poll("2026-12-15T11:06:00Z", -3.0)]
        got = SF.pick_quotes(obs, T("2026-12-15T10:00:00Z"), T(TIP), True)
        self.assertEqual(got["first"]["home_spread"], -3.0)

    def test_no_quote_in_window(self):
        got = SF.pick_quotes([poll("2026-12-15T09:00:00Z", -3.5), poll("2026-12-16T00:05:00Z", -3.5)], T("2026-12-15T10:00:00Z"), T(TIP), True)
        self.assertIsNone(got["first"])
        self.assertTrue(got["reason"])

    def test_stale_close_and_stale_book_are_flags_only(self):
        got = SF.pick_quotes([poll("2026-12-15T11:00:00Z", -3.5), poll("2026-12-15T22:00:00Z", -4.5, book_ts="2026-12-15T20:00:00Z")],
                             T("2026-12-15T10:00:00Z"), T(TIP), True)
        self.assertEqual(got["last"]["flags"], ["stale_close", "book_stale"])
        self.assertEqual(got["last"]["home_spread"], -4.5)

    def test_grading(self):
        self.assertEqual(SF.grade(True, -3.5, 60, 64, -110), ("W", round(100 / 110, 4)))
        self.assertEqual(SF.grade(True, -4.0, 60, 64, -110), ("P", 0.0))
        self.assertEqual(SF.grade(False, -4.5, 60, 64, 120), ("W", 1.2))
        self.assertEqual(SF.grade(True, -4.5, 60, 64, -105), ("L", -1.0))
        self.assertEqual(SF.grade(False, 3.0, 70, 60, -110), ("W", round(100 / 110, 4)))


class Ledger(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "ledger.csv")
        self.rows = [pred("2026-12-11T10:00:00Z", -1.2), pred("2026-12-15T10:00:00Z", 1.3)]
        self.obs = {"AB12-15": [poll("2026-12-11T12:00:00Z", -2.5, -110, -108), poll("2026-12-15T12:00:00Z", -3.5, -105, -115),
                                poll("2026-12-15T23:50:00Z", -4.5, -112, -108)]}

    def run_at(self, as_of, obs=None, scores=None, rows=None):
        games, _ = SF.select(self.rows if rows is None else rows, as_of)
        return SF.update_ledger(self.path, games, self.obs if obs is None else obs, scores or {}, as_of)[0]

    def test_two_records_are_independent(self):
        led = self.run_at("2026-12-16T05:00:00Z", scores={"AB12-15": (60, 70)})
        a, b = led[("AB12-15", "original")], led[("AB12-15", "gameday")]
        self.assertEqual((a["side"], a["first_home_spread"], a["first_price"], a["first_result"]), ("team1", -2.5, -108.0, "L"))
        self.assertEqual((b["side"], b["first_home_spread"], b["first_price"], b["first_result"]), ("team2", -3.5, -105.0, "W"))
        self.assertEqual((a["last_home_spread"], b["last_home_spread"]), (-4.5, -4.5))
        self.assertEqual(a["clv_points"], -2.0)             # took +2.5, closed +4.5: lost two points to the close
        self.assertEqual(b["clv_points"], 1.0)

    def test_results_survive_a_shorter_quote_window_and_rebuilds(self):
        first = self.run_at("2026-12-16T05:00:00Z", scores={"AB12-15": (60, 70)})
        snapshot = {k: dict(v) for k, v in first.items()}
        for obs in ({}, {"AB12-15": [poll("2026-12-15T23:50:00Z", -9.5)]}):
            again = self.run_at("2026-12-25T05:00:00Z", obs=obs, scores={"AB12-15": (60, 70)})
            self.assertEqual({k: dict(v) for k, v in SF.read_ledger(self.path).items()}, {k: {f: str(x) for f, x in v.items()} for k, v in snapshot.items()} | {})
            self.assertEqual(len(again), 2)

    def test_locked_quotes_do_not_change_before_the_score_arrives(self):
        self.run_at("2026-12-16T01:00:00Z")                                   # tip has passed, no score yet
        led = self.run_at("2026-12-17T01:00:00Z", obs={}, scores={"AB12-15": (60, 70)})
        b = led[("AB12-15", "gameday")]
        self.assertEqual((b["status"], b["first_home_spread"], b["first_result"]), ("settled", "-3.5", "W"))

    def test_original_prediction_and_first_quote_are_never_replaced(self):
        self.run_at("2026-12-12T00:00:00Z")
        rows = [pred("2026-12-10T10:00:00Z", 2.0)] + self.rows                 # an earlier row appears later (should not happen)
        led = self.run_at("2026-12-13T00:00:00Z", rows=rows, obs={"AB12-15": [poll("2026-12-10T12:00:00Z", -9.0)] + self.obs["AB12-15"]})
        a = led[("AB12-15", "original")]
        self.assertEqual((a["pred_run_ts_utc"], a["signal"], a["first_home_spread"]), ("2026-12-11T10:00:00Z", "-1.2", "-2.5"))

    def test_gameday_updates_until_tip(self):
        rows = self.rows + [pred("2026-12-15T21:00:00Z", 0.2)]
        early = self.run_at("2026-12-15T13:00:00Z", rows=rows)
        self.assertEqual(early[("AB12-15", "gameday")]["signal"], "1.3")
        late = self.run_at("2026-12-16T01:00:00Z", rows=rows)
        self.assertEqual((late[("AB12-15", "gameday")]["signal"], late[("AB12-15", "gameday")]["qualifies"]), ("0.2", "0"))

    def test_missing_price_is_counted_not_graded(self):
        obs = {"AB12-15": [poll("2026-12-15T12:00:00Z", -3.5, None, None), poll("2026-12-15T23:50:00Z", -4.5, -112, -108)]}
        led = self.run_at("2026-12-16T05:00:00Z", obs=obs, scores={"AB12-15": (60, 70)}, rows=self.rows[1:])
        card = SF.scorecard(led, "gameday", "first")
        self.assertEqual((card["qualifying"], card["lines_available"], card["prices_missing"], card["settled"]), (1, 1, 1, 0))
        self.assertEqual(SF.scorecard(led, "gameday", "last")["wins"], 1)

    def test_passes_are_kept_and_counted(self):
        led = self.run_at("2026-12-16T05:00:00Z", rows=[pred("2026-12-15T10:00:00Z", 0.3)], scores={"AB12-15": (60, 70)})
        card = SF.scorecard(led, "original", "first")
        self.assertEqual((card["predictions"], card["qualifying"], card["settled"]), (1, 0, 0))


class HubViews(unittest.TestCase):
    """Both hub views (slate and results) are built from the same selection, so they cannot disagree."""
    def test_slate_and_scorecard_show_the_same_prediction(self):
        d = tempfile.mkdtemp()
        rows = [pred("2026-12-11T10:00:00Z", -1.2), pred("2026-12-15T10:00:00Z", 1.3),
                pred("2026-12-15T10:00:00Z", 0.4, gid="CD12-15"), pred("2026-12-15T10:00:00Z", 1.6, gid="EF12-18", tip="2026-12-19T00:00:00Z")]
        obs = {"AB12-15": [poll("2026-12-11T12:00:00Z", -2.5, -110, -108), poll("2026-12-15T12:00:00Z", -3.5, -105, -115)]}
        games, quarantined = SF.select(rows, "2026-12-16T05:00:00Z")
        ledger, _ = SF.update_ledger(os.path.join(d, "l.csv"), games, obs, {"AB12-15": (60, 70)}, "2026-12-16T05:00:00Z")
        view = SF.hub_view(ledger, games, quarantined)
        slate = SF.slate_view(games["AB12-15"], "A", "B")
        for record in ("original", "gameday"):
            bet = next(b for b in view["bets"][record] if b["gid"] == "AB12-15")
            self.assertEqual((bet["team"], bet["signal"], bet["logged_utc"]),
                             (slate[record]["team"], slate[record]["signal"], slate[record]["logged_utc"]))
        self.assertEqual((slate["original"]["team"], slate["gameday"]["team"], slate["state"], slate["side_switched"]), ("A", "B", "locked", True))
        self.assertEqual(view["cards"]["original"]["first"]["losses"], 1)
        self.assertEqual(view["cards"]["gameday"]["first"]["wins"], 1)
        self.assertEqual(view["cards"]["gameday"]["first"]["predictions"], 2)        # the pass is counted as a prediction
        preview = SF.slate_view(games["EF12-18"], "E", "F")
        self.assertIsNone(preview["gameday"])
        self.assertEqual((preview["preview"]["signal"], preview["state"]), (1.6, "updating"))
        self.assertEqual(len(view["bets"]["gameday"]), 1)                              # the preview is not in the game-day record


class Matching(unittest.TestCase):
    def test_aliases_connect_feed_spellings(self):
        sched = [("KansasConnecticut12-12", "2026-12-12", "Kansas", "Connecticut")]
        ev = [(1, "kansas", "uconn", "2026-12-13T01:00:00Z")]
        self.assertEqual(SF.match_events(ev, sched, {})[1], (None, False))
        self.assertEqual(SF.match_events(ev, sched)[1], ("KansasConnecticut12-12", False))

    def test_swapped_listing_is_detected(self):
        sched = [("DukeKentucky12-12", "2026-12-12", "Duke", "Kentucky")]
        self.assertEqual(SF.match_events([(1, "kentucky", "duke", "2026-12-12T20:00:00Z")], sched)[1], ("DukeKentucky12-12", True))


if __name__ == "__main__":
    unittest.main()
