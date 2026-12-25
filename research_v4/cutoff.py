"""Calendar-defined cutoff checks. No claim about historical receipt."""
from pathlib import Path
import pandas as pd,numpy as np
from research_v3.openers.data import raw,rating_features,calendar_features,internal
from research_v2.features import movement_design
from research_v2.estimator import fit_grid,apply_head,GRID
from research_v3.openers.study import base_mask,matrix
from research_v3.evaluate import holm
from scipy.stats import t
from sklearn.linear_model import Ridge
OUT=Path("work4")
SRC=Path("work3/openers")
def panel():
    d=pd.read_parquet(SRC/'base.parquet')
    d=d[base_mask(d)].reset_index(drop=True)
    assert d.groupby('rowid').season.nunique().max()==1 and not d.duplicated(['rowid','book']).any()
    return d
def interval(d,x):
    z=pd.DataFrame({'day':d.date.values,'value':np.asarray(x)}).dropna()
    if z.empty:return dict()
    a=z.groupby('day').value.agg(['sum','size'])
    if len(a)<3:return dict()
    mu=z.value.mean()
    se=np.linalg.norm(a['sum']-mu*a['size'])*np.sqrt(len(a)/(len(a)-1))/len(z)
    days=pd.to_datetime(z.day);weeks=z.groupby(days.dt.to_period('W')).value.agg(['sum','size'])
    rng=np.random.default_rng(4409)
    def bs(u):
        v=u.to_numpy();k=len(v)
        b=v[rng.integers(k,size=(2000,k))].sum(1)
        return np.quantile(b[:,0]/b[:,1],[.025,.975])
    lo,hi=bs(a);wl,wh=bs(weeks)
    return dict(lo=lo,hi=hi,week_lo=wl,week_hi=wh,p=2*t.sf(abs(mu)/se,len(a)-1) if se else 1.)
def featurize(d,g,st,k):
    if k==4:return pd.concat([matrix(d),matrix(d,'extra')],axis=1)
    z=rating_features(g,k) if k!=7 else pd.read_parquet(SRC/'x7.parquet')
    b=internal.cutoff(g,st,k).add_prefix('box_')
    b['box_h2_share_proxy']=b.box_h2_share_proxy.fillna(.53)
    e=pd.concat([b,calendar_features(g,k)],axis=1)
    xx=z.iloc[d.rowid].set_axis(d.index);ex=e.iloc[d.rowid].set_axis(d.index)
    x=movement_design(xx.drop(columns='pre'),d.open_total)
    x['simple_gap']=xx.pre-d.open_total
    return pd.concat([x,ex],axis=1)
def run():
    d=panel();g=raw();st=internal.daily_state(g)
    o=d[['season','rowid','date','book','move_actual']].copy()
    priors=pd.read_csv(SRC/'choices.csv').set_index('year').alpha
    for lag in [4,14,10,7,5,3,2,1]:
        x=featurize(d,g,st,lag)
        assert np.isfinite(x.to_numpy()).all()
        for yr in (2024,2025,2026):
            tr=d.season<yr;te=d.season==yr
            z=((x-x[tr].mean())/x[tr].std().replace(0,1)).clip(-5,5)
            m=Ridge(alpha=priors.loc[yr]*tr.sum()).fit(z.loc[tr],d.move_actual[tr])
            o.loc[te,'D'+str(lag)]=m.predict(z.loc[te])
        o[o.season>=2024].to_parquet(OUT/'lagged.parquet',index=False)
        print(lag,flush=True)
    o=o[o.season>=2024].copy()
    np.testing.assert_allclose(o.D4,pd.read_parquet(OUT/'candidates.parquet').query('season>=2024').G,atol=1e-8)
    o['blend_7_2']=(o.D7+o.D2)/2
    o['blend_4_1']=(o.D4+o.D1)/2
    rows=[]
    for (book,year),r in o.groupby(['book','season']):
        y=r.move_actual
        for key in o.columns[5:]:
            err=r[key]-y
            gain=(r.D4-y).abs()-err.abs()
            rows.append(dict(book=book,season=year,variant=key,n=len(r),mae=err.abs().mean(),rmse=np.sqrt((err**2).mean()),hit=(r[key]*y)[y.ne(0)].gt(0).mean(),gain_vs_D4=gain.mean(),**interval(r,gain)))
    z=pd.DataFrame(rows);z['holm']=holm(z.p);z.to_csv(OUT/'cutoffs.csv',index=False)
if __name__=='__main__':run()
