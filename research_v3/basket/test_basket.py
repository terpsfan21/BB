import unittest
import numpy as np
import pandas as pd
from research_v3.basket.early import snapshots,design,walk
from research_v3.basket.internal import daily_state,cutoff


def fixture():
    g=pd.DataFrame({'date':pd.date_range('2020-01-01', periods=9),'team1':'A',
        'team2':'B','season':2020,'neutral':0,'overtimes':0,'total':142,
        'h1_total':68,'h2_total':74,'muid':range(9)})
    for side in ['t1','t2']:
        g[side+'_tm_asof']=g.date-pd.Timedelta(days=1)
        for k,v in dict(fgm=25,fga=58,tpm=7,tpa=21,ftm=14,fta=20,oreb=10,dreb=25,
                        ast=13,stl=6,blk=3,to=13,pf=18,pts=71,tm_adjoe=104,tm_adjde=105,tm_adjt=69).items():
            g[side+'_'+k]=v
    return g


class TestBasket(unittest.TestCase):
    def test_archived_embargo(self):
        g=fixture()
        before=design(snapshots(g))
        g.loc[6:,'t1_tm_adjoe']=180
        pd.testing.assert_frame_equal(before,design(snapshots(g)))
        g.loc[1,'t1_tm_asof']=g.date[1]
        with self.assertRaises(ValueError):
            snapshots(g)

    def test_box_embargo(self):
        g=fixture()
        before=cutoff(g,daily_state(g),4)
        g.loc[5:,'t1_pts']+=2
        g.loc[5:,'t1_fgm']+=1
        pd.testing.assert_frame_equal(before,cutoff(g,daily_state(g),4))
        self.assertFalse(np.isclose(cutoff(g,daily_state(g),1).off.iloc[-1],before.off.iloc[-1]))
        with self.assertRaises(ValueError):
            cutoff(g,daily_state(g),0)

    def test_future_label_invariance(self):
        g=pd.DataFrame({'season':np.repeat(np.arange(2016,2027),5)})
        x=pd.DataFrame({'feature':np.arange(len(g))%5})
        target=x.feature+100
        p,_=walk(g,x,target)
        later=target.where(g.season<2024,300)
        altered,_=walk(g,x,later)
        pd.testing.assert_series_equal(p[g.season<=2024],altered[g.season<=2024])

