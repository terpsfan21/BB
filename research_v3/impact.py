"""Conditional accuracy, confirmed observation, and paper economics by source."""
import pandas as pd,numpy as np
from .speed import *
def intervals(d,x):
    l,h,wl,wh,p,mde=bootstrap(d,x)
    return dict(date_lo=l,date_hi=h,week_lo=wl,week_hi=wh,p=p,mde80=mde)
def price_fit(d):
    a=pd.read_parquet('data/processed/odds_books.parquet')
    a=a[(a.book=='DraftKings')&a.is_close_field&a.open_total.between(90,220)&a.total.between(90,220)&a.open_over.abs().between(100,200)&a.open_under.abs().between(100,200)].copy()
    a['opening']=a.open_total
    a['skew']=fair(a.open_total,a.open_over,a.open_under)-a.open_total
    a['actual']=a.total-a.open_total
    assert a.season.max()==2026
    for y in [2024,2026,0]:
        r=a if not y else a[a.season==y]
        x=['opening','skew']
        pred,model=ridge(r[x].values,r.actual.values,d[x].values,.05)
        d['transfer'+str(y)]=pred
        (S/('price'+str(y)+'.json')).write_text(json.dumps(model))
    return d
def metrics(d,k,panel,y='actual'):
    a=d.dropna(subset=[y,k]);actual=a[y];pr=a[k]
    e=pr-actual;lift=actual.abs()-e.abs()
    nz=(actual!=0)
    return dict(panel=panel,target=y,model=k,n=len(a),days=a.date.nunique(),from_zero=actual.abs().mean(),mae=e.abs().mean(),rmse=np.sqrt((e**2).mean()),base_rmse=np.sqrt((actual**2).mean()),gain=lift.mean(),corr=pr.corr(actual) if pr.std()>0 else np.nan,sign_n=nz.sum(),sign_accuracy=(pr[nz]*actual[nz]>0).mean(),up_if_moved=(actual[nz]>0).mean(),signed_clv=(np.sign(pr)*actual).mean(),mean_prediction=pr.mean(),mean_actual=actual.mean(),**intervals(a,lift))
def grade(d,k,panel,limit,delay=0,points=0,cents=0):
    s=d[(d[k].abs()>=limit)&d[k].ne(0)]
    if delay:s2=s[np.where(s[k]>0,s['ov'+str(delay)],s['un'+str(delay)])]
    else:s2=s
    b=s2[s2.total.notna()].sort_values(['date','espn_id'])
    side=np.sign(b[k]);line=b.opening+points*side
    px=np.where(side>0,b.price1,b.price2)
    price=px-cents
    price=np.where((px>0)&(price<100),price-200,price)
    profit=payout(price)
    win=(b.total-line)*side
    net=np.where(win>0,profit,np.where(win<0,-1,0))
    bal=np.cumsum(np.r_[0.,net])
    # Translate closing probabilities to the entry strike. Model-based price CLV per unit.
    o,u=probs(b.fair_close,line)
    ev=pd.Series(np.where(side>0,o*profit-u,u*profit-o),index=b.index)
    roi=net.mean() if len(net) else np.nan
    return dict(panel=panel,model=k,cut=limit,delay=delay,points=points,cents=cents,opps=len(d),signals=len(s),visible=len(s2),graded=len(b),wins=(win>0).sum(),pushes=(win==0).sum(),roi=roi,units=bal[-1],per_signal=bal[-1]/max(len(s),1),per_opportunity=bal[-1]/max(len(d),1),dd=(np.maximum.accumulate(bal)-bal).max(),closes=b.closing.count(),clv=(side*(b.closing-line)).mean(),priced_clv=ev.mean(),**intervals(b,net))
def save(rows,name):
    x=pd.DataFrame(rows)
    if 'p' in x:x['holm']=holm(x.p)
    x.to_csv(S/(name+'.csv'),index=False)
def archive():
    a=pd.read_parquet(OUT/'openers/families.parquet')
    a=a[a.source.eq('explicit')].copy()
    a['date']=pd.to_datetime(a.date).dt.strftime('%Y-%m-%d')
    a['fair_close']=fair(a.close_total,a.over_odds,a.under_odds)
    a=a.rename(columns={'open_total':'opening','close_total':'closing','open_over':'price1','open_under':'price2'})
    out=[];bins=[]
    for (book,year),d in a.groupby(['book','season']):
        for k in ['core','expanded','V1','V2_D1','same_book']:
            r=d.dropna(subset=[k])
            if r.empty:continue
            for th in [0,.5,1,2]:
                for pt,cent in [(0,0),(.5,0),(1,5),(2,10)] if th==1 else [(0,0)]:
                    out.append(grade(r,k,book+' '+str(year),th,0,pt,cent))
        for bucket,r in d.groupby(pd.cut(d.core.abs(),[-1,.25,.5,1,2,100]),observed=True):
            bins.append(dict(panel=book+' '+str(year),bucket=str(bucket),n=len(r),predicted=r.core.abs().mean(),realized=(np.sign(r.core)*r.move_actual).mean(),no_move=r.move_actual.eq(0).mean(),up_hit=(r.core*r.move_actual>0).mean(),score_edge=(np.sign(r.core)*(r.total-r.opening)).mean()))
    save(out,'archive_paper');save(bins,'magnitude')
