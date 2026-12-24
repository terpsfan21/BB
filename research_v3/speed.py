"""First-listing experiment. Input provenance and path censoring precede fitting."""
import json
import numpy as np,pandas as pd
from scipy.special import ndtr
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from .panel import RAW,OUT,F,time,fair,probs,payout
from .models import ridge
from .evaluate import bootstrap,holm
S=OUT/'speed'
S.mkdir(exist_ok=True)
LEADS=(5,15,30,60,120,240)
DELAYS=(2,5,10,15,30,60)
FSET=['opening','skew','gap','peer','peer_count','pin','lead']
def trajectory(x):
    """Use elapsed seconds, break on the first dropout. Censor unknown event times."""
    sec=(x.obs_ts_utc-x.obs_ts_utc.iloc[0]).dt.total_seconds().to_numpy()
    ok=x.valid.to_numpy()&(x.commence_utc==x.commence_utc.iloc[0]).to_numpy()&(np.diff(sec,prepend=0)<=135)
    ok=np.logical_and.accumulate(ok)
    n=ok.sum(); sec=sec[:n]; q=x.iloc[:n]
    if n==0:return {}
    ch=np.flatnonzero(q.point.to_numpy()!=q.point.iloc[0])
    m=sec[ch[0]]/60 if len(ch) else np.nan
    out=dict(change_min=m,censor_min=sec[-1]/60,first_delta=q.point.iloc[ch[0]]-q.point.iloc[0] if len(ch) else np.nan)
    for h in LEADS:
        # Observation by the horizon is known only when event detected or the path brackets h.
        out['by'+str(h)]=1. if m<=h else (0. if sec[-1]>=h*60 else np.nan)
    for h in DELAYS:
        i=np.searchsorted(sec,h*60)
        out['seconds'+str(h)]=sec[i] if i<n else np.nan
        for a,c in [('ov','price1'),('un','price2')]:
            out[a+str(h)]=i<n and (not len(ch) or ch[0]>i) and (q[c].values[:i+1]==q[c].iloc[0]).all()
    return out
def make():
    t=pd.read_parquet(OUT/'totals.parquet').sort_values('obs_ts_utc')
    dk=t[t.book.eq('DraftKings')].copy()
    retired=pd.read_csv(RAW/'totals.csv')
    r=dk.drop_duplicates('pl_event')
    d=r[(r.espn_id.notna())&(r.commence_utc==r.tip)&r.valid&~r.espn_id.isin(retired.loc[retired.book=='DraftKings','espn_id'])].copy()
    d['espn_id']=d.espn_id.astype(int)
    d=d.rename(columns={'obs_ts_utc':'observed','point':'opening'})
    a=pd.read_csv(OUT/'basket/forecasts.csv')[['espn_id','asof','v3a']].rename(columns={'v3a':'pre_model'})
    a['asof']=time(a['asof'])
    d=d.merge(a,on='espn_id',validate='1:1')
    d=d[d['asof']<d.observed].copy()
    polls=pd.DatetimeIndex(time(pd.Series((RAW/'quote_polls.txt').read_text().splitlines()))).unique().sort_values()
    prev=pd.Series(polls,index=polls).shift()
    d['prev']=d.observed.map(prev)
    d['bracket']=(d.observed-d.prev).dt.total_seconds().between(105,135)
    d['recent_delivery']=d.book_ts_utc>d.prev
    comp=t[(t.book!='DraftKings')&t.valid].copy()
    comp['mu']=fair(comp.point,comp.price1,comp.price2)
    ix=['pl_event','obs_ts_utc','commence_utc']
    wide=comp.pivot(index=ix,columns='book',values='mu').reset_index()
    d=d.merge(wide.rename(columns={'obs_ts_utc':'observed'}),how='left',on=['observed','pl_event','commence_utc'])
    cols=['Pinnacle','FanDuel','BetMGM']
    d['peer_count']=d[cols].count(axis=1)
    d['peer']=(d[cols].mean(axis=1)-d.opening).fillna(0)
    d['pin']=(d.Pinnacle-d.opening).fillna(0)
    d['prior_peer']=pd.MultiIndex.from_frame(d[['pl_event','prev']]).isin(pd.MultiIndex.from_frame(comp[ix[:2]]))
    d['skew']=fair(d.opening,d.price1,d.price2)-d.opening
    d['lead']=np.log1p(d.mins/60)
    d['gap']=d.pre_model-d.opening
    first=t.groupby('pl_event').obs_ts_utc.min()
    d['before_all']=d['asof']<d.pl_event.map(first)
    d['observed_day']=d.observed.dt.floor('D')
    d['date']=d.tip.dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')
    paths=pd.DataFrame([dict(pl_event=pid,**trajectory(g)) for pid,g in dk[dk.pl_event.isin(d.pl_event)].groupby('pl_event')])
    d=d.merge(paths,on='pl_event')
    last=dk[(dk.tip==dk.commence_utc)&dk.valid&dk.mins.le(5)].drop_duplicates('pl_event',keep='last')[['pl_event','point','obs_ts_utc','price1','price2']].rename(columns={'point':'closing','obs_ts_utc':'closed','price1':'o2','price2':'u2'})
    d=d.merge(last,on='pl_event',how='left')
    assert ((d.closed>d.observed)|d.closed.isna()).all()
    d['fair_close']=fair(d.closing,d.o2,d.u2)
    d['actual']=d.closing-d.opening
    d['sign']=np.sign(d.actual)
    v=pd.read_csv(F/'lines.csv')
    v=v[v.provider.isin(['Draft Kings','DraftKings'])].sort_values('obs_ts_utc')
    v['espn_id']=pd.to_numeric(v.espn_id,errors='coerce')
    past=v[v.observed=='pre_tip'].drop_duplicates('espn_id').set_index('espn_id')
    post=v[v.observed=='post_game'].drop_duplicates('espn_id',keep='last').set_index('espn_id')
    d['reported_open']=d.espn_id.map(past.open_total);d['reported_close']=d.espn_id.map(post.close_total)
    d['earlier_espn']=d.espn_id.map(time(past.obs_ts_utc))<d.observed
    d['same_open']=d.reported_open.eq(d.opening)
    d=d.merge(pd.read_csv(OUT/'results.csv')[['espn_id','total']],on='espn_id',how='left',validate='1:1')
    return d.sort_values('observed').reset_index(drop=True)
