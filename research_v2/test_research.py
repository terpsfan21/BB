"""Invariant tests for model inputs and chronological estimation."""
import unittest
import json

import pandas as pd
import numpy as np
from pandas.testing import assert_frame_equal
from .history import ROOT, M
from .features import design
from .forward import original,quotes
from .estimator import score, expanding
from .evaluate import ledger, stats, decisions, boot
from .run import verify_inputs


class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        g=pd.read_parquet(ROOT/"data/processed/games.parquet")
        cls.g=g[g.season==2026].sort_values("date").iloc[:600].reset_index(drop=True)
        cls.model=json.loads((ROOT/"research_v2/artifacts/model.json").read_text())

    def test_input_fingerprints(self):
        verify_inputs()

    def test_current_and_future_results_excluded(self):
        g=self.g.copy()
        orig,_=design(g)
        date=g.date.iloc[300]
        g.loc[g.date>=date,["t1_pts","t1_fga","t2_pts","poss","close_total","overtimes"]]=np.nan
        after,_=design(g)
        assert_frame_equal(orig[g.date<=date],after[g.date<=date],atol=1e-11)

    def test_slate_invariance_given_prior_history(self):
        g=self.g
        x,_=design(g)
        i=370
        f,_=design(g.loc[(g.date<g.date[i])|(g.index==i)])
        np.testing.assert_allclose(x.iloc[i],f.iloc[-1],atol=1e-10)

    def test_partial_box_not_zero_imputed(self):
        g=self.g.copy()
        g.loc[0,"t1_stl"]=np.nan
        _,ok=design(g)
        self.assertFalse(ok[0])

    def test_reject_duplicate(self):
        with self.assertRaises(ValueError):
            design(pd.concat([self.g,self.g.head(1)]))

    def test_prevent_day_of_rating(self):
        g=self.g.copy()
        g.loc[2,"t1_tm_asof"]=g.date[2]
        with self.assertRaises(ValueError):
            design(g)

    def test_missing_inputs_and_feature_order(self):
        x,_=design(self.g)
        a=score(self.model,x,145.)
        b=score(self.model,x[x.columns[::-1]],145.)
        assert_frame_equal(a,b)
        self.assertTrue(a.open_p.between(0,1).all())
        x.iloc[0,0]=np.nan
        with self.assertRaises(ValueError):
            score(self.model,x,145.)

    def test_temporal_model(self):
        gen=np.random.default_rng(42)
        yr=pd.Series(np.repeat(np.arange(2016,2027),35))
        x=pd.DataFrame(gen.normal(size=(len(yr),6)))
        y=pd.Series(gen.normal(size=len(yr)))
        original_scores=expanding(x,y,yr,"probe")[0]
        y[yr>=2024]=y[yr>=2024]*50
        new=expanding(x,y,yr,"probe")[0]
        np.testing.assert_allclose(original_scores[yr<=2024],new[yr<=2024],equal_nan=True)

    def test_event_before_direction_and_timeout(self):
        p=pd.DataFrame(dict(muid=["x","y","z"],kind=["prospective"]*3,model=["frozen_v1"]*3,
                            espn_id=["1"]*3,signal=[0.,2.,3.],run_ts_utc=[f"2026-12-01T{h}:00Z" for h in (12,13,18)],
                            tip_utc=["2026-12-01T17:00Z"]*3))
        p=original(p)
        self.assertEqual(list(p.signal),[0.])
        q=pd.DataFrame(dict(observed=["pre_tip"]*4,espn_id=["1"]*4,provider=["DraftKings"]*4,
                            obs_ts_utc=[f"2026-12-01T{h}:00Z" for h in (11,12,14,17)],
                            total=[149.,148.,147.,146.],open_total=150.,open_over=-110.,open_under=-110.,
                            over_odds=[-110.,np.nan,-110.,-110.],under_odds=-110.))
        self.assertEqual(list(quotes(p,q).entry),[147.])

    def test_price_push_and_drawdown(self):
        g=pd.DataFrame(dict(date=pd.date_range("2026-01-01",periods=3),open_total=140.,close_total=141.,
              total=[141,140,143],v1=[2.,-2.,-2.],open_over=120.,open_under=-105.))
        r=stats(ledger(g,"open","v1",actual=True))
        self.assertEqual([r[k] for k in ["wins","losses","push"]],[1,1,1])
        self.assertAlmostEqual(r["roi"],.2/3)
        self.assertAlmostEqual(r["dd_units"],1.)
        self.assertEqual(decisions(np.array([.54,.49,.41])).tolist(),[1,0,-1])

    def test_resampling_keeps_week_together(self):
        z=boot([1.,-1.]*6,pd.to_datetime(["2026-01-01","2026-01-02"]*6),B=100)
        np.testing.assert_allclose(z,[0.,0.])

