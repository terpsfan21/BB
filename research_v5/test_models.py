import unittest
from unittest.mock import patch
import tempfile
import sqlite3
import numpy as np
import pandas as pd
from .models import walk, tier, PREDICTORS, NAMES, GRID, predict_week
from .evaluate import holm
from .timing import trace,firsts
from .robustness import shadow_history
from .ops.receipts import Receipts, END

def panel():
    date=pd.to_datetime(["2024-01-01","2024-01-08","2024-01-15","2024-01-15"])
    return pd.DataFrame(dict(date=date,week=date,book="A",season=2024,G=[.5,-1.2,1,2],
           team=[1,1.1,1,.8],open_total=140.5,move_actual=[2,0,1,-1],rowid=range(4)))

class Timing(unittest.TestCase):
    def setUp(self):
        self.q=pd.DataFrame(dict(pl_event=1,book="DraftKings",price1=[-110,-115,-110],
          price2=-110,slot=[1,2,3],point=144.5,valid=True,tip=pd.Timestamp("2024-02-01"),
          commence_utc=pd.Timestamp("2024-02-01"),status="exact",scheduled_seen=pd.Timestamp("2023-12-15")),
          index=pd.date_range("2024-01-01",periods=3,freq="2min",name="obs_ts_utc"))

    def test_no_recovery_after_price_moves(self):
        self.assertEqual(trace(self.q,self.q.index[0],1,240)[0],"lost")
        self.assertEqual(trace(self.q,self.q.index[0],-1,240)[0],"held")

    def test_gap_unknown(self):
        self.assertEqual(trace(self.q.iloc[[0,2]],self.q.index[0],1,240)[0],"unknown")

    def test_first_never_replaced(self):
        q=self.q.reset_index()
        q["book_ts_utc"]=q.obs_ts_utc
        q.loc[0,"valid"]=False
        f=firsts(q)
        self.assertEqual(len(f),1)
        self.assertFalse(f.usable.iloc[0])

class Models(unittest.TestCase):
    def test_no_lookahead(self):
        q=panel()
        a,p=walk(q)
        q.loc[1:,"move_actual"]=30
        b,r=walk(q)
        pd.testing.assert_frame_equal(a[NAMES],b[NAMES])
        np.testing.assert_allclose(p,r)
        self.assertEqual(a.n_train.tolist(),[0,0,1,1])
        np.testing.assert_allclose(p.sum(axis=1),1)
        np.testing.assert_allclose(p@GRID,a.V5J)
        np.testing.assert_allclose(a.p_down+a.p_flat+a.p_up,1)
        self.assertTrue(np.all(p>=0))

    def test_threshold_and_disagreement(self):
        d,_=walk(panel())
        self.assertEqual(d.V5C_take.tolist(),[False,False,True,False])
        self.assertEqual(d.V5D_take.tolist(),[False,False,True,True])
        self.assertEqual(d.V5E_take.tolist(),[True,False,True,False])
        self.assertTrue(d.wB.eq(.5).all())

    def test_forbidden_columns(self):
        x=panel()
        with self.assertRaises(ValueError):predict_week(x[PREDICTORS+["move_actual"]],x,x)

    def test_holm(self):
        np.testing.assert_allclose(holm([.01,.04,.001]),[.02,.04,.003])

    def test_fixed_thresholds(self):
        x,_=walk(panel())
        base=pd.concat([x]*130,ignore_index=True)
        y=pd.concat([base,x.assign(season=2026)],ignore_index=True)
        a,cut=tier(y)
        y.loc[y.season==2026,"p_up"]=0
        _,other=tier(y)
        pd.testing.assert_frame_equal(cut,other)
        self.assertTrue(a.loc[a.season==2024,"tier"].eq("unrated").all())

    def test_stable_shuffled_ties(self):
        x=pd.concat([panel().iloc[:1]]*1110,ignore_index=True)
        x["rowid"]=range(len(x))
        out=shadow_history(x.sample(frac=1,random_state=33),pd.Timestamp("2024-01-15"))
        self.assertEqual(out.rowid.tolist(),list(range(10,1110)))
        with self.assertRaises(ValueError):
            shadow_history(x.assign(rowid=1),pd.Timestamp("2024-01-15"))

class Evidence(unittest.TestCase):
    def test_rollback_anchor_and_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=Receipts(tmp)
            with patch("research_v5.ops.receipts.now",return_value=END):
                with self.assertRaises(ValueError):c.receive("boxes",b"test")
            self.assertEqual(c.counts(),{})
            with patch("research_v5.ops.receipts.now",return_value=END-pd.Timedelta(days=1)):
                a=c.receive("boxes",b"test")
                with self.assertRaises(ValueError):c.receive("boxes",b"clock")
            self.assertEqual(c.verify(a["anchor"]),a["anchor"])
            with self.assertRaises(sqlite3.IntegrityError):c.db.execute("delete from receipt")
            with self.assertRaises(ValueError):c.receive("outcome",b"test")
            c.close()
            with self.assertRaises(ValueError):Receipts(tmp,"f"*64)
            c=Receipts(tmp,a["anchor"])
            self.assertEqual(c.counts(),{"boxes":1})
            c.close()

