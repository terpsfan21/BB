import json
from pathlib import Path
import tempfile
import unittest

from src.track_record import gap_cuts, torvik_bias, gap_record, grade_total, log_gap_leans, log_parlay, parlay_record, v1_leans


class TrackRecordTests(unittest.TestCase):
    def test_totals_are_graded_at_the_actual_price(self):
        self.assertEqual(grade_total("Over", 140.5, 150, -110), ("W", 0.909))
        self.assertEqual(grade_total("Under", 140.5, 150, 105), ("L", -1.0))
        self.assertEqual(grade_total("Under", 150, 150, -110), ("P", 0.0))
        self.assertEqual(grade_total("Under", 151, 150, None)[1], 0.909)        # missing price: -110

    def test_only_the_earliest_prospective_flagged_lean_counts(self):
        base = {"muid": "g", "game_date": "2026-12-09", "team1_away": "A", "team2_home": "H", "espn_id": "1",
                "tip_utc": "2026-12-10T00:00:00Z"}
        predictions = [base | {"kind": "prospective", "run_ts_utc": "2026-12-09T10:00:00Z", "signal": "-2.0"},
                       base | {"kind": "prospective", "run_ts_utc": "2026-12-09T21:00:00Z", "signal": "2.5"},
                       base | {"kind": "reconstruction", "run_ts_utc": "2026-12-01T00:00:00Z", "signal": "3.0"},
                       base | {"muid": "small", "kind": "prospective", "run_ts_utc": "2026-12-09T10:00:00Z", "signal": "1.0"},
                       base | {"muid": "late", "kind": "prospective", "run_ts_utc": "2026-12-10T00:30:00Z", "signal": "4.0"}]
        post = {"1": {"open_total": 145.5, "open_over": -110, "open_under": -105, "close_total": 143.5,
                      "close_over": -110, "close_under": -115}}
        quotes = [{"gid": "g", "book": "FanDuel", "mkt": "total", "pt": 146.5, "p1": -112, "p2": -108, "first": "2026-12-09T09:00:00Z"},
                  {"gid": "g", "book": "FanDuel", "mkt": "total", "pt": 144.5, "p1": -110, "p2": -110, "first": "2026-12-09T12:00:00Z"},
                  {"gid": "g", "book": "FanDuel", "mkt": "total", "pt": 139.5, "p1": -110, "p2": -110, "first": "2026-12-10T00:10:00Z"}]
        out = v1_leans(predictions, post, {"g": 144, "small": 150, "late": 150}, quotes)
        self.assertEqual(len(out["bets"]), 1)
        bet = out["bets"][0]
        self.assertEqual((bet["side"], bet["signal"]), ("Under", -2.0))
        self.assertEqual((bet["dk_open"]["result"], bet["dk_close"]["result"]), ("W", "L"))
        self.assertEqual(bet["clv"], 2.0)                                       # the line fell toward the under
        self.assertEqual(bet["fanduel"]["line"], 144.5)                          # first quote after the lean, before tip
        self.assertEqual(out["summary"]["dk_open"]["units"], 0.95)

    def test_parlay_log_keeps_the_first_afternoon_pick_and_grades_it(self):
        legs = [{"gid": "a", "team": "H1", "opponent": "A1", "tip_utc": "2026-12-10T00:00:00Z", "american": -200, "probability": 0.7},
                {"gid": "b", "team": "A2", "opponent": "H2", "tip_utc": "2026-12-10T01:00:00Z", "american": -150, "probability": 0.65}]
        pick = {"date": "2026-12-09", "book": "FanDuel", "american": 120, "probability": 0.45, "ev": 0.05, "legs": legs}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.csv"
            self.assertTrue(log_parlay(path, pick, "2026-12-09T15:00:00Z"))      # 10 AM ET: before noon
            self.assertFalse(log_parlay(path, pick, "2026-12-09T16:00:00Z"))     # unchanged: not repeated
            later = dict(pick, american=110, legs=[legs[0], dict(legs[1], gid="c", team="H3")])
            self.assertTrue(log_parlay(path, later, "2026-12-09T18:00:00Z"))     # 1 PM ET: the official pick
            self.assertTrue(log_parlay(path, pick, "2026-12-09T20:00:00Z"))
            pending = parlay_record(path, {"a": ("A1", "H1", 60, 70)})
            self.assertEqual((pending["picks"][0]["american"], pending["picks"][0]["result"]), (110.0, None))
            won = parlay_record(path, {"a": ("A1", "H1", 60, 70), "c": ("A3", "H3", 50, 80)})
            self.assertEqual((won["picks"][0]["result"], won["picks"][0]["units"], won["summary"]["wins"]), ("W", 1.1, 1))
            lost = parlay_record(path, {"a": ("A1", "H1", 80, 70)})
            self.assertEqual((lost["picks"][0]["result"], lost["summary"]["units"]), ("L", -1.0))   # one lost leg settles it

    def test_gap_leans_are_logged_once_before_tip_and_graded_at_the_logged_line(self):
        game = {"gid": "g", "date": "2026-12-09", "tip_utc": "2026-12-10T00:00:00Z", "away": "A", "home": "H", "t_total": 150.0}
        small = dict(game, gid="s", t_total=146.0)
        quotes = [{"gid": gid, "book": "FanDuel", "mkt": "total", "pt": 145.5, "p1": -110, "p2": -112,
                   "first": "2026-12-09T18:00:00Z", "last": "2026-12-09T19:55:00Z"} for gid in ("g", "s")]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gap.csv"
            self.assertEqual(log_gap_leans(path, [game, small], quotes, "2026-12-09T21:00:00Z"), 0)   # quote too old
            self.assertEqual(log_gap_leans(path, [game, small], quotes, "2026-12-09T20:00:00Z"), 2)
            moved = [dict(quotes[0], pt=148.5, first="2026-12-09T21:00:00Z", last="2026-12-09T21:05:00Z")]
            self.assertEqual(log_gap_leans(path, [dict(game, t_total=140.0)], moved, "2026-12-09T21:06:00Z"), 0)   # never re-logged
            self.assertEqual(log_gap_leans(path, [dict(game, gid="late")], [dict(quotes[0], gid="late", last="2026-12-10T00:04:00Z")],
                                           "2026-12-10T00:05:00Z"), 0)                               # after tip
            self.assertEqual(gap_record(path, {}, quotes)["pending"], 1)
            out = gap_record(path, {"g": 147, "s": 160}, quotes + moved)
            self.assertEqual(len(out["bets"]), 1)                                                     # the 0.5-point gap is no lean
            bet = out["bets"][0]
            self.assertEqual((bet["side"], bet["gap"], bet["fanduel"]["result"], bet["fanduel"]["units"]), ("Over", 4.5, "W", 0.909))
            self.assertEqual((bet["close_line"], bet["clv"]), (148.5, 3.0))

    def test_the_cut_rises_on_the_side_torviks_running_miss_inflates(self):
        games = [("2026-11-%02d" % (1 + i % 28), 140.0, 143.0) for i in range(300)] + [("2026-12-09", 140.0, 200.0)]
        self.assertEqual(torvik_bias(games, "2026-12-09"), 3.0)                  # the Dec 9 game is not used on Dec 9
        self.assertEqual(torvik_bias(games[:50], "2026-12-09"), 0.0)             # too few games: no adjustment
        self.assertEqual((gap_cuts(3.0), gap_cuts(-2.0), gap_cuts(0.0)), ((1.5, 4.5), (3.5, 1.5), (1.5, 1.5)))
        game = {"date": "2026-12-09", "tip_utc": "2026-12-10T00:00:00Z", "away": "A", "home": "H"}
        slate = [dict(game, gid="u3", t_total=142.0), dict(game, gid="u5", t_total=140.0), dict(game, gid="o2", t_total=147.0)]
        quotes = [{"gid": g["gid"], "book": "FanDuel", "mkt": "total", "pt": 145.0, "p1": -110, "p2": -110,
                   "first": "2026-12-09T19:00:00Z", "last": "2026-12-09T19:59:00Z"} for g in slate]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gap.csv"
            log_gap_leans(path, slate, quotes, "2026-12-09T20:00:00Z", bias=3.0)
            out = gap_record(path, {"u3": 150, "u5": 150, "o2": 150}, quotes)
            self.assertEqual({b["gid"]: b["side"] for b in out["bets"]}, {"u5": "Under", "o2": "Over"})   # a 3-point under gap no longer counts


