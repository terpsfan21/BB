"""Forecast signed close minus open using older seasons only."""
import json
import numpy as np, pandas as pd
from scipy import sparse
from sklearn.linear_model import Ridge, LogisticRegression, Lasso, ElasticNet
from sklearn.preprocessing import SplineTransformer, OneHotEncoder
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from research_v2.estimator import fit_grid, apply_head, GRID
from research_v2.features import movement_design
from research_v2.lab import REMOVE
from research_v2.market.stress import history
from research_v3.basket.internal import BLOCKS
from .data import O,F,raw,KEY

MAIN='explicit'
def matrix(s,key='x'):
    b=pd.read_parquet(O/(key+'.parquet')).iloc[s.rowid].set_axis(s.index)
    if key=='extra':return b
    x=movement_design(b.drop(columns='pre'),s.open_total)
    x['simple_gap']=b.pre-s.open_total
    return x
def base_mask(s):return s.source.isin(['mixed',MAIN])
def simple(a,b,y,pen=.002):
    return Ridge(alpha=pen*len(a)).fit(a,y).predict(b)
def zscore(x,tr):return ((x-x[tr].mean())/x[tr].std().replace(0,1)).clip(-5,5)
def first():
    s=pd.read_parquet(O/'sample.parquet')
    a=pd.read_parquet('work/replicate/ans.parquet')
    v=history(a,F)
    v=v[KEY+['book','movement_pred','v1','p']].rename(columns={'movement_pred':'V2_D1','v1':'V1','p':'V2_over'})
    s=s.merge(v,on=KEY+['book'],how='left',validate='m:1')
    s.loc[s.source.eq('independent_schedule'),['V2_D1','V1','V2_over']]=np.nan
    x=matrix(s)
    ex=matrix(s,'extra')
    y=s.move_actual
    loss=np.zeros(len(GRID))
    records=[]
    for yr in [2017,2018,2019,2020,2021,2024,2025,2026,2027]:
        tr=s.season.lt(yr)&base_mask(s)
        te=s.season.eq(yr)
        choose=loss.argmin() if loss.sum() else GRID.index(.2)
        models=fit_grid(x[tr],y[tr])
        records.append(dict(year=yr,alpha=GRID[choose],training=int(tr.sum()),last=int(s.season[tr].max())))
        assert s.season[tr].max()<yr
        if yr==2027:
            (O/'core.json').write_text(json.dumps(models[choose],indent=1))
            break
        s.loc[te,'core']=apply_head(models[choose],x[te])
        hold=te&base_mask(s)
        for j,m in enumerate(models):
            loss[j]+=np.square(apply_head(m,x[hold])-y[hold]).sum()
        if yr<2024:continue
        further=tr & s.core.notna()
        # Forecast probabilities of any movement and direction given a change.
        old=s.loc[further]
        def p(active,v,t,lab):
            mod=LogisticRegression(C=1.,max_iter=500)
            return mod.fit(v[active],lab[active]).predict_proba(t)[:,1]
        f=pd.DataFrame(dict(pred=s.core,abs_pred=s.core.abs(),missing=x.no_vintage,early=x.early))
        s.loc[te,'p_up_if_moved']=p(further&y.ne(0),f[['pred']],f.loc[te,['pred']],y.gt(0))
        s.loc[te,'p_moves']=p(further,f.drop(columns='pred'),f.loc[te].drop(columns='pred'),y.ne(0))
        s.loc[te,'p_two']=p(further,f.drop(columns='pred'),f.loc[te].drop(columns='pred'),y.abs().ge(2))
        # Older seasons with explicit (not last) quotes, same target sportsbook only.
        for book in ['DraftKings','ESPN BET']:
            pre=tr&s.book.eq(book)&s.source.eq(MAIN)
            cur=te&s.book.eq(book)&s.source.eq(MAIN)
            if pre.any() and cur.any():
                def imp(k):return np.where(k>0,100/(100+k),-k/(100-k))
                ov,un=imp(s.open_over),imp(s.open_under)
                for name,features in [('same_book',x),('same_price',x.assign(skew=ov/(ov+un)-.5,hold=ov+un-1))]:
                    z=zscore(features,pre)
                    s.loc[cur,name]=simple(z[pre],z[cur],y[pre],GRID[choose])
    s['p_up']=s.p_moves*s.p_up_if_moved
    s['p_down']=s.p_moves*(1-s.p_up_if_moved)
    s['p_flat']=1-s.p_moves
    s['direction']=np.sign(s.core)
    pd.DataFrame(records).to_csv(O/'choices.csv',index=False)
    s.to_parquet(O/'base.parquet',index=False)
    s[s.season.ge(2024)].to_parquet(O/'oof.parquet',index=False)
    v=s[s.source.eq(MAIN)].copy()
    v['err']=(v.move_actual-v.core).abs()
    v['unchanged']=v.move_actual.abs()
    v['hit']=v.core.mul(v.move_actual).gt(0).where(v.move_actual!=0)
    print(v.groupby(['book','season'])[['err','unchanged','hit']].mean(),flush=True)
if __name__=='__main__':
    with threadpool_limits(limits=1):first()
