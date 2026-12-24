"""Paired development contrasts with uncertain, correlated outcomes."""
import numpy as np
import pandas as pd

def daily(v,tip,label):
    v=np.asarray(v,dtype=float)
    m=np.isfinite(v)
    dates=pd.to_datetime(tip,utc=True).dt.tz_convert('America/New_York').dt.date
    series=pd.Series(v[m],index=dates.to_numpy()[m])
    if len(series)==0: return dict(label=label,n=0,p=1.)
    g=series.groupby(level=0).agg(['count','sum'])
    cal=pd.date_range(g.index.min(),g.index.max()).date
    g=g.reindex(cal,fill_value=0)
    y=g['sum'].to_numpy()
    n=g['count'].to_numpy()
    N=len(n)
    rng=np.random.default_rng(241226)
    # Exact day-cluster sign-flip reference, conditional on symmetric null day sums.
    if N>16: raise ValueError('Fixed-window study only')
    signs=(np.arange(2**N)[:,None]>>np.arange(N))%2*2-1
    p=np.mean(np.abs(signs@y)>=abs(y.sum())-1e-12)
    row=dict(label=label,n=sum(n),active_days=sum(n>0),mean=series.mean(),p=p)
    for k,tag in [(1,'date'),(7,'week')]:
        start=rng.integers(N,size=(10000,int(np.ceil(N/k)),1))
        I=((start+np.arange(k))%N).reshape(10000,-1)[:,:N]
        counts=n[I].sum(axis=1)
        valid=counts>0
        theta=y[I].sum(axis=1)[valid]/counts[valid]
        row[tag+'_lo'],row[tag+'_hi']=np.quantile(theta,[.025,.975])
        row[tag+'_nonempty_reps']=sum(valid)
    return row

def infer(p,b,out):
    p=p[(p.h==60)&p.closed.notna()]
    rows=[]
    for book,a in p.groupby('book'):
        own=(a.own_close-a.own).abs()
        for model in ['loo','loo_weighted']:
            rows.append(daily((a[model]-a.own_close).abs()-own,a.tip,book+' '+model+' minus own MAE'))
        consensus=(a.own+3*a.loo)/4
        rows.append(daily((consensus-a.all_close).abs()-(a.own-a.all_close).abs(),
                           a.tip,'common consensus minus '+book+' MAE'))
    for label,a in [('H60',b[(b.h==60)&b.access.eq('shop')&b.sd.eq(17)]),
                    ('stream',pd.read_csv(out/'stream_games.csv'))]:
        t=pd.to_datetime(a.observed_2,utc=True)
        close=pd.to_datetime(a.closed,utc=True)
        seen=t.notna() & t.lt(pd.to_datetime(a.tip_utc,utc=True))
        price=np.where(a.price>=100,a.price/100,-100/a.price)
        diff=(a.total-a.line)*a.side
        profit=np.where(diff>0,price,np.sign(diff))
        rows.append(daily(np.where(seen,profit,np.nan),a.tip,label+' 2min ROI'))
        rows.append(daily(np.where(seen,profit,0),a.tip,label+' 2min profit per panel'))
        rows.append(daily(a.priced_clv.where(seen & close.gt(t)),a.tip,label+' 2min price CLV'))
    r=pd.DataFrame(rows).sort_values('p')
    r['holm_p']=np.minimum(1,(r.p*np.arange(len(r),0,-1)).cummax())
    r.to_csv(out/'validation.csv',index=False)