if __name__ == "__main__":
    unittest.main()


def test_spread_leans_grade_the_backed_side_at_fanduel_prices():
    from track_record import grade_spread, spread_leans
    assert grade_spread(True, -3.5, 70, 75, -110) == ("W", 0.909)      # home -3.5 wins by 5
    assert grade_spread(False, -3.5, 70, 73, -105)[0] == "W"           # visitor +3.5 loses by 3
    assert grade_spread(True, -3.0, 70, 73, -110) == ("P", 0.0)
    rows = [
        {"muid": "g1", "kind": "prospective", "run_ts_utc": "2026-12-09T15:00:00Z", "tip_utc": "2026-12-09T23:00:00Z",
         "signal": "-1.4", "game_date": "2026-12-09", "team1_away": "A", "team2_home": "B"},
        {"muid": "g1", "kind": "prospective", "run_ts_utc": "2026-12-09T20:00:00Z", "tip_utc": "2026-12-09T23:00:00Z",
         "signal": "0.2", "game_date": "2026-12-09", "team1_away": "A", "team2_home": "B"},      # later run is ignored
        {"muid": "g2", "kind": "prospective", "run_ts_utc": "2026-12-09T15:00:00Z", "tip_utc": "2026-12-09T23:00:00Z",
         "signal": "0.6", "game_date": "2026-12-09", "team1_away": "C", "team2_home": "D"},      # below the threshold
        {"muid": "g3", "kind": "reconstruction", "run_ts_utc": "2026-12-09T15:00:00Z", "tip_utc": "2026-12-08T23:00:00Z",
         "signal": "2.0", "game_date": "2026-12-08", "team1_away": "E", "team2_home": "F"},      # never counts
    ]
    quotes = [
        {"gid": "g1", "book": "FanDuel", "mkt": "spread", "pt": -6.5, "p1": -110, "p2": -110,
         "first": "2026-12-09T14:00:00Z", "last": "2026-12-09T18:00:00Z"},
        {"gid": "g1", "book": "FanDuel", "mkt": "spread", "pt": -8.5, "p1": -112, "p2": -108,
         "first": "2026-12-09T18:02:00Z", "last": "2026-12-09T22:50:00Z"},
    ]
    record = spread_leans(rows, {"g1": (70, 77)}, quotes)
    assert [b["gid"] for b in record["bets"]] == ["g1"]
    bet = record["bets"][0]
    assert bet["team"] == "A" and bet["fd_first"]["line"] == 6.5 and bet["fd_last"]["line"] == 8.5
    assert bet["fd_first"]["result"] == "L" and bet["fd_last"]["result"] == "W"     # lost by 7: +6.5 loses, +8.5 wins
    assert record["summary"]["fd_last"]["wins"] == 1 and record["pending"] == 0


