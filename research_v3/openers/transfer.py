"""Refit a reduced ratings-only sibling to transfer to observed first quotes."""
import json
import pandas as pd,numpy as np
from .data import O,raw,early
from .study import base_mask,fit_grid,GRID,apply_head
from research_v3.evaluate import bootstrap
def transfer():
    s=pd.read_parquet(O/'base.parquet')
    g=raw()
    p=early.snapshots(g,lag=4)
    x=early.design(p).iloc[s.rowid].set_axis(s.index)
    x['opener']=s.open_total
    y=s.move_actual
    good=base_mask(s)&x.notna().all(axis=1)
    loss=np.zeros(len(GRID))
    for yr in [2017,2018,2019,2020,2021,2024,2025,2026,2027]:
        tr=good&s.season.lt(yr)
        te=good&s.season.eq(yr)
        models=fit_grid(x[tr],y[tr])
        pick=loss.argmin() if loss.sum() else GRID.index(.2)
        if yr==2027:break
        for j,m in enumerate(models):
            pred=apply_head(m,x[te])
            if j==pick:s.loc[te,'rating_only']=pred
            loss[j]+=np.square(pred-y[te]).sum()
    model=models[pick]
    (O/'rating_only.json').write_text(json.dumps(model,indent=1))
    s[s.source.eq('explicit')][['season','muid','book','source','rating_only']].to_parquet(O/'historical_ratings.parquet',index=False)
    f=pd.read_csv('work3/speed/predictions.csv')
    f['asof']=pd.to_datetime(f['asof'],utc=True)
    f['observed']=pd.to_datetime(f.observed,utc=True)
    assert (f['asof']<f.observed).all()
    pred=pd.read_csv('data/forward/predictions.csv')
    pred=pred[(pred.kind=='prospective')&(pred.model=='frozen_v1')].sort_values('run_ts_utc').drop_duplicates('espn_id')
    pred=pred[['espn_id','season','game_date','team1_away','team2_home','neutral','run_ts_utc']]
    f=f.merge(pred,on='espn_id',validate='1:1')
    assert (pd.to_datetime(f.run_ts_utc,utc=True)<f['asof']).all()
    dates=pd.read_csv('work3/basket/forecasts.csv')[['espn_id','ratings_date','asof']]
    dates['asof']=pd.to_datetime(dates['asof'],utc=True)
    f=f.merge(dates,on=['espn_id','asof'],validate='1:1')
    assert (pd.to_datetime(f.ratings_date,utc=True)+pd.Timedelta('1d10h28min')<=f['asof']).all()
    for i,name in [(1,'team1_away'),(2,'team2_home')]:
        r=pd.read_csv('data/forward/rating_history.csv')[['snapshot','team','adjoe','adjde','adjt']]
        r.columns=['ratings_date',name]+[z+str(i) for z in ['adjoe','adjde','adjt']]
        f=f.merge(r,on=['ratings_date',name],validate='m:1')
    dated=f.copy()
    dated['date']=pd.to_datetime(dated.game_date)
    xnew=early.design(dated).assign(opener=f.opening)
    assert xnew.notna().all().all()
    f['rating_only']=apply_head(model,xnew)
    f['age_days']=(pd.to_datetime(f.game_date)-pd.to_datetime(f.ratings_date)).dt.days
    f[['espn_id','observed','asof','rating_only','age_days']].to_csv(O/'transfer.csv',index=False)
    reports=[]
    for label,t in [('all',f),('D4',f[f.age_days.ge(4)]),('bracket',f[f.bracket]),('bracket_fresh',f[f.bracket&f.recent_delivery]),('same_open',f[f.same_open]),('D4_bracket_fresh',f[f.age_days.ge(4)&f.bracket&f.recent_delivery])]:
        d=t.dropna(subset=['actual'])
        if not len(d):continue
        err=d.actual-d.rating_only
        gain=d.actual.abs()-err.abs()
        lo,hi,wlo,whi,p,mde=bootstrap(d,gain)
        changed=d[d.actual!=0]
        reports.append(dict(label=label,observed=len(t),graded=len(d),mae=err.abs().mean(),base=d.actual.abs().mean(),gain=gain.mean(),
            rmse=(err.pow(2).mean())**.5,base_rmse=(d.actual.pow(2).mean())**.5,nonflat=len(changed),correct=(changed.actual*changed.rating_only>0).mean(),
            lo=lo,hi=hi,wlo=wlo,whi=whi,p=p,mde=mde))
    stats=pd.DataFrame(reports)
    stats.to_csv(O/'transfer_stats.csv',index=False)
    print(stats.round(4).to_string(index=False))
if __name__=='__main__':transfer()
