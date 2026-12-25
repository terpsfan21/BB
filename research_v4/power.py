"""Paired planning calculations. Development estimates are not a stopping rule."""
import numpy as np,pandas as pd
from .economics import grade,OUT
from scipy.stats import norm
from math import ceil
Z=norm.ppf(.975)+norm.ppf(.8)

def variance(d,y):
    x=np.asarray(y);v=x.var(ddof=1);a=x-x.mean();n=len(y)
    def inflation(group):
        s=pd.Series(a).groupby(np.asarray(group)).sum()
        return (s@s)/((len(s)-1)/len(s)*n*v) if len(s)>1 else np.nan
    # Shared team cluster diagnostic sums both team memberships then subtracts diagonal.
    teams=pd.Series(np.r_[a,a]).groupby(np.r_[d.team1,d.team2]).sum()
    shared=(teams@teams-a@a)/(n*v)
    day=inflation(d.date);week=inflation(d.date.dt.to_period('W'))
    return dict(sample=n,sd=np.sqrt(v),days=d.date.nunique(),date_deff=day,
        week_deff=week,team_deff=shared,deff=max(1.25,day,week,shared))
def run():
    q=pd.read_parquet(OUT/'candidates.parquet').query("book=='DraftKings' and source=='explicit'")
    b=q[q.date.dt.month<=4].copy()
    d=pd.read_csv('work3/speed/predictions.csv')
    a=d[d.bracket&d.expected_move.notna()].dropna(subset=['actual']).copy()
    a['date']=pd.to_datetime(a.date);a['team1']=a.away_id;a['team2']=a.home_id
    z=a[a.actual!=0].copy()
    n=len(b)/2;dates=b.date.nunique()/2
    rows=[];sims=[]
    for tag,ready,bracket,paired,retained,rate in [
        ('current_no_overlap',0,240/436,189/240,7/8,8/240),
        ('pilot_like',.8,240/436,189/240,7/8,8/240),
        ('reliable_sparse',.95,.9,.95,.90,8/240),
        ('reliable_archive_rate',.95,.9,.95,.90,(b.G.abs()>=1).mean())]:
        openings=n*ready*bracket;scored=openings*paired
        selected=openings*rate;held=selected*retained
        sims.append(dict(case=tag,dates=dates,schedule=n,readiness=ready,
            bracket_share=bracket,close_share=paired,threshold_share=rate,retain=retained,
            forecasts=openings,paired=scored,changed=scored*len(z)/len(a),signals=selected,retained=held,retained_paired=held*paired))
    cases=pd.DataFrame(sims)
    cases.to_csv(OUT/'capacity.csv',index=False)
    def add(name,sample,values,effects,population):
        ix=np.isfinite(values)
        meta=variance(sample[ix],values[ix])
        for h in effects:
            base=(Z*meta['sd']/h)**2
            N=ceil(base*meta['deff'])
            for s in sims[1:]:
                available=s[population]
                rows.append(dict(endpoint=name,**meta,effect=h,iid_n=ceil(base),cluster_n=N,
                    stress_n=ceil(base*max(2,meta['deff'])),scenario=s['case'],available=available,
                    game_dates=ceil(N*dates/available),schedule_days=ceil(N*104/available),
                    minimum_detectable=Z*meta['sd']*np.sqrt(meta['deff']/available),
                    approx_power=norm.cdf(np.sqrt(available/meta['deff'])*h/meta['sd']-norm.ppf(.975))))
    effects=[.025,.0268,.05,.075,.10,.15]
    add('MAE_reduced',a,abs(a.actual)-abs(a.actual-a.expected_move),effects,'paired')
    add('MAE_expanded_archived',q,abs(q.move_actual)-abs(q.move_actual-q.G),effects,'paired')
    add('direction_minus_up',z,(z.actual*z.expected_move>0).astype(float)-(z.actual>0).astype(float),[.025,.05,.075,.1],'changed')
    u=q[q.G.abs()>=1].reset_index(drop=True)
    val=grade(u,'G')
    add('signed_CLV',u,val.clv,[.1,.25,.5,1.0],'retained_paired')
    add('price_CLV',u,val.ev17,[.005,.01,.02,.03],'retained_paired')
    add('ROI',u,val.roi,[.01,.02,.03,.05,.08],'retained')
    pd.DataFrame(rows).to_csv(OUT/'power.csv',index=False)
if __name__=='__main__':run()
