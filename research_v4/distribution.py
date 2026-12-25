"""Prequential empirical movement distribution. Each forecast has one coherent CDF."""
import json,numpy as np,pandas as pd
from sklearn.metrics import average_precision_score
from scipy.special import expit,logit
from .cutoff import OUT,interval,holm
EDGES=np.array([-2,-1.25,-.75,-.25,.25,.75,1.25,2])
GRID=np.arange(-15,15.1,.5)
THRESH=[.5,1,2,3,4,5]
def masks():
    return {'flat':GRID==0,'any':GRID!=0,**{f'{name}{a:g}':sign*GRID>=a for a in THRESH for sign,name in [(1,'up'),(-1,'down')]},'abs2':abs(GRID)>=2}
def count(x):
    return np.bincount(np.rint(2*np.clip(x,-15,15)+30).astype(int),minlength=len(GRID)).astype(float)
def norm(c):return c/c.sum()
def shrink(c,p,strength):
    return norm(c+strength*p)
def tables(d,book):
    # Partial pooling by forecast strength and stage of season. Shrink sparse cells.
    v=d.move_actual.values
    b=np.digitize(d.G,EDGES)
    same=d.book.eq(book).to_numpy()
    early=d.month.isin([11,12]).to_numpy()
    prior=norm(count(v)+.05)
    tab={}
    for j in range(9):
        m=b==j
        g=shrink(count(v[m]),prior,80)
        local=shrink(count(v[same&m]),g,160)
        for e in [0,1]:
            cell=m&(early==e)
            h=shrink(count(v[cell]),g,160)
            tab[str(2*j+e)]=shrink(count(v[cell&same]),.6*h+.4*local,100).tolist()
    return tab
def lookup(tab,move,month):
    return np.array(tab[str(2*int(np.digitize(move,EDGES))+int(month in (11,12)))])
def summary(tab,move,month):
    p=lookup(tab,move,month)
    ans={k:float(p[m].sum()) for k,m in masks().items()}
    ans['positive']=float(p[GRID>0].sum());ans['negative']=float(p[GRID<0].sum())
    ans['q10'],ans['q50'],ans['q90']=map(float,GRID[np.searchsorted(p.cumsum(),[.1,.5,.9])])
    return ans
def predict(train,b,yr,book,method):
    tab=tables(train,book)
    p=np.vstack([lookup(tab,k,m) for k,m in zip(b.G,b.month)])
    if method=='recent':
        # The only within-season update. Closed prior blocks with a 7-day date embargo.
        # No current-week labels or other books from the same fixture.
        day=b.date.to_numpy()
        idx=b.date.dt.to_period('W').dt.start_time
        for w in sorted(idx.unique()):
            i=(idx==w).values
            past=b.loc[b.date<w-pd.Timedelta('7d')].sort_values('date').tail(1100)
            if len(past)<80:continue
            # Aggregate changes in volatility and grid, without an assumed launch timestamp.
            bk=past.G.to_numpy()
            hist=np.vstack([lookup(tab,k,m) for k,m in zip(bk,past.month)])
            total_hist=count(past.move_actual)
            likelihood=((total_hist+250*hist.mean(0)+1)/(hist.sum(0)+250*hist.mean(0)+1)).clip(.15,6.)
            q=p[i]*likelihood
            p[i]=q/q.sum(1,keepdims=True)
    return p
def calibrate(y,p):
    if len(np.unique(y))<2:return np.nan,np.nan
    z=np.column_stack([np.ones(len(p)),logit(p.clip(.00001,.99999))])
    beta=np.array([0.,1.])
    for _ in range(18):
        q=expit(z@beta);w=q*(1-q)
        step=np.linalg.solve(z.T@(w[:,None]*z)+1e-6*np.eye(2),z.T@(y-q))
        beta+=step.clip(-3,3)
        if np.abs(step).max()<1e-6:break
    return beta if max(abs(beta))<30 else (np.nan,np.nan)
def run():
    d=pd.read_parquet(OUT/'candidates.parquet').dropna(subset=['G'])
    rows=[];cal=[];preds=[];compar=[];ints=[]
    for (book,year),b in d[d.source=='explicit'].groupby(['book','season']):
        tr=d[d.season<year];actual=b.move_actual.values
        assert not set(tr.rowid)&set(b.rowid)
        v=b[['season','book','date','rowid','move_actual','G','open_total']].copy()
        for method in ['frozen','recent']:
            prob=predict(tr,b,year,book,method)
            assert np.allclose(prob.sum(1),1)
            for level in [.8,.9]:
                cdf=prob.cumsum(1)
                low=GRID[(cdf<(1-level)/2).sum(1)]
                high=GRID[(cdf<1-(1-level)/2).sum(1)]
                ints.append(dict(book=book,year=year,method=method,level=level,n=len(b),coverage=((actual>=low)&(actual<=high)).mean(),width=(high-low).mean()))
            for ev,mask in masks().items():
                p=prob[:,mask].sum(axis=1).clip(.00001,.99999)
                y=(actual==0 if ev=='flat' else actual!=0 if ev=='any' else abs(actual)>=2 if ev=='abs2' else actual>=float(ev[2:]) if ev.startswith('up') else actual<=-float(ev[4:])).astype(float)
                v[method+'_'+ev]=p
                for band,ix in [('all',np.ones(len(b),bool)),('under135',b.open_total.values<135),('135to150',b.open_total.between(135,149.99999).values),('150plus',b.open_total.values>=150)]:
                    u=p[ix];r=y[ix]
                    if not len(u):continue
                    intercept,slope=calibrate(r,u)
                    rows.append(dict(year=year,book=book,method=method,event=ev,band=band,n=len(u),observed=r.mean(),predicted=u.mean(),brier=np.mean((r-u)**2),logloss=np.mean(-r*np.log(u)-(1-r)*np.log1p(-u)),intercept=intercept,slope=slope,avg_precision=average_precision_score(r,u) if r.sum()>0 else np.nan))
                for j in range(10):
                    g=(10*p).astype(int)==j
                    if g.sum():cal.append(dict(year=year,book=book,method=method,event=ev,bin_low=j/10,n=g.sum(),forecast=p[g].mean(),observed=y[g].mean()))
                if method=='recent':
                    ref=v['frozen_'+ev].to_numpy()
                    z=(ref-y)**2-(p-y)**2
                    compar.append(dict(year=year,book=book,event=ev,mean_brier_gain=z.mean(),**interval(b,z)))
                    if ev=='abs2':
                        o=b.p_two.to_numpy();z=(o-y)**2-(p-y)**2
                        compar.append(dict(year=year,book=book,event='abs2_vs_v3',mean_brier_gain=z.mean(),v3_avg=o.mean(),v3_brier=((o-y)**2).mean(),**interval(b,z)))
        preds.append(v)
    pd.concat(preds).to_parquet(OUT/'probabilities.parquet',index=False)
    x=pd.DataFrame(compar);x['holm']=holm(x.p);x.to_csv(OUT/'probability_tests.csv',index=False)
    for f,values in [('calibration',rows),('reliability',cal),('intervals',ints)]:pd.DataFrame(values).to_csv(OUT/(f+'.csv'),index=False)
    (OUT/'distribution.json').write_text(json.dumps({k:tables(d,k) for k in ['DraftKings','ESPN BET']}))
if __name__=='__main__':run()
