import unittest
import numpy as np
import pandas as pd
from .model import walk,fit,design,tilt,VARIANTS,PRED,MODELS
from .audit import audit
from .probabilities import probability_walk,forecast
from .score import select,trailing
from .timing import path

def sample():
    week=pd.to_datetime(["2023-12-03","2023-12-04","2023-12-11","2023-12-11","2023-12-19"])
    return pd.DataFrame(dict(book="A",rowid=range(5),season=2024,date=week,
        week=week.to_period("W").start_time,team1=["a","b","d","e","a"],
        team2=["b","c","b","f","b"],G=[1,.1,-.5,.6,.4],open_total=[141,141.5,151.5,159,155.5],
        open_over=[-110,-105,-110,-115,-110],open_under=[-110,-115,-110,-105,-110],
        standalone=[.7,.4,2.1,-.3,.1],move_actual=[4.,2.,-1.,0.,20.],total=156))
class Regression(unittest.TestCase):
    def test_signed_price_and_cap(self):
        a=tilt([-110,-105,-115,-5000],[-110,-115,-105,1000])
        self.assertAlmostEqual(a[0],0.)
        self.assertLess(a[1],0.)
        self.assertAlmostEqual(a[1],-a[2])
        self.assertEqual(a[3],1.5)
        for bad in (0,50,np.nan,np.inf):
            with self.assertRaises(ValueError):tilt(bad,-110)
    def test_cutoff_and_future(self):
        d=sample()
        p,l=walk(d)
        self.assertEqual(l.n.to_list(),[0,0,1,2])
        self.assertTrue((l.latest.isna()|(l.latest<l.cutoff)).all())
        d.loc[1:,"move_actual"]=30.
        d["total"]=999.
        q,_=walk(d)
        pd.testing.assert_frame_equal(p.loc[:3,list(VARIANTS)],q.loc[:3,list(VARIANTS)])
        self.assertNotEqual(p.V6C.iloc[-1],q.V6C.iloc[-1])
    def test_component_reconstruction(self):
        p,_=walk(sample())
        np.testing.assert_allclose(p.filter(regex="^part_").sum(axis=1),p.V6C)
        self.assertEqual(p.part_school.iloc[3],0.)
    def test_no_final_scores_or_own_outcomes(self):
        p,_=walk(sample())
        q,_=walk(sample().assign(total=-8,close_total=147.))
        np.testing.assert_allclose(p[list(VARIANTS)],q[list(VARIANTS)])
        with self.assertRaises(ValueError):design(sample(),"V6C",{})
    def test_delay(self):
        d=sample()
        _,m=walk(d,21)
        self.assertEqual(m.n.sum(),0)
        with self.assertRaises(ValueError):walk(d,1)
        with self.assertRaises(ValueError):fit(d,d.date.max(),"V6C")
    def test_symmetry_and_order(self):
        d=sample()
        p,_=walk(d)
        q,_=walk(d.assign(team1=d.team2,team2=d.team1).sample(frac=1,random_state=7))
        np.testing.assert_allclose(q.sort_index().V6C,p.V6C,atol=1e-12)
    def test_season_and_book_isolation(self):
        d=sample()
        p,_=walk(d)
        q,_=walk(pd.concat([d,d.assign(book="B",move_actual=-9),d.assign(season=2025,move_actual=13)],ignore_index=True))
        pd.testing.assert_series_equal(p.V6C,q.V6C[:len(d)])
    def test_independent(self):
        d=sample()
        p,_=walk(d)
        pred=pd.concat([audit(d,mon) for mon in d.week.unique()]).sort_index()
        np.testing.assert_allclose(pred,p.V6C,atol=1e-12)
    def test_price_ablations(self):
        a=sample()
        p,_=walk(a)
        q,_=walk(a.assign(open_over=-110,open_under=-110))
        np.testing.assert_allclose(p.V6B,q.V6B)
        self.assertFalse(np.allclose(p.V6C,q.V6C))
        np.testing.assert_allclose(q.V6C,q.V6B,atol=1e-12)
    def test_pregame_ablation(self):
        d=sample()
        a,_=walk(d)
        b,_=walk(d.assign(standalone=9.))
        np.testing.assert_allclose(a.V6C,b.V6C)
        self.assertFalse(np.allclose(a.V6D,b.V6D))
    def test_probability_conservation(self):
        d,_=walk(sample())
        a=probability_walk(d)
        np.testing.assert_allclose(a["up0.5"]+a["down0.5"]+a.flat,1)
        self.assertTrue((a.to_numpy()>=-1e-12).all() and (a.to_numpy()<=1).all())
        self.assertTrue((a["abs1"]>=a["abs2"]).all() and (a["abs2"]>=a["abs3"]).all())
        b=probability_walk(d.assign(move_actual=[4.,-8,3,9,2]))
        pd.testing.assert_frame_equal(a.iloc[:4],b.iloc[:4])
        with self.assertRaises(ValueError):forecast(d,d)
    def test_trailing_cut(self):
        x=sample().iloc[[0]*220+[-1]].reset_index(drop=True)
        for k in MODELS[1:]:x[k]=np.arange(len(x))/100.
        a=trailing(x)
        self.assertEqual(a.lag80_V6C.iloc[0],1.)
        self.assertAlmostEqual(a.lag80_V6C.iloc[-1],1.752)
        x.loc[220,"V6C"]=99
        self.assertEqual(a.lag80_V6C.iloc[-1],trailing(x).lag80_V6C.iloc[-1])
    def test_fixed_coverage(self):
        d=sample()
        self.assertEqual(select(d,"G","top20").sum(),4)
        self.assertEqual(select(d,"G","one").sum(),1)
    def test_quote_censor(self):
        tip=pd.Timestamp("2026-12-19")
        d=pd.DataFrame(dict(obs_ts_utc=pd.date_range("2026-12-18",freq="120s",periods=4),
             tip=tip,commence_utc=tip,valid=True,slot=[1,2,3,4],point=[150,150,149,151],
             price1=-110,price2=[-110,-115,-110,-110]))
        self.assertEqual(path(d,1,5),("away","held"))
        self.assertEqual(path(d,-1,5),("toward","changed"))
        self.assertEqual(path(d.iloc[[0,2,3]],1,5),("unknown","unknown"))
        self.assertEqual(path(d.iloc[:2],1,2),("unchanged","held"))
if __name__=="__main__":unittest.main()
