"""V4 signed corrections. All archive folds exclude every book from the target season."""
from .cutoff import OUT,SRC,panel,interval,holm
from research_v3.openers.study import matrix
from research_v3.panel import vigfree
from research_v2.estimator import fit_grid,apply_head,GRID
from sklearn.linear_model import Ridge,LogisticRegression
import pandas as pd,numpy as np,json
from scipy.special import expit
MODELS={'A':'Hold','B':'Opener and listed price','C':'Basketball gap','D':'V1 proxy','E':'V2 D1','F':'V3 core D4','G':'V3 expanded D4','I':'Expanded + price','K':'Huber ridge','hurdle':'Occurrence, sign and magnitude','split':'Positive and negative parts','dynamic':'Recency and team-free regime','ordinal':'Ordinal tails','adaptive':'Shrunk seasonal mixture'}
def features(d):
    return pd.concat([matrix(d),matrix(d,'extra')],axis=1)
def robust(z,y,a):
    w=np.ones(len(z))
    for _ in range(10):
        m=Ridge(alpha=len(z)*a).fit(z,y,sample_weight=w)
        w=np.minimum(1,2.5/np.maximum(.01,abs(y-m.predict(z))))
    return m
def prob(a,b,y,c=.002):
    if np.unique(y).size==1:return np.full(len(b),np.mean(y))
    return LogisticRegression(C=c,max_iter=300).fit(a,y).predict_proba(b)[:,1]
def stats(d,p,ref):
    y=d.move_actual
    e=d[p]-y
    gain=(d[ref]-y).abs()-e.abs()
    changed=y.ne(0)
    return dict(n=len(d),mae=e.abs().mean(),rmse=np.sqrt(np.mean(e**2)),bias=e.mean(),gain=gain.mean(),sign_accuracy=(d[p]*y)[changed].gt(0).mean() if p!='A' else np.nan,base_mae=(d[ref]-y).abs().mean(),**interval(d,gain))
