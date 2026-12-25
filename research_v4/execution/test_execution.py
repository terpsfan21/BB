import numpy as np
import pandas as pd
from .paths import path, economics, values, retention, price_value
from .volume import pair_correlation, overlap, summarize, tabulate
from .contrast import compare


def make(k, over=None, under=None, times=None):
    size = len(k)
    t = np.arange(size)*120 if times is None else times
    return pd.DataFrame(dict(point=k,price1=over if over is not None else -110,
        price2=under if under is not None else -110,valid=True,commence_utc=5000,
        obs_ts_utc=pd.to_datetime(t,unit='s',utc=True)))


def test_no_retry_and_side_specific_price():
    x = make([150,150,150,150],[-110,-115,-110,-110])
    s,r = path(x,1)
    assert s['first']=='juice_first' and not r[1]['exact'] and r[1]['endpoint']
    t,u = path(x,-1)
    assert t['other_only_first'] and u[1]['exact'] and not u[1]['both']


def test_gap_bad_quote_and_tip_revision_censor():
    for col,value in [('valid',False),('commence_utc',5001),('obs_ts_utc',pd.Timestamp(136,unit='s',tz='UTC'))]:
        x = make([150,150,151,150])
        x.loc[1,col] = value
        s,r = path(x,1)
        assert s['stop_min']==0 and not s['strike_seen']
        assert all(not a['seen'] and not a['loss_seen'] for a in r)


def test_at_or_after_and_reversals():
    x = make([150,150,151,150,149],[-110,-110,-111,-110,-110],times=[0,119,239,359,479])
    s,r = path(x,-1)
    assert s['first']=='same_poll' and s['crossed'] and s['returned'] and s['retraced']
    assert r[0]['elapsed']==239/60 and r[0]['loss_seen']
    assert r[1]['endpoint'] and not r[1]['exact']
    assert not r[2]['seen'] and r[2]['loss_seen']


def test_denominators_and_unobserved_closes():
    rows = []
    for line in [[150,151],[150,150],[150],[150,150]]:
        _,r = path(make(line),1)
        rows.append(r[0])
    g = pd.DataFrame(rows).assign(side=1,actual=[2,2,2,np.nan],signed=[2,2,2,np.nan],
        closing=[152,152,152,np.nan],o2=-110,u2=-110,fair_close=[152,152,152,np.nan],
        opening=150,observed=pd.Timestamp('2020-01-01'),closed=pd.Timestamp('2020-01-02'))
    r = retention(g)
    assert r['retention']==.5 and r['conditional']==2/3 and r['unresolved']==1
    out = values(economics(g))
    assert out['paired']==3 and out['visible_paired']==2 and out['retained_paired']==1
    assert out['lost_pts']==.5 and out['exact_lost_pts_per_all']==1
    assert out['exact_pts_per_paired']==2/3 and out['exact_conditional_pts']==2


def test_pricing_includes_integer_refund_and_price_loss():
    fair = price_value(150.,150.,100.,1.)
    assert abs(fair)<1e-12
    assert price_value(150.,150.,-110.,1.) > price_value(150.,150.,-120.,1.)
    assert price_value(150.,150.,-110.,1.) > price_value(150.,150.5,-110.,1.)


def test_cluster_correlation_matches_ordered_pairs():
    d = pd.DataFrame({'batch':[1,1,1,2,2,2,3], 'error':[3,1,2,-1,-2,-4,40]})
    x = d.reset_index().merge(d.reset_index(),on='batch')
    x = x[x.index_x!=x.index_y]
    n,r = pair_correlation(d,'batch','error')
    assert n==6 and np.isclose(r,x.error_x.corr(x.error_y))


def test_zero_dates_and_cross_book_dedup():
    ix = pd.date_range('2020-01-01',periods=3)
    d = pd.DataFrame(dict(day=ix[[0,0,2]],espn_id=[1,1,2],season=2020,
        book=['A','B','A'],G=[1,2,.99],K=[1,-2,.99]))
    q = overlap(d)
    row = q[(q.model=='K')&(q.threshold==1)].iloc[0]
    assert row.signaled_games==1 and row.quotes==2 and row.opposite_sides==1
    x = d[d.book=='A'].assign(games=1,signals=[1,0],overs=[1,0],unders=0)
    info = summarize(tabulate(x,ix))
    assert info['zero']==2 and info['zero_with_games']==1 and info['mean']==1/3


def test_thin_contrast_suppresses_limits():
    g = pd.DataFrame(dict(utc=[1,1,2,2],flag=[1,1,0,1]))
    result = compare(g,[1,2],np.ones((5,2)), 'flag',g.utc==1,g.utc==2)
    assert result['difference']==.5 and np.isnan(result['hi'])
