"""Archive pricing sensitivities. One unit risk, cash refunds. No observed acceptance."""
import numpy as np,pandas as pd
from research_v3.panel import fair,probs,payout
from .models import MODELS,OUT

BINS=[0,.5,1,1.5,2,2.5,3,4,5,np.inf]
def grade(d,k):
    p=d[k].to_numpy()
    side=np.sign(p);actual=d.move_actual.to_numpy()
    ret=np.sign((d.total-d.open_total).to_numpy()*side)
    price=np.where(side>0,d.open_over,d.open_under)
    pay=payout(price)
    z=pd.DataFrame(dict(date=d.date.values,pred=p,y=actual,side=side,
        clv=actual*side,roi=np.where(ret>0,pay,ret),win=ret>0,push=ret==0,loss=ret<0))
    for sd in (15,17,19):
        m=fair(d.close_total,d.over_odds,d.under_odds,sd)
        o,u=probs(m,d.open_total,sd)
        z['ev'+str(sd)]=np.where(side>0,o*pay-u,u*pay-o)
    z.loc[z.side==0,['clv','roi','ev15','ev17','ev19']]=np.nan
    return z
def ci(z):
    """Weekly pairs bootstrap. All four endpoints use the same sampled weeks."""
    z=z[z.side!=0].copy()
    z['hit']=(z.clv>0)*1.
    keys=['clv','ev17','roi','hit']
    if z.ev17.isna().any():
        # Independently resample the available closing prices, keep all graded games for ROI.
        reduced=ci(z.dropna(subset=['ev17']))
        complete=ci(z.assign(ev17=0.0))
        return {**{k:v for k,v in complete.items() if not k.startswith('ev17')},**{k:v for k,v in reduced.items() if k.startswith('ev17')}}
    z['n']=1
    x=z.groupby(z.date.dt.to_period('W'))[keys+['n']].sum().to_numpy()
    n=len(x)
    if n<4:return {}
    g=np.random.default_rng(121)
    w=g.multinomial(n,np.full(n,1/n),size=2000)@x
    lo,hi=np.quantile(w[:,:-1]/w[:,[-1]],[.025,.975],axis=0)
    return {a+s:float(b) for s,val in [('_lo',lo),('_hi',hi)] for a,b in zip(keys,val)}
def summary(z,weeks):
    n=len(z);b=z[z.side!=0];s=b.clv
    if not n:return dict(games=0,over=0,under=0,signals_week=0)
    return dict(games=n,over=(z.side>0).sum(),under=(z.side<0).sum(),
        signals_week=len(b)/weeks,signed_forecast=z.pred.mean(),forecast_size=z.pred.abs().mean(),
        actual_move=z.y.mean(),realized_size=z.y.abs().mean(),flat=(z.y==0).mean(),
        correct=(s>0).mean(),incorrect=(s<0).mean(),accuracy_changed=(s[s!=0]>0).mean(),
        signed_clv=s.mean(),median_clv=s.median() if len(s) else np.nan,clv1=(s>=1).mean(),
        clv2=(s>=2).mean(),clv3=(s>=3).mean(),mean_adverse=s[s<0].mean(),
        price_clv=b.ev17.mean(),sd15=b.ev15.mean(),sd19=b.ev19.mean(),priced=b.ev17.count(),
        wins=b.win.sum(),losses=b.loss.sum(),pushes=b.push.sum(),roi=b.roi.mean(),
        net=b.roi.sum(),**ci(b))
def run():
    q=pd.read_parquet(OUT/'candidates.parquet').query("source=='explicit'")
    ranges=[];sides=[];grid=[]
    for (book,year),d in q.groupby(['book','season']):
        weeks=((d.date.max()-d.date.min()).days+1)/7
        for name,b in d.groupby([d.open_total%1,d.close_total%1]):
            grid.append(dict(book=book,season=year,opening_fraction=name[0],closing_fraction=name[1],
                n=len(b),mae_hold=b.move_actual.abs().mean(),abs15=(b.move_actual.abs()>=1.5).mean(),
                abs2=(b.move_actual.abs()>=2).mean(),exact2=(b.move_actual.abs()==2).mean(),
                abs25=(b.move_actual.abs()>=2.5).mean(),v3_p2=b.p_two.mean(),unchanged=(b.move_actual==0).mean()))
        for key,method in MODELS.items():
            g=d.dropna(subset=[key])
            if not len(g):continue
            z=grade(g,key);mag=z.pred.abs()
            base=dict(season=year,book=book,model=key,method=method,opportunities=len(d),available=len(z))
            for lo,hi in zip(BINS,BINS[1:]):
                a=z[(mag>=lo)&(mag<hi)]
                ranges.append(dict(**base,lower=lo,upper=hi,**summary(a,weeks)))
            for t in [0,.5,1,1.5,2,3]:
                for sign,side in [(0,'both'),(1,'over'),(-1,'under')]:
                    a=z[(mag>=t)&((sign==0)|(z.side==sign))]
                    sides.append(dict(**base,threshold=t,side=side,net_per_opportunity=a.roi.sum()/len(d),**summary(a,weeks)))
    for k,o in [('ranges',ranges),('sides',sides),('strike_grid',grid)]:pd.DataFrame(o).to_csv(OUT/(k+'.csv'),index=False)
if __name__=='__main__':run()
