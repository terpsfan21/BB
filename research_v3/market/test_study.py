import numpy as np
import pandas as pd
import pytest
from .study import BOOKS,prices,invert,signal,prior_mse,path_test,panels,quote_panel

def test_push_and_inversion():
    line=np.array([140.,140.5,141.,141.5])
    p=np.array([.5,.45,.54,.50])
    mu=invert(line,p)
    po,pu=prices(line,mu)
    assert np.allclose(po/(po+pu),p,atol=1e-9)
    assert np.all((po+pu)[::2]<1)
    assert np.allclose((po+pu)[1::2],1)

def test_loo_and_single_book():
    line=np.array([[140.,140.5,141.,141.5]])
    prices=np.full_like(line,-110.)
    j,side,ev,mu,prob=signal(line,prices,prices,allowed=[BOOKS[0]])
    assert j[0]==0 and side[0]==1
    assert abs(mu[0]-141)<1e-8 and ev[0]>0
    line[0,0]=153
    j,side,ev,m2,prob=signal(line,prices,prices,allowed=[BOOKS[0]])
    assert np.allclose(mu,m2) and side[0]==-1

def test_weights_no_same_day_leakage():
    dates=pd.date_range('2026-12-01',periods=3,tz='UTC')
    e=np.array([[0.,2.],[.5,1.],[2.,0.]])
    mse=prior_mse(e,dates,dates)
    assert np.allclose(mse[0],1)
    e[1:]*=100
    assert np.allclose(prior_mse(e,dates,dates)[:2],mse[:2])

def test_observations_no_interpolation():
    times=pd.date_range('2026-12-01',periods=5,tz='UTC',freq='2min')
    tip=times[-1]
    z=(times,pd.DatetimeIndex([tip]*5),np.ones(5,bool),
       np.full(5,140.),np.full(5,-110.),np.full(5,-108.))
    def f(delay):
        return path_test(z,times[0],tip,140.,-110.,1,delay)
    assert f(5)==times[3]
    assert pd.isna(f(8))
    z[2][1]=False
    assert pd.isna(f(5))
    z[2][1]=True
    z[4][1]=-111.
    assert pd.isna(f(5))

def test_freshness_and_no_backfill():
    tip=pd.Timestamp('2026-12-11T01:00Z')
    records=[dict(book=b,obs_ts_utc=t,commence_utc=tip,espn_id=10,pl_event=2,
                  mins=(tip-t).total_seconds()/60,age=15.,point=140.5,price1=-110,price2=-110,valid=True)
             for b in BOOKS for t in pd.date_range('2026-12-10T23:58Z',periods=2,freq='2min')]
    r=pd.DataFrame(records)
    assert len(panels(quote_panel(r)[1],60)[0])==1
    r.loc[1,'valid']=False
    assert len(panels(quote_panel(r)[1],60)[0])==0
    with pytest.raises(ValueError):
        quote_panel(pd.concat([r,r]))

