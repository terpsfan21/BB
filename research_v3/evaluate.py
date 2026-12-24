"""Forecast tests, uncertainty, and zero-stake same-snapshot hypotheticals."""
import numpy as np,pandas as pd
from scipy.stats import t as student
from .panel import OUT,probs,payout,HORIZONS
def bootstrap(d,x):
    a=pd.DataFrame({'value':np.asarray(x),'date':d.date.values}).dropna().groupby('date').value.agg(['sum','size'])
    if len(a)<3:return [np.nan]*6
    # Complete calendar. Date clusters and circular seven-day moving blocks.
    b=a.to_numpy()
    rng=np.random.default_rng(7495)
    def ci(v):
        valid=v[:,1]>0
        return list(np.quantile(v[valid,0]/v[valid,1],[.025,.975]))
    daily=ci(b[rng.integers(len(b),size=(3000,len(b)))].sum(1))
    days=pd.to_datetime(a.index)
    c=a.set_axis(days).reindex(pd.date_range(days.min(),days.max()),fill_value=0).to_numpy()
    week=[np.nan]*2
    if len(c)>7:
        ix=(rng.integers(len(c),size=(3000,(len(c)+6)//7,1))+np.arange(7))%len(c)
        week=ci(c[ix.reshape(3000,-1)[:,:len(c)]].sum(1))
    mean=b[:,0].sum()/b[:,1].sum()
    se=np.linalg.norm(b[:,0]-mean*b[:,1])*np.sqrt(len(b)/(len(b)-1))/b[:,1].sum()
    return daily+week+[2*student.sf(abs(mean)/se,len(b)-1) if se>0 else np.nan,se*2.80]
def holm(s):
    z=s.dropna().sort_values()
    return (z*np.arange(len(z),0,-1)).cummax().clip(upper=1).reindex(s.index)
def summary(d,m,ref,target,kind):
    d=d.dropna(subset=[m,ref,target])
    if len(d)==0:return
    e=d[m]-d[target];f=d[ref]-d[target]
    gain=f.abs()-e.abs()
    lo,hi,wlo,whi,p,mde=bootstrap(d,gain)
    return dict(h=d.horizon.iloc[0],sample=kind,target=target,model=m,reference=ref,n=len(d),days=d.date.nunique(),bias=e.mean(),mae=e.abs().mean(),rmse=np.sqrt((e**2).mean()),base_mae=f.abs().mean(),base_rmse=np.sqrt((f**2).mean()),gain=gain.mean(),lo=lo,hi=hi,week_lo=wlo,week_hi=whi,p=p,mde80=mde)
def paper(d,m,scheduled):
    d=d.dropna(subset=[m,'total']).sort_values(['tip','espn_id']).copy()
    if d.empty:return
    k=d.point
    ov,un=probs(d[m],k,17)
    ev1=ov*payout(d.price1)-un
    ev2=un*payout(d.price2)-ov
    side=np.where(ev1>=ev2,1,-1)
    odds=np.where(side>0,d.price1,d.price2)
    sel=np.maximum(ev1,ev2)>.02
    win=(d.total-k)*side
    net=np.where(win>0,payout(odds),np.where(win<0,-1,0))
    g=d[sel]
    u=np.cumsum(np.r_[0,net[sel]])
    po=ov/(ov+un); nonpush=d.total!=k
    y=(d.total>k).astype(float)
    o2,u2=probs(d.closefair,k,17)
    pv=np.where(side>0,o2,u2)*payout(odds)-np.where(side>0,u2,o2)
    ci=bootstrap(g,net[sel])
    return dict(h=d.horizon.iloc[0],model=m,n=len(d),brier=((po-y)**2)[nonpush].mean(),bias_prob=(po-y)[nonpush].mean(),coverage90=((d[m]-d.total).abs()<=1.645*17).mean(),selections=len(g),wins=(win[sel]>0).sum(),push=(win[sel]==0).sum(),units=u[-1],roi=(u[-1]/len(g) if len(g) else np.nan),lo=ci[0],hi=ci[1],week_lo=ci[2],week_hi=ci[3],p=ci[4],mde=ci[5],per_quote=u[-1]/len(d),per_scheduled=u[-1]/scheduled,max_dd=(np.maximum.accumulate(u)-u).max(),clv_n=g.close.count(),clv=((d.close-k)*side)[sel].mean(),priced_clv=np.nanmean(pv[sel]) if g.close.count() else np.nan)
def evaluate():
    p=pd.read_parquet(OUT/'scored.parquet')
    cnt=pd.read_csv(OUT/'opportunities.csv').set_index('horizon')
    rows=[];bets=[];cal=[];tim=[]
    allm=['Market','V1','V2_replay','V3A','V3B','V3C','V3D','V3E']
    for h,d in p.groupby('horizon'):
        r=d.dropna(subset=['close'])
        tim.append(dict(horizon=h,scored=len(d),close_n=len(r),abs_left=(r.close-r.point).abs().mean(),signed_left=(r.close-r.point).mean(),pct_moved=(r.close!=r.point).mean(),available_v3a=d.V3A.count(),reported_events=d.report.sum(),score_ready=(d.settled_utc<d.decision).sum()))
        for target in ['total','close','close_total']:
            common=d.dropna(subset=allm+[target])
            for m in allm:
                rows.append(summary(d,m,'Market',target,'pair'))
                rows.append(summary(common,m,'Market',target,'common'))
        for a,b,y in [('V3B','B_single','close'),('V3B','B_market','close'),('B_reports','V3B','close'),('V3C','C_no_A','total'),('V3C','C_single','total'),('C_reports','V3C','total'),('V3E','V3C','total'),('V3B','V3D','close')]:
            rows.append(summary(d,a,b,y,'ablation'))
        for m in allm:
            bets.append(paper(d,m,cnt.loc[h,'scheduled_in_window']))
            r=d[d[m].notna()&(d.total!=d.point)].copy()
            ov,un=probs(r[m],r.point,17)
            r['prob']=ov/(ov+un)
            r['over']=(r.total>r.point).astype(float)
            for bucket,b in r.groupby(pd.cut(r.prob,[0,.4,.45,.5,.55,.6,1]),observed=True):
                cal.append(dict(h=h,model=m,interval=str(bucket),n=len(b),probability=b.prob.mean(),observed=b.over.mean()))
    for filename,data in [('tests',rows),('hypothetical',bets),('calibration',cal)]:
        s=pd.DataFrame([z for z in data if z])
        if 'p' in s:s['holm']=holm(s.p)
        s.to_csv(OUT/(filename+'.csv'),index=False)
    cnt.join(pd.DataFrame(tim).set_index('horizon')).to_csv(OUT/'horizons.csv')
if __name__=='__main__':evaluate()
