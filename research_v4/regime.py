"""Targeted tests of changing dispersion and repeated team surprises. Never refit the B journal."""
import pandas as pd,numpy as np
from scipy.stats import t
from .models import OUT,stats,holm
from .distribution import GRID,tables,lookup,calibrate,interval
from sklearn.metrics import average_precision_score

def run():
    d=pd.read_parquet(OUT/'candidates.parquet').dropna(subset=['G'])
    v=d[d.source=='explicit'].copy()
    scores=[];distribution=[];powers=[];pred=[]
    for (book,season),q in v.groupby(['book','season']):
        b=q.copy()
        prior=d[d.season<season]
        tab=tables(prior,book)
        b['quantile50']=[GRID[np.searchsorted(lookup(tab,g,m).cumsum(),.5)] for g,m in zip(b.G,b.month)]
        block=b.date.dt.to_period('W').dt.start_time
        for w in sorted(block.unique()):
            m=block==w
            r=b[b.date<w-pd.Timedelta(days=7)].sort_values('date').tail(1100).copy()
            assert not set(r.rowid)&set(b[m].rowid)
            # Gaussian working model with prior intercept 0, slope 1. 300 pseudo-observations.
            X=np.column_stack([np.ones(len(r)),r.G]);y=r.move_actual.to_numpy()
            Z=np.column_stack([np.ones(m.sum()),b.G[m]])
            lam=np.diag([300,300])
            beta=np.linalg.solve(X.T@X+lam,X.T@y+lam@[0.,1.])
            mu=Z@beta
            b.loc[m,'weekly']=mu
            residual=y-X@beta
            # Normal random intercept per team with 25 prior games at zero.
            team=pd.Series(np.r_[residual,residual]).groupby(np.r_[r.team1,r.team2]).agg(['size','sum'])
            effect=team['sum']/(team['size']+25)
            b.loc[m,'team']=mu+sum(b.loc[m,k].map(effect).fillna(0) for k in ['team1','team2'])
            # Residual variance changes by magnitude and the observed, trailing price grid.
            # Priors represent mixed grid and 2.3-point residual SD. Priors fixed before all tests.
            for strong in (False,True):
                use=m&((b.G.abs()>=1)==strong)
                if not use.any():continue
                sub=(r.G.abs()>=1).values==strong
                sd=np.sqrt((np.square(residual[sub]).sum()+200*2.3**2)/(sub.sum()+200))
                loc=b.loc[use,'weekly'].to_numpy()
                c=t(df=8,loc=loc,scale=sd*np.sqrt(6/8))
                same=(r.move_actual%1==0).sum()
                weight=(same+75)/(len(r)+150)
                # Probability mass captured by |integer| >=2 versus |half integer| >=2.5.
                p=lambda x:c.cdf(-x)+c.sf(x)
                b.loc[use,'variance_p2']=weight*p(1.5)+(1-weight)*p(2)
                b.loc[use,'low']=c.ppf(.1)
                b.loc[use,'high']=c.ppf(.9)
        for k in ['weekly','team','quantile50']:
            scores.append(dict(book=book,season=season,model=k,zero=(b[k]==0).mean(),**stats(b,k,'G')))
        y=(b.move_actual.abs()>=2).astype(float).to_numpy()
        p=b.variance_p2.to_numpy()
        i,s=calibrate(y,p)
        a=(y-b.p_two)**2-(y-p)**2
        distribution.append(dict(book=book,season=season,n=len(y),predicted=p.mean(),observed=y.mean(),
            coverage80=(b.move_actual.between(b.low,b.high)).mean(),width=(b.high-b.low).mean(),
            brier=((y-p)**2).mean(),logloss=-(y*np.log(p)+(1-y)*np.log1p(-p)).mean(),
            ap=average_precision_score(y,p),intercept=i,slope=s,brier_gain_vs_v3=a.mean(),**interval(b,a)))
        pred.append(b[['book','season','rowid','date','weekly','team','quantile50','variance_p2','low','high']])
    pd.concat(pred).to_parquet(OUT/'regime.parquet')
    merged=pd.DataFrame(scores+distribution)
    merged['holm']=holm(merged.p)
    merged.iloc[:len(scores)].dropna(axis=1,how='all').to_csv(OUT/'regime.csv',index=False)
    merged.iloc[len(scores):].dropna(axis=1,how='all').to_csv(OUT/'variance.csv',index=False)
if __name__=='__main__':run()