def report():
    d=price_fit(pd.read_csv(S/'predictions.csv'))
    d['alt']=d.reported_close-d.opening
    use=d.bracket&d.expected_move.notna()
    strict=d.prior_peer&d.recent_delivery
    panels={'primary':d[use],'all':d[d.expected_move.notna()],'prior_peer':d[use&strict],'launch_proxy':d[use&strict&~d.earlier_espn&d.same_open],'archive_transfer':d[d.bracket],'all_collected':d}
    rows=[];bets=[];speed=[];cal=[];flow=[]
    for name,a in panels.items():
        flow.append(dict(panel=name,events=len(a),close=a.actual.count(),espn_match=a.same_open.sum(),earlier=a.earlier_espn.sum(),pre_market_proxy=a.before_all.sum(),lead_hours=(time(a.observed)-time(a['asof'])).dt.total_seconds().median()/3600))
        methods=['expected_move','basket','without_pre','no_peer','price','peer_only','peer_raw','unshrunk','transfer0','transfer2024','transfer2026'] if name not in ['archive_transfer','all_collected'] else ['transfer0','transfer2024','transfer2026','unshrunk']
        for k in methods:
            rows.append(metrics(a,k,name))
            if name=='primary':rows.append(metrics(a,k,name,'alt'))
        if name in ['primary','archive_transfer','launch_proxy']:
            for k in (['expected_move','transfer0'] if name!='archive_transfer' else ['transfer0']):
                for delay in [0,*DELAYS]:
                    for th in [0,.5,1,2]:
                        bets.append(grade(a,k,name,th,delay))
                for pt,cents in [(.5,0),(1,0),(2,0),(0,5),(0,10),(1,5),(2,10)]:
                    bets.append(grade(a,k,name,1,2,pt,cents))
        if name in ['archive_transfer','all_collected']:continue
        for h in LEADS:
            t='by'+str(h);p='p_'+str(h);b='prior_'+str(h)
            risk=a[(a.mins>=h)&a[p].notna()]
            r=risk.dropna(subset=[t])
            y=r[t]
            e=(r[p]-y)**2;baseline=(r[b]-y)**2
            speed.append(dict(panel=name,h=h,risk=len(risk),known=len(r),censored=len(risk)-len(r),events=y.sum(),lower=y.sum()/len(risk),upper=(y.sum()+len(risk)-len(r))/len(risk),pred=r[p].mean(),rate=y.mean(),brier=e.mean(),base=baseline.mean(),**intervals(r,baseline-e)))
        b=a.dropna(subset=['actual','p_up'])
        for state,value in [('down',-1),('flat',0),('up',1)]:
            y=b.sign.eq(value).astype(float)
            p=b['p_'+state]
            cal.append(dict(panel=name,state=state,n=len(b),rate=y.mean(),pred=p.mean(),brier=((p-y)**2).mean(),prior=((b['prior_'+state]-y)**2).mean()))
    save(rows,'movement');save(bets,'execution');save(speed,'speed');save(cal,'direction');save(flow,'flow')
    # Keep individual observations local. Aggregate diagnostics are the distributable results.
    a=d[use&d.actual.notna()].copy()
    a['band']=pd.cut(a.expected_move,[-np.inf,-1,-.5,0,.5,1,np.inf])
    save([dict(bucket=str(b),n=len(v),forecast=v.expected_move.mean(),actual=v.actual.mean(),first_step=v.first_delta.mean(),positive=v.actual.gt(0).mean(),zero=v.actual.eq(0).mean(),negative=v.actual.lt(0).mean()) for b,v in a.groupby('band',observed=True)],'first_bins')
    save([dict(day=day,**{k:v for k,v in metrics(g,'expected_move','daily').items() if k in ['mae','gain','n','from_zero','sign_accuracy']}) for day,g in a.groupby('observed_day')],'daily')
    save([dict(h=h,events=len(d),observed=int(d['by'+str(h)].count()),changed=int(d['by'+str(h)].sum()),both_terms_retained=int((d['ov'+str(h)]&d['un'+str(h)]).sum()) if h in DELAYS else None) for h in LEADS],'paths')
if __name__=='__main__':
    report()
    archive()
