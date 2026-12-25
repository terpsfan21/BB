"""Regression tests. The last group runs after rebuilding the private audit tables."""
import numpy as np
import pandas as pd
import unittest
from .fit import OUT, DK, CORE, EXTRA, features, ridge, select
from .score import summarize
from .controls import standardized


class HistoricalAudit(unittest.TestCase):
    def test_no_scoring_inputs(self):
        core = pd.DataFrame(np.ones((2, len(CORE))), columns=CORE)
        extra = pd.DataFrame(np.ones((2, len(EXTRA))), columns=EXTRA)
        line = pd.Series([130.,145.])
        x = features(core,extra,line)
        assert x.shape == (2,80)
        p = features(core.assign(total=0),extra.assign(close_total=220),line)
        pd.testing.assert_frame_equal(x,p)
        a = features(core,extra,line+.5) - x
        assert set(a.columns[(a!=0).any()]) == {"opener","simple_gap","pace_adjusted_gap"}


    def test_grade_changed_direction_and_push(self):
        d = pd.DataFrame(dict(date=pd.date_range("2024-01-20",periods=5),
            open_total=[140.]*5,close_total=[141.,139.,140.,141.,139.], y=[1.,-1.,0.,1.,-1.],
            refit=[1.,-1.,-1.,-1.,1.], total=[141.,139.,140.,144.,139.],
            open_over=[105]*5,open_under=[-125]*5))
        r = summarize(d)
        assert r["acc"] == r["balanced"] == .5
        assert r["mcc"] == 0
        assert r["changed"] == 4 and r["flat"] == 1
        assert r["wins"] == r["losses"] == 2 and r["pushes"] == 1
        np.testing.assert_allclose(r["roi"],(1.05+.8-2)/5,atol=1.e-9)
        np.testing.assert_allclose(r["gain"],-.2,atol=1.e-9)
        d["open_over"] = d["open_under"] = np.nan
        assert np.isnan(summarize(d)["roi"])


    def test_ridge_constant_and_reweighting(self):
        rng = np.random.default_rng(10)
        x = rng.normal(size=(120,5))
        x[:,1] = 1.
        y = rng.normal(size=120)
        p = ridge(x,x,y,.05)
        q = ridge(x,x,y,.05,np.ones(len(y))*17)
        assert np.allclose(p,q)
        np.testing.assert_allclose(p.mean(),y.mean(),atol=1.e-9)
        assert np.allclose(ridge(x,x,y+4.,.05),p+4.)


    def test_current_labels_never_choose_penalty(self):
        rng = np.random.default_rng(101)
        s = pd.DataFrame(dict(season=np.repeat([2016,2017,2018],20),source="mixed",
            date=pd.date_range("2016-01-01",periods=60),y=rng.normal(size=60)))
        x = rng.normal(size=(len(s),4))
        a = select(s,x)
        s.loc[s.season==2018,"y"] = 1.e6
        pd.testing.assert_frame_equal(a,select(s,x))


    def test_common_support_corrects_imbalance(self):
        def data(up,down):
            return pd.DataFrame(dict(y=[1]*up+[-1]*down,refit=1.,warmup_only=1.,
                                     sign=[1]*up+[-1]*down))
        t = standardized(data(7,20),data(20,7),"sign",["sign"])
        assert t["hit_gap"] == 0 and t["hit_24"] == .5


    @unittest.skipIf(not (OUT/"season_sides.csv").exists(), reason="requires private audit")
    def test_historical_replication(self):
        x = pd.read_csv(OUT/"season_sides.csv")
        x = x[x.book.eq(DK)&x.side.eq("both")].set_index(["season","min_move"])
        np.testing.assert_allclose(x.loc[(2024,0),"acc"],2496/4035,atol=1.e-9)
        np.testing.assert_allclose(x.loc[(2026,0),"acc"],2699/3629,atol=1.e-9)
        np.testing.assert_allclose(x.loc[(2024,1),"roi"],.069852908327,atol=1.e-9)
        np.testing.assert_allclose(x.loc[(2026,1),"roi"],.095055590823,atol=1.e-9)
        assert x.loc[(2024,0),"half_both"] == 1380
        assert x.loc[(2026,0),"half_both"] == 4376
        fits = pd.read_csv(OUT/"fits.csv")
        assert (fits.mixed+fits.dk+fits.espn == fits.training).all()
        assert not fits.loc[fits.model.eq("dk_only"),"espn"].any()
        assert not fits.loc[fits.model.eq("espn_only"),"dk"].any()
        assert pd.read_csv(OUT/"replication.csv")["max"].max() < 1.e-9


    @unittest.skipIf(not (OUT/"embargo.csv").exists(), reason="requires embargo diagnostics")
    def test_embargo_positive_control(self):
        results = pd.read_csv(OUT/"embargo.csv")
        assert (results.max_change < 1.e-8).all()
        assert (results.positive_control_changes > 0).all()
