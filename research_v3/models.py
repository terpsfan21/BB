"""Nested by decision day UTC. Counterfactual result receipt is isolated from V3B."""
import json
import numpy as np,pandas as pd
from .panel import OUT,probs,payout
SINGLE=['point','chg','skew','loglead','velocity','age_at_decision']
MULTI=['disagreement','pin_gap','pin_chg','range','peers']
FEATURES=SINGLE+MULTI+['a_gap']
CHOICES=(.1,1.,10.)
def ridge(x,y,z,a):
    center=x.mean(0)
    scale=x.std(0)
    scale[scale<1e-6]=1.
    x=(x-center)/scale
    # shrink the intercept as well as slopes toward the unchanged market
    x=np.column_stack([np.ones(len(x)),x])
    b=np.linalg.solve(x.T@x+np.eye(x.shape[1])*len(y)*a,x.T@y)
    return b[0]+((z-center)/scale)@b[1:],dict(mean=center.tolist(),scale=scale.tolist(),beta=b.tolist(),alpha=a)
def predict(d,cols,target,ready,label,registry,weights,start=45):
    x=d[cols].to_numpy(float)
    x[~np.isfinite(x)]=0.  # missing cross-book gaps default to zero, peer count is explicit
    y=(d[target]-d.point).to_numpy()
    out=np.full(len(y),np.nan)
    prior=(d.day<d.day.min()).to_numpy()
    dates=sorted(d.day.unique())
    eligible=d[cols].notna().all(axis=1) if label=='V3E' else d.point.notna()
    for day in dates:
        train=(eligible & d[ready].lt(day)&d.day.lt(day)&d[target].notna()).to_numpy()
        test=(eligible & d.day.eq(day)).to_numpy()
        if train.sum()<start or not test.any():continue
        assert d.loc[train,ready].max()<day
        scores=np.zeros(3);n=0
        for val in [v for v in dates if v<day][-4:]:
            u=train&(d[ready]<val).to_numpy()&(d.day<val).to_numpy()
            v=train&(d.day==val).to_numpy()
            if u.sum()<22 or not v.any():continue
            n+=v.sum()
            for j,a in enumerate(CHOICES):
                pr,_=ridge(x[u],y[u],x[v],a)
                scores[j]+=np.sum((pr-y[v])**2)
        alpha=CHOICES[scores.argmin()] if n>=20 else 1.
        out[test],model=ridge(x[train],y[train],x[test],alpha)
        h=d.horizon.iloc[0]
        weights[h+'_'+label]=dict(features=cols,trained_before=str(day),**model)
        registry.append(dict(h=h,model=label,cutoff=day,labels=ready,last_label=d.loc[train,ready].max(),train=train.sum(),test=test.sum(),inner_n=n,alpha=alpha))
    d[label]=d.point+out
def fit():
    p=pd.read_parquet(OUT/'panel.parquet')
    folds=[]; weights={};tables=[]
    for h,d in p.groupby('horizon'):
        d=d.sort_values('decision').reset_index(drop=True)
        d['movement_known']=d[['commence_utc','tip']].max(axis=1)
        d['assumed']=d.tip+pd.Timedelta('48h')
        # Never substitute a later grade or score when learning the close.
        for v,f in [('B_single',SINGLE),('B_market',SINGLE+MULTI),('V3B',FEATURES),('B_reports',FEATURES+['inj','report'])]:
            predict(d,f,'close','movement_known',v,folds,weights)
        for v,f,r in [('C_strict',FEATURES,'settled_utc'),('C_single',SINGLE,'assumed'),('C_no_A',SINGLE+MULTI,'assumed'),('V3C',FEATURES,'assumed'),('C_reports',FEATURES+['inj','report'],'assumed')]:
            predict(d,f,'total',r,v,folds,weights)
        d['b_hat']=d.V3B-d.point
        d['c_hat']=d.V3C-d.point
        predict(d,['a_gap','b_hat','c_hat','disagreement'],'total','assumed','V3E',folds,weights,25)
        tables.append(d)
    p=pd.concat(tables,ignore_index=True)
    p.to_parquet(OUT/'scored.parquet',index=False)
    pd.DataFrame(folds).to_csv(OUT/'folds.csv',index=False)
    (OUT/'weights.json').write_text(json.dumps(weights,indent=2,allow_nan=False))
    print(p.groupby('horizon')[['V3B','V3C','C_strict','V3E']].count())
if __name__=='__main__':fit()
