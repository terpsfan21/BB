"""Second implementation of the within-season update using only past sportsbook labels."""
from collections import Counter
import numpy as np
import pandas as pd
from .cutoff import OUT, interval, holm
from .economics import grade, summary


def replay(b, embargo=7, cap=1100, draws=0):
    if embargo < 7:
        raise ValueError('insufficient embargo')
    rng=np.random.default_rng(626)
    team, weekly, alone = (np.empty(len(b)) for _ in range(3))
    placebo=np.zeros((len(b),draws))
    monday=b.date-pd.to_timedelta(b.date.dt.weekday,unit='d')
    for w in sorted(monday.unique()):
        ix=np.flatnonzero(monday==w)
        hist=b[b.date<w-pd.Timedelta(days=embargo)].sort_values('date')
        if cap:
            hist=hist.tail(cap)
        assert not set(hist.rowid)&set(b.rowid.iloc[ix])
        x=hist.G.to_numpy()
        e=(hist.move_actual-hist.G).to_numpy()
        # Closed form for the penalized correction to identity.
        den=(300+len(x))*(300+x@x)-x.sum()**2
        slope=((300+len(x))*(x@e)-x.sum()*e.sum())/den
        intercept=(e.sum()-slope*x.sum())/(300+len(x))
        weekly[ix]=(1+slope)*b.G.to_numpy()[ix]+intercept
        ids,counts,sums,raw=set(),Counter(),Counter(),Counter()
        for a,h,t,z in zip(hist.team1,hist.team2,x,e):
            for name in (a,h):
                ids.add(name)
                counts[name]+=1
                sums[name]+=z-intercept-slope*t
                raw[name]+=z
        def index(mapping):
            return np.array([mapping[t]/(25+counts[t]) for t in names]+[0.])
        names=sorted(ids)
        key={v:i for i,v in enumerate(names)}
        u,v=[np.array([key.get(name,-1) for name in b[k].iloc[ix]]) for k in ('team1','team2')]
        effects=index(sums)
        simple=index(raw)
        team[ix]=weekly[ix]+effects[u]+effects[v]
        alone[ix]=b.G.to_numpy()[ix]+simple[u]+simple[v]
        if draws:
            # Same randomized mapping for both opponents and all fixtures within the week.
            # Unseen teams still receive zero. No labels from the test week are used.
            pool=np.tile(effects,(draws,1))
            rng.permuted(pool[:,:-1],axis=1,out=pool[:,:-1])
            placebo[ix]=weekly[ix,None]+pool[:,u].T+pool[:,v].T
    return weekly,team,alone,placebo


def run():
    q=pd.read_parquet(OUT/'candidates.parquet').query("source=='explicit'")
    reference=pd.read_parquet(OUT/'regime.parquet')
    assert q.season.max()==2026 and q.date.max()<pd.Timestamp('2026-05-01')
    tests=[];sides=[];placebos=[]
    for (book,year),b in q.groupby(['book','season']):
        b=b.reset_index(drop=True)
        assert b.rowid.is_unique and b[['team1','team2','date','move_actual','G']].notna().all().all()
        meta=dict(book=book,season=year)
        b['weekly'],b['team'],b['raw_team'],null=replay(b,draws=1000)
        ref=reference[(reference.book==book)&(reference.season==year)].set_index('rowid').loc[b.rowid]
        np.testing.assert_allclose(b[['weekly','team']].values,ref[['weekly','team']].values,atol=1e-11,rtol=0)
        b['delay14']=replay(b,embargo=14)[1]
        b['delay21']=replay(b,embargo=21)[1]
        b['uncapped']=replay(b,cap=None)[1]
        y=b.move_actual
        loss=(b.weekly-y).abs().mean()
        real=loss-(b.team-y).abs().mean()
        gains=loss-np.abs(null-y.to_numpy()[:,None]).mean(axis=0)
        placebos.append(dict(**meta,team_vs_weekly=real,shuffle_avg=gains.mean(),
                             shuffle_p95=np.quantile(gains,.95),at_least_observed=int((gains>=real).sum()),draws=len(gains)))
        for k in ('G','weekly','team','raw_team','uncapped','delay14','delay21'):
            err=(b[k]-y).abs()
            for baseline in ('G','weekly'):
                if k==baseline or (k=='G' and baseline=='weekly'):continue
                diff=(b[baseline]-y).abs()-err
                tests.append(dict(**meta,model=k,baseline=baseline,n=len(b),mae=err.mean(),
                         accuracy=(b[k]*y)[y.ne(0)].gt(0).mean(),gain=diff.mean(),**interval(b,diff)))
            z=grade(b,k)
            for cut in (0,.5,1,1.5,2,3):
                for direction,sgn in [('both',0),('over',1),('under',-1)]:
                    s=z[(z.pred.abs()>=cut)&((sgn==0)|(z.side==sgn))]
                    sides.append(dict(**meta,model=k,threshold=cut,side=direction,
                                 overlap_G=int((b.loc[s.index,'G'].abs()>=cut).sum()),
                                 **summary(s,((b.date.max()-b.date.min()).days+1)/7)))
    v=pd.DataFrame(tests)
    v['holm']=holm(v.p)
    v.to_csv(OUT/'team_tests.csv',index=False)
    pd.DataFrame(sides).to_csv(OUT/'team_sides.csv',index=False)
    pd.DataFrame(placebos).to_csv(OUT/'team_placebo.csv',index=False)


if __name__=='__main__':
    run()