def run():
    d=panel()
    x=features(d);y=d.move_actual.values
    # Price is not reconstructed in mixed training. Missing skew is set to its neutral prior.
    d['skew']=vigfree(d.open_over,d.open_under)-.5
    d['month']=d.date.dt.month
    alpha=pd.read_csv(SRC/'choices.csv').set_index('year').alpha
    d['A']=0.;d['D']=d.V1;d['E']=d.V2_D1;d['F']=d.core
    d['G']=np.nan
    X=x.drop(columns=['opener','pace_adjusted_gap','simple_gap'])
    for year in [2017,2018,2019,2020,2021,2024,2025,2026,2027]:
        tr=(d.season<year).values;te=(d.season==year).values
        assert not np.intersect1d(d.rowid[tr],d.rowid[te]).size
        mu=x[tr].mean();sd=x[tr].std().replace(0,1)
        z=((x-mu)/sd).clip(-5,5).values
        a=z[tr];b=z[te];yt=y[tr];pen=alpha.loc[year]
        w=robust(a,yt,pen)
        if year==2027:
            model=dict(features=list(x),mean=mu.tolist(),sd=sd.tolist(),coef=w.coef_.tolist(),intercept=w.intercept_,penalty=pen,n=len(a),trained_through=2026)
            (OUT/'huber.json').write_text(json.dumps(model,indent=2))
            break
        d.loc[te,'G']=Ridge(alpha=pen*len(a)).fit(a,yt).predict(b)
        d.loc[te,'K']=w.predict(b)
        if year<2024:continue
        # A true point forecast independent of the line is trained once per underlying fixture.
        train_games=tr & ~d.rowid.duplicated().values
        pre=fit_grid(X[train_games],d.total[train_games])[GRID.index(.05)]
        d.loc[te,'C']=apply_head(pre,X[te])-d.open_total[te]
        have=tr&d['skew'].notna().values
        if have.sum()>=200:
            p=np.column_stack([d.open_total.values/10,d['skew'].values*100])
            d.loc[te,'B']=Ridge(alpha=.05*have.sum()).fit(p[have],y[have]).predict(p[te])
            # Fit only the additional skew slope to prior OOF residuals at quoted prices.
            k=d['skew'][have].to_numpy()
            gain=y[have]-d.G[have].values
            d.loc[te,'I']=d.G[te]+d['skew'][te]*np.dot(k,gain)/(np.dot(k,k)+.1)
        big=np.abs(yt)>=1
        r=prob(a,b,big)
        u=prob(a[big],b,yt[big]>0)
        def cond(ix):
            return Ridge(alpha=pen*ix.sum()).fit(a[ix],yt[ix]).predict(b)
        pos=cond(yt>=1).clip(1,12);neg=cond(yt<=-1).clip(-12,-1)
        d.loc[te,'hurdle']=r*(u*pos+(1-u)*neg)+(1-r)*cond(~big).clip(-.5,.5)
        d.loc[te,'p_one']=r;d.loc[te,'p_up_big']=u
        d.loc[te,'split']=prob(a,b,yt>0)*cond(yt>0).clip(.5,12)+prob(a,b,yt<0)*cond(yt<0).clip(-12,-.5)
        # Truncated expectation of ordinal half-point thresholds (through 6 points).
        prediction=np.zeros(len(b))
        for sign in [-1,1]:
            prev=np.ones(len(b))
            for k in np.arange(.5,6.01,.5):
                prev=np.minimum(prev,prob(a,b,sign*yt>=k))
                prediction+=.5*sign*prev
        d.loc[te,'ordinal']=prediction
        weights=2**((d.season[tr].to_numpy()-year+1)/2)
        d.loc[te,'dynamic']=Ridge(alpha=pen*weights.sum()).fit(a,yt,sample_weight=weights).predict(b)
        # Prior-only gate per early/late regime, shrunk toward equal combination.
        for early in [True,False]:
            sel=d.month.isin([11,12]).eq(early).values
            old=tr&sel&d.G.notna().values
            v=d.K[old]-d.G[old];r0=d.move_actual[old]-d.G[old]
            mix=np.clip((np.dot(v,r0)+50)/(np.dot(v,v)+100),0,1)
            d.loc[te&sel,'adaptive']=mix*d.K[te&sel]+(1-mix)*d.G[te&sel]
        print('completed',year,flush=True)
    archive=d[d.source.eq('explicit')].copy()
    orig=pd.read_parquet(SRC/'families.parquet').query("source=='explicit'")
    np.testing.assert_allclose(archive.G,orig.expanded,atol=1e-8)
    d.to_parquet(OUT/'candidates.parquet',index=False)
    out=[]
    for (book,yr),b in archive.groupby(['book','season']):
        for scope in ['all_available','common']:
            bb=b if scope=='all_available' else b.dropna(subset=list(MODELS))
            for m in MODELS:
                v=bb.dropna(subset=[m])
                if not len(v):continue
                for ref in ['A','G']:
                    out.append(dict(scope=scope,book=book,season=yr,model=m,method=MODELS[m],benchmark=ref,**stats(v,m,ref)))
    o=pd.DataFrame(out);o['holm']=holm(o.p);o.to_csv(OUT/'comparisons.csv',index=False)
    # Distribution transfer test at the same archived delivery clock as the V3 reduced model.
    r=pd.read_csv('work3/speed/predictions.csv')
    r=r[r.bracket&r.expected_move.notna()].dropna(subset=['actual']).copy()
    r['move_actual']=r.actual;r['A']=0;r['C']=r.gap
    r['date']=pd.to_datetime(r.date)
    pd.DataFrame([dict(method=k,**stats(r,k,'A')) for k in ['A','price','C','basket','no_peer','without_pre','expected_move']]).to_csv(OUT/'observed_reduced.csv',index=False)
if __name__=='__main__':run()
