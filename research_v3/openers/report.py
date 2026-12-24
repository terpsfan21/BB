"""Paired date and weekly intervals. Positive gains improve on the reference."""
import pandas as pd,numpy as np
from scipy.stats import t
from .study import O,KEY,MAIN
from research_v3.evaluate import holm
ARCH='zero mean core rolling3 expanded lasso elastic xgb lgb cat additive hierarchical q50 possessions standalone blend stack'.split()

def cluster(d,delta,blocks=False):
    date=pd.to_datetime(d.date)
    n=len(d)
    day=delta.groupby(date).agg(['sum','size'])
    se=np.linalg.norm(day['sum']-day['size']*delta.mean())*np.sqrt(len(day)/max(len(day)-1,1))/n
    p=2*t.sf(abs(delta.mean())/se,len(day)-1) if se else 1.
    result=dict(p=p,mde80=2.80*se)
    if blocks:
        for typ,group in [('day',date),('week',date.dt.to_period('W'))]:
            rng=np.random.default_rng(1705)
            reps=np.zeros((2500,2))
            for _,v in delta.groupby(d.season):
                a=v.groupby(group.loc[v.index]).agg(['sum','size']).to_numpy()
                reps+=a[rng.integers(len(a),size=(len(reps),len(a)))].sum(1)
            result[typ+'_lo'],result[typ+'_hi']=np.quantile(reps[:,0]/reps[:,1],[.025,.975])
    return result

def score(d,yhat,reference,label,typ,block=False):
    pred=d[yhat] if isinstance(yhat,str) else yhat
    valid=pred.notna()&d[reference].notna()
    d=d[valid]
    if not len(d):return None
    y=d.move_actual; pred=pred[valid]
    e=y-pred; b=y-d[reference]
    gain=b.abs()-e.abs()
    active=pred.abs().ge(1)
    hit=(pred*y>0).where((y!=0)&pred.ne(0))
    return dict(family=typ,model=label,reference=reference,n=len(d),unique=d.muid.nunique(),mae=e.abs().mean(),base=b.abs().mean(),
        gain=gain.mean(),rmse=np.sqrt(e.pow(2).mean()),rmse_base=np.sqrt(b.pow(2).mean()),bias=-e.mean(),
        corr=pred.corr(y) if pred.std()>1e-8 else np.nan,flat=(y==0).mean(),dir_n=hit.count(),dir_acc=hit.mean(),
        abs_error=(y.abs()-pred.abs()).abs().mean(),calls=active.sum(),calls_acc=hit[active].mean(),
        avg_signed_move=(np.sign(pred)*y)[active].mean(),**cluster(d,gain,block))

def report():
    s=pd.read_parquet(O/'families.parquet')
    a=pd.read_parquet(O/'ablation_preds.parquet')
    s=s.merge(pd.read_parquet(O/'historical_ratings.parquet'),on=KEY+['book','source'],how='left',validate='1:1')
    assert len(s)==len(a)
    d=s[s.source.eq(MAIN)]
    names=ARCH+['d7','same_book','same_price','rating_only','V2_D1','V1']
    out=[];abl=[]; years=[];quality=[];cal=[]
    for bk,b in d.groupby('book'):
        for label in names:
            r=score(b,label,'zero',label,'architectures',True)
            if r:out.append(dict(book=bk,**r))
        for label,reference in [('core','V2_D1'),('expanded','core'),('expanded','V2_D1'),('same_price','same_book'),('core','d7'),('core','rating_only')]:
            r=score(b,label,reference,label,'comparison',True)
            if r:out.append(dict(book=bk,**r))
        for k in a:
            z=score(b,a.loc[b.index,k],'core',k,'ablation',True)
            sign=-1 if k.startswith('retain') else 1
            abl.append(dict(book=bk,block=k,contribution=sign*z['gain'],p=z['p'],n=z['n'],
                lo=sign*z['day_lo' if sign>0 else 'day_hi'],hi=sign*z['day_hi' if sign>0 else 'day_lo'],
                week_lo=sign*z['week_lo' if sign>0 else 'week_hi'],week_hi=sign*z['week_hi' if sign>0 else 'week_lo']))
        for yr,f in b.groupby('season'):
            for name,y in [('up',f.move_actual>0),('down',f.move_actual<0),('flat',f.move_actual==0),('two',f.move_actual.abs()>=2)]:
                prob=f['p_'+name]
                cal.append(dict(book=bk,season=yr,event=name,n=len(f),predicted=prob.mean(),observed=y.mean(),brier=(prob-y).pow(2).mean()))
            quality.append(dict(book=bk,season=yr,n=len(f),width=(f.q90-f.q10).mean(),coverage=f.move_actual.between(f.q10,f.q90).mean(),crossed=(f.q90<f.q10).sum()))
    for (bk,yr,src),f in s.groupby(['book','season','source']):
        for name in names:
            r=score(f,name,'zero',name,src)
            if r:years.append(dict(book=bk,season=yr,**r))
    for filename,rows in [('families',out),('ablations',abl),('by_season',years),('calibration',cal),('intervals',quality)]:
        table=pd.DataFrame(rows)
        if 'p' in table:table['holm']=holm(table.p)
        table.to_csv(O/(filename+'.csv'),index=False)
    shifted=[]
    for (bk,yr),q in d.groupby(['book','season']):
        ov=q.open_over; un=q.open_under
        p=lambda x:np.where(x>0,100/(100+x),-x/(100-x))
        q=q.assign(skew=p(ov)/(p(ov)+p(un))-.5)
        for k,j in [('all',q),('december',q[q.date.dt.month.eq(12)]),('dec_9_21',q[q.date.dt.month.eq(12)&q.date.dt.day.between(9,21)]),('equal_prices',q[q['skew'].eq(0)]),('within10',q[q.move_actual.abs()<=10])]:
            if len(j)<20: continue
            for c in ['core','expanded','rating_only','skew','open_total']:
                u=j[j[c].notna()]
                if len(u)<20:continue
                a=u[c]; y=u.move_actual
                shifted.append(dict(book=bk,season=yr,subset=k,model=c,n=len(a),mean=a.mean(),observed=y.mean(),sd=a.std(),r=a.corr(y) if a.std()>1e-9 else np.nan,
                    dir_hit=(a*y>0).where(y.ne(0)&a.ne(0)).mean(),gain=(y.abs()-(y-a).abs()).mean() if c not in ['skew','open_total'] else np.nan))
    pd.DataFrame(shifted).to_csv(O/'shift.csv',index=False)
    print(pd.read_csv(O/"families.csv")[['book','model','reference','n','gain','holm']].round(4).to_string(index=False))
if __name__=='__main__':report()