def test_ev_flags_scan_every_saved_quote_before_tip():
    from track_record import ev_record, fd_ev_flags, log_ev_flags, no_vig
    assert abs(no_vig(-110, -110) - 0.5) < 1e-9
    assert no_vig(1000, -2000) < (1 / 11) / (1 / 11 + 20 / 21)          # long shots are not overstated
    now = "2026-12-09T22:00:00Z"
    slate = [{"gid": g, "date": "2026-12-09", "away": "A", "home": "B", "tip_utc": "2026-12-10T00:00:00Z"} for g in ("g1", "g2", "g3")]
    def q(gid, book, mkt, pt, p1, p2, first="2026-12-09T20:00:00Z", last="2026-12-09T21:58:00Z"):
        return {"gid": gid, "book": book, "mkt": mkt, "pt": pt, "p1": p1, "p2": p2, "first": first, "last": last, "src": "PropLine"}
    quotes = [q("g1", "FanDuel", "total", 140.5, -110, -110), q("g1", "Pinnacle", "total", 140.5, -125, 105, first="2026-12-09T20:30:00Z"),
              q("g1", "Pinnacle", "total", 140.5, -130, 110, first="2026-12-09T21:00:00Z"),                       # later, bigger edge: not the first
              q("g2", "FanDuel", "total", 140.5, -110, -110), q("g2", "Pinnacle", "total", 141.5, -125, 105),     # different line
              q("g3", "FanDuel", "spread", -3.5, -110, -110),
              q("g3", "Pinnacle", "spread", -3.5, 105, -125, first="2026-12-09T18:00:00Z", last="2026-12-09T19:00:00Z"),   # never live together
              q("g3", "Pinnacle", "spread", -3.5, 105, -125, first="2026-12-10T00:10:00Z", last="2026-12-10T00:20:00Z")]   # after tip
    flags = fd_ev_flags(slate, quotes, now)
    assert [(f["gid"], f["side"], f["logged_utc"]) for f in flags] == [("g1", "Over", "2026-12-09T20:30:00Z")] and flags[0]["ev"] > 0.015
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "flags.csv"
        assert log_ev_flags(path, flags) == 1 and log_ev_flags(path, flags) == 0      # logged once
        pending = ev_record(path, {}, quotes)
        assert pending["pending"] == 1 and "close_ev_pct" not in pending["bets"][0]
        done = ev_record(path, {"g1": (75, 70)}, quotes)
        assert done["summary"]["wins"] == 1 and done["bets"][0]["close_ev_pct"] > 1.5
