"""Regression tests for quote clocks, delayed observations, and market valuation."""
import pandas as pd,numpy as np
from .panel import probs,fair,vigfree
from .speed import trajectory
from .evaluate import holm
def path(times):
    obs=pd.Timestamp('2026-12-12T00:00Z')+pd.to_timedelta(times,unit='s')
    return pd.DataFrame(dict(obs_ts_utc=obs,point=145.,price1=-110,price2=-110,valid=True,commence_utc=pd.Timestamp('2026-12-13T00:00Z')))
def test_gap_does_not_fill():
    r=trajectory(path([0,120,400,520]))
    assert r['ov2'] and not r['ov5'] and np.isnan(r['by5'])
def test_same_side_only():
    p=path([0,120,240,360]);p.loc[1,'price1']=-115
    r=trajectory(p)
    assert not r['ov5'] and r['un5'] and r['by5']==0
def test_returned_strike_never_reinstated():
    p=path([0,120,240,360]);p.loc[1,'point']=144.
    r=trajectory(p)
    assert r['by5']==1 and r['first_delta']==-1 and not r['un5']
def test_missing_or_adjusted_start_censors():
    for c,v in [('valid',False),('commence_utc',pd.Timestamp('2026-12-13T00:01Z'))]:
        p=path([0,120,240,360]);p.loc[1,c]=v;z=trajectory(p)
        assert not z['un2'] and np.isnan(z['by5'])
def test_no_interpolated_fill():
    x=trajectory(path([0,119,241]))
    assert x['seconds2']==241 and 'seconds1' not in x
def test_strikes_and_refunds():
    o,u=probs(np.array([144.,144.5]),np.array([144.,144.5]))
    assert o[0]+u[0]<1 and o[1]+u[1]==1
    for k in [136,136.5]:
        f=fair(k,-120,105)
        o,u=probs(f,k)
        assert abs(o/(o+u)-vigfree(-120,105))<1e-5
def test_holm():
    z=holm(pd.Series([.01,.011,.4,np.nan]))
    assert np.allclose(z[:3],[.03,.03,.4]) and np.isnan(z.iloc[3])

