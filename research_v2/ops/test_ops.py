"""Unit tests use fixtures, historical smoke uses the optional pinned BB data."""
import json
from pathlib import Path
from sqlite3 import IntegrityError
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import pandas as pd
import numpy as np
from .inputs import utc, offers, prior_boxes, assemble
from .policy import START, UNBLIND, reject, risk, evaluate, payout
from .journal import DEFAULT_MODEL, database, save, capture, verify, freeze, run
from .monitor import release, health

NOW = utc("2026-12-23T16:49:00Z")


def observed():
    return pd.Series(dict(open_total=140.5,total=140.5,over_odds=-110.,under_odds=-110.,
                         obs=NOW-pd.Timedelta(minutes=4), book_last_update=np.nan,
                         tip=NOW+pd.Timedelta(hours=1), min_boxes=8, ratings_ok=True))


def sample_model():
    return dict(open_cal=dict(intercept=0.,slope=.1),
                uncertainty=dict(open=dict(q05=-27.,q95=29.,q10=-19.,q90=22.,
                                           integer_push=.03, calibration_cov=[[.0001,0],[0,.00001]])))


def quote_rows():
    return pd.DataFrame(dict(obs_ts_utc=["2026-12-23T16:45:00Z","2026-12-23T16:50:00Z"],
                             provider=["Draft Kings","DraftKings"],observed="pre_tip",source="espn",
                             espn_id="X", total=[140.5,155.5], over_odds=-110., under_odds=-110.,
                             open_total=140.5, book_last_update=np.nan))


