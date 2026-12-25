"""Equal count per book/week. Retrospective ranking diagnostic, unavailable at decision time."""
import pandas as pd
import numpy as np
from .economics import grade, OUT


def select(b):
    signal=b.G.abs()>=1
    w=b.date.dt.to_period('W')
    n=signal.groupby(w).transform('sum')
    rank=b.team.abs().groupby(w).rank(ascending=False,method='first')
    assert signal.groupby(w).sum().equals((rank<=n).groupby(w).sum())
    return signal,rank<=n


def run():
    q=pd.read_parquet(OUT/'candidates.parquet').query("source=='explicit'")
    assert q.season.max()==2026
    q=q.merge(pd.read_parquet(OUT/'regime.parquet'),on=['season','book','rowid','date'],validate='1:1')
    assert len(q)==20131
    out=[]
    for (book,year),b in q.groupby(['book','season']):
        b=b.sort_values(['date','rowid']).reset_index(drop=True)
        g,t=select(b)
        z=grade(b,'G')
        a=grade(b,'team')
        assert not z.roi[g].isna().any() and not a.roi[t].isna().any()
        agg=pd.DataFrame(dict(n=g.astype(int),roi=a.roi.where(t,0)-z.roi.where(g,0),
                              clv=a.clv.where(t,0)-z.clv.where(g,0)))
        weeks=agg.groupby(b.date.dt.to_period('W')).sum().to_numpy()
        rng=np.random.default_rng(2412)
        v=rng.multinomial(len(weeks),np.ones(len(weeks))/len(weeks),size=10000)@weeks
        v=v[v[:,0]>0]
        lo,hi=np.quantile(v[:,1:]/v[:,[0]],[.025,.975],axis=0)
        record=dict(book=book,season=year,weeks=len(weeks),n=g.sum(),overlap=(g&t).sum(),
                    opposite=(g&t&(b.G*b.team<0)).sum(),roi_diff=agg.roi.sum()/g.sum(),
                    roi_low=lo[0],roi_high=hi[0],clv_diff=agg.clv.sum()/g.sum(),
                    clv_low=lo[1],clv_high=hi[1])
        for name,s,m in [('G',z,g),('team',a,t)]:
            v=s[m]
            record.update({name+'_roi':v.roi.mean(),name+'_clv':v.clv.mean(),
                           name+'_changed':v.clv.ne(0).sum(),name+'_right':v.clv.gt(0).sum(),
                           name+'_accuracy':v.clv.gt(0).sum()/v.clv.ne(0).sum()})
        out.append(record)
    pd.DataFrame(out).to_csv(OUT/'matched.csv',index=False)


if __name__=='__main__':
    run()