def fit(d):
    """Expanding day folds. Candidate validation uses earlier day blocks only."""
    specs={'expected_move':FSET,'without_pre':[v for v in FSET if v!='gap'],'basket':['gap'],'peer_only':['peer'],'price':['opening','skew'],'no_peer':['opening','skew','gap','lead']}
    d['unchanged']=0.
    d['unshrunk']=d.gap
    d['peer_raw']=d.peer
    log=[];weights={}
    for day,g in d.groupby('observed_day'):
        tr=d[(d.observed_day<day)&(d.tip<day)&d.actual.notna()]
        if len(tr)<45:continue
        assert (tr.closed<day).all()
        for label,cols in specs.items():
            losses=np.zeros(3);n=0
            for v in sorted(tr.observed_day.unique())[-4:]:
                a=tr[tr.tip<v];b=tr[tr.observed_day==v]
                if len(a)<25 or b.empty:continue
                n+=len(b)
                for j,pen in enumerate([.1,1,10]):
                    pred,_=ridge(a[cols].values,a.actual.values,b[cols].values,pen)
                    losses[j]+=np.abs(b.actual.values-pred).sum()
            alpha=[.1,1,10][losses.argmin()] if n>=20 else 1.
            pred,params=ridge(tr[cols].values,tr.actual.values,g[cols].values,alpha)
            d.loc[g.index,label]=pred
            weights[label]=dict(columns=cols,cutoff=str(day),**params)
            log.append(dict(day=day,model=label,n=len(tr),nval=n,alpha=alpha,last_label=tr.closed.max(),ntest=len(g)))
        # Three outcomes including an unchanged close, never train on the evaluation day.
        for name,tar,states in [('direction','sign',[-1,0,1])]+[('speed'+str(h),'by'+str(h),[0,1]) for h in LEADS]:
            train=tr if tar=='sign' else d[(d.tip<day)&d[tar].notna()&(d.mins>=int(tar[2:]))]
            if len(train)<30 or train[tar].nunique()<len(states):continue
            sc=StandardScaler().fit(train[FSET])
            model=LogisticRegression(C=1/len(train),max_iter=500).fit(sc.transform(train[FSET]),train[tar])
            pr=model.predict_proba(sc.transform(g[FSET]))
            weights[name]=dict(cols=FSET,mean=sc.mean_.tolist(),sd=sc.scale_.tolist(),coef=model.coef_.tolist(),intercept=model.intercept_.tolist(),classes=model.classes_.tolist(),cutoff=str(day))
            if tar=='sign':
                d.loc[g.index,['p_down','p_flat','p_up']]=pr
                d.loc[g.index,'prior_up']=(train.sign>0).mean()
                d.loc[g.index,'prior_flat']=(train.sign==0).mean()
                d.loc[g.index,'prior_down']=(train.sign<0).mean()
            else:
                d.loc[g.index,'p_'+tar[2:]]=pr[:,1]
                d.loc[g.index,'prior_'+tar[2:]]=train[tar].mean()
    pd.DataFrame(log).to_csv(S/'folds.csv',index=False)
    (S/'weights.json').write_text(json.dumps(weights,indent=2))
    return d

if __name__=='__main__':
    fit(make()).to_csv(S/'predictions.csv',index=False)