class TestOps(unittest.TestCase):
    def test_unzoned_time_rejected(self):
        with self.assertRaises(ValueError):
            utc("2026-12-23 16:49")

    def test_late_correction_not_visible(self):
        q = quote_rows()
        self.assertEqual(offers(q,NOW).iloc[0].total,140.5)
        self.assertEqual(offers(q,NOW+pd.Timedelta(minutes=5)).iloc[0].total,155.5)
        q["observed"]="post_game"
        self.assertTrue(offers(q,NOW).empty)

    def test_deadlines_and_prices(self):
        row = observed()
        self.assertIsNone(reject(row,NOW,NOW-pd.Timedelta(hours=2)))
        self.assertEqual(reject(row,NOW,NOW),"WAITING_FOR_QUOTE")
        self.assertEqual(reject(row,row.tip,NOW-pd.Timedelta(hours=2)),"BAD_TIMING")
        self.assertEqual(reject(row,NOW+pd.Timedelta(minutes=12),row.obs),"OLD_OBSERVATION")
        row.over_odds=0
        self.assertEqual(reject(row,NOW,row.obs),"INVALID_PRICE")
        self.assertAlmostEqual(payout(120),1.2)
        self.assertAlmostEqual(payout(-110),100/110)

    def test_moving_line_is_sensitivity_only(self):
        row = observed()
        f = pd.Series(dict(predicted_total=147.,close_p=.52,open_p=.65))
        s = risk(sample_model(),f,row)
        self.assertEqual(s["paper_side"],"OVER")
        self.assertEqual(s["stake"],0)
        self.assertAlmostEqual(s["p_over"]+s["p_under"],1.)
        self.assertAlmostEqual(s["fair_decimal_over"],1/s["p_over"])
        row.total=141.
        s = risk(sample_model(),f,row)
        self.assertEqual(s["paper_side"],"PASS")
        self.assertAlmostEqual(s["p_push"]+s["p_under"]+s["p_over"],1.)
        self.assertAlmostEqual(s["ev_over"],s["p_over"]*(100/110)-s["p_under"])
        self.assertEqual(risk({},f,row)["reason"],"NO_UNCERTAINTY")

    def test_boxes_only_when_both_sides_known(self):
        from ..features import BOX
        b = pd.DataFrame(dict(espn_id=["1","1","1","2","2"],team_id=["A","B","A","A","B"],
                              opp_id=["B","A","B","B","A"], periods=2, neutral=0,
                              home_away=["away","home","away","away","home"],
                              obs_ts_utc=["2026-12-22T02:00:00Z","2026-12-22T02:00:00Z",
                                          "2026-12-23T18:00:00Z","2026-12-23T01:00:00Z",
                                          "2026-12-23T01:00:00Z"],
                              date=["2026-12-21"]*3+["2026-12-23"]*2))
        for name in BOX:
            b["to_total" if name=="to" else name]=5.
        b.loc[2,"pts"]=99.
        game=prior_boxes(b,pd.Timestamp("2026-12-23"),NOW,["A","B"])
        self.assertEqual(len(game),1)
        self.assertEqual(game.iloc[0].t1_pts,5.)
        self.assertTrue(prior_boxes(b.iloc[:1],pd.Timestamp("2026-12-23"),NOW,["A","B"]).empty)

    def test_prior_receipt_required(self):
        with TemporaryDirectory() as tmp:
            c=database(Path(tmp)/"r.sqlite")
            a=dict(source_date="2026-12-23",ratings_sha256="a",deadline_utc=NOW.isoformat())
            with self.assertRaises(ValueError):
                capture(c,a,NOW)
            t=NOW-pd.Timedelta(hours=2)
            self.assertEqual(capture(c,a,t),t)
            self.assertEqual(capture(c,a,NOW),t)
            a["ratings_sha256"]="different"
            with self.assertRaises(ValueError):
                capture(c,a,NOW)
            c.close()

    def test_locked_first_only_and_warmup_separate(self):
        with TemporaryDirectory() as tmp:
            c=database(Path(tmp)/"r.sqlite")
            a=dict(event="X",scored=True,entry_is_opener=True,move=1.,reason="OK")
            self.assertEqual(save(c,NOW,{},[a],NOW-pd.Timedelta(days=1)),1)
            self.assertEqual(save(c,START,{},[a],NOW),0)
            self.assertEqual(health(c)["locked_events"],0)
            a["event"]="Y"
            self.assertEqual(save(c,START,{},[a],NOW),1)
            self.assertEqual(health(c)["locked_events"],1)
            with self.assertRaises(IntegrityError):
                c.execute("DELETE FROM locked")
            with patch("pandas.Timestamp.now",return_value=START):
                with self.assertRaises(ValueError):
                    release(c,Path(tmp))
            c.close()

    def test_manifest_rejects_modified_map(self):
        if not DEFAULT_MODEL.exists():
            self.skipTest("Requires the bundled model")
        with TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            (tmp/"processed").mkdir()
            file = tmp/"processed/team_map.csv"
            file.write_text("team,espn_team_id\nA,1\n")
            c=database(tmp/"r.sqlite")
            with patch("pandas.Timestamp.now",return_value=NOW):
                freeze(c,tmp,DEFAULT_MODEL)
            self.assertEqual(verify(c,tmp,DEFAULT_MODEL),NOW)
            file.write_text("team,espn_team_id\nA,2\n")
            with self.assertRaises(ValueError):
                verify(c,tmp,DEFAULT_MODEL)
            c.close()

    def test_release_uses_entry_not_opener(self):
        # Artificial ledger and fixture files test arithmetic only.
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            c=database(root/"run.sqlite")
            (root/"forward").mkdir()
            rec=dict(event="X",scored=True,entry_is_opener=False,move=1.,reason="PASS",
                     tip="2027-01-03T18:00:00Z",predicted_close=139.,line=142.,open_total=138.,
                     predicted_total=140.,open_p=.53,pi90=[113.,167.],paper_side="PASS")
            save(c,START,{},[rec],NOW)
            (root/"forward/lines.csv").write_text(
                "source,espn_id,provider,observed,obs_ts_utc,close_total\n"
                "espn,X,DraftKings,post_game,2027-01-04T01:00:00Z,141.\n"
                "espn,X,DraftKings,post_game,2027-04-20T01:00:00Z,135.\n")
            (root/"forward/finals_espn.csv").write_text(
                "espn_id,obs_ts_utc,away_pts,home_pts,status\n"
                "X,2027-01-04T02:00:00Z,71,70,STATUS_FINAL\n")
            with patch("pandas.Timestamp.now",return_value=UNBLIND):
                r=release(c,root)
                self.assertEqual(r["primary_vs_entry_mae_delta"]["estimate"],1.)
                self.assertEqual(r["secondary_opener_mae_delta"]["estimate"],-1.)
                self.assertEqual(r["paper_roi"]["n"],0)
                self.assertEqual(r["pi90_coverage"]["estimate"],1.)
                self.assertEqual(r,release(c,root))
            c.close()

    def test_historical_integration(self):
        root=Path("data")
        if not (root/"forward/ratings_current/20261223T1023Z.json.gz").exists():
            self.skipTest("Historical smoke needs the pinned BB morning ratings copy")
        p,x,a=assemble(root,NOW)
        rows=evaluate(p,x,json.loads(DEFAULT_MODEL.read_text()),NOW,
                      utc(a["request_minute"])+pd.Timedelta(minutes=5))
        self.assertGreater(len(rows),0)
        self.assertTrue(any(r["scored"] for r in rows))
        self.assertTrue(all(r["stake"]==0 for r in rows))
        self.assertTrue(all(utc(r["tip"])>NOW for r in rows))
        json.dumps(rows,allow_nan=False)
        # Exercise real reader and append-only path under a temporary development clock.
        with TemporaryDirectory() as tmp:
            c=database(Path(tmp)/"smoke.sqlite")
            with patch("pandas.Timestamp.now",return_value=utc("2026-12-23T10:00:00Z")):
                freeze(c,root,DEFAULT_MODEL)
            with patch("pandas.Timestamp.now",return_value=utc("2026-12-23T10:31:00Z")):
                self.assertEqual(run(c,root,DEFAULT_MODEL)["new"],0)
            with patch("pandas.Timestamp.now",return_value=NOW):
                self.assertGreater(run(c,root,DEFAULT_MODEL)["new"],0)
            with patch("pandas.Timestamp.now",return_value=NOW+pd.Timedelta(seconds=1)):
                self.assertEqual(run(c,root,DEFAULT_MODEL)["new"],0)
            self.assertEqual(health(c)["locked_events"],0)
            c.close()


if __name__=="__main__":
    unittest.main()

