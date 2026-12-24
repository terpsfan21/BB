"""Offline V3D. Execute from repository root: python -m research_v3.market.study."""
from argparse import ArgumentParser
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtr, ndtri

BOOKS = ['BetMGM', 'DraftKings', 'FanDuel', 'Pinnacle']
HORIZONS = [5,15,30,60,120,240,360,480,720,1440,2880,4320]
DELAYS = [0,2,5,10,15,30,60]
END = pd.Timestamp("2026-12-25",tz="UTC")
SD = 17.

def payout(a):
    a = np.asarray(a,dtype=float)
    return np.where(a>0,a/100,-100/a)

def dejuice(a,b):
    return (1+payout(b))/(2+payout(a)+payout(b))

def prices(line,mu,sd=SD):
    """Rounded Normal final. Conditional odds should exclude refunded stakes."""
    return ndtr((mu-np.floor(line)-.5)/sd),ndtr((np.ceil(line)-.5-mu)/sd)

def invert(line,q,sd=SD):
    """De-vigged over probability conditional on no push -> fair expected score."""
    x = ndtri(q)
    mu = line+sd*x
    for _ in range(5):
        po,pu = prices(line,mu,sd)
        mu += sd*(x-ndtri(po/(po+pu)))
    return mu

def quote_panel(q):
    if (q.obs_ts_utc>=END).any() or (q.commence_utc>=END).any():
        raise ValueError('Development data only')
    q=q.sort_values(['pl_event','obs_ts_utc','book']).copy()
    q['espn_id']=q.espn_id.astype('Int64')
    q['physical']=q.point.between(95,220)&(q.price1.abs()>=100)&(q.price2.abs()>=100)
    q['fresh']=q.valid & q.age.between(0,180)&q.physical&(q.mins>0)
    q['mu']=invert(q.point,dejuice(q.price1,q.price2))
    q.loc[~q.fresh,'mu']=np.nan
    keys=['pl_event','obs_ts_utc']
    if q.duplicated(keys+['book']).any():
        raise ValueError('Resolve duplicate poll-book keys before market study')
    m=q.groupby(keys).agg(tip=('commence_utc','first'),espn_id=('espn_id','first'),
                         mins=('mins','first'),tips=('commence_utc','nunique'))
    wide=q.pivot(index=keys,columns='book',values=['point','price1','price2','mu','age'])
    wide.columns=[a+'_'+b for a,b in wide]
    p=m.join(wide).reset_index()
    p['spread']=arr(p,'point').max(axis=1)-arr(p,'point').min(axis=1)
    p['ready']=np.isfinite(arr(p,'mu')).all(axis=1)&(p.tips==1)&(p.spread<=8)
    p['gap']=p.groupby('pl_event').obs_ts_utc.diff().dt.total_seconds()
    return q,p

def arr(p,col):
    return p[[col+'_'+b for b in BOOKS]].to_numpy(dtype=float)

def ahead(x,k):
    """Shift over ordered panel. Callers mask every nonconsecutive pair."""
    return np.roll(x,-k,axis=0)

def segment(p):
    same=p.ready & p.ready.shift(fill_value=False)&p.gap.between(105,135)&p.tip.eq(p.tip.shift())
    return (~same).cumsum().to_numpy()

def movement(p,out):
    # Independent counts of moves from observed receipt times. No imputed poll.
    s=segment(p)
    prev=s==ahead(s,-1)
    lines=arr(p,'point')
    q=dejuice(arr(p,'price1'),arr(p,'price2'))
    dx=lines-ahead(lines,-1)
    dq=q-ahead(q,-1)
    same=dx==0
    leader,imbalance,lag=[],[],[]
    for i,b in enumerate(BOOKS):
        shock=prev & same[:,i] & (np.abs(dq[:,i])>=.005)
        for k in [1,2,5,10]:
            ok=s==ahead(s,k)
            f=np.sign(ahead(lines[:,i],k)-lines[:,i])
            m=shock&ok
            imbalance.append(dict(book=b,polls=k,price_shocks=sum(shock),observed=sum(m),
                                  same_direction=sum(m&(f*np.sign(dq[:,i])>0)),
                                  opposite=sum(m&(f*np.sign(dq[:,i])<0)),stationary=sum(m&(f==0))))
        for j,c in enumerate(BOOKS):
            if i==j: continue
            tied=prev & ~same[:,i] & ~same[:,j]
            start=prev & ~same[:,i] & same[:,j]
            old=lines[:,i]-dx[:,i]-lines[:,j]
            for filt,mask in [('all',start),('from_equal',start&(old==0)),
                              ('widening',start&(old*dx[:,i]>=0))]:
                done=np.zeros(len(s),dtype=bool)
                for k in range(1,6):
                    v=ahead(dx[:,j],k)
                    response=mask&(s==ahead(s,k))&~done&(v!=0)
                    done|=response
                    same_dir=response&(v*dx[:,i]>0)
                    lag.append(dict(first=b,other=c,filt=filt,poll=k,agreed=sum(same_dir),
                                    opposite=sum(response&~same_dir)))
                leader.append(dict(first=b,other=c,filt=filt,solo=sum(mask),
                    games=p.loc[mask,'pl_event'].nunique(),shared_moves_all=sum(tied),
                    shared_same_all=sum(tied&(dx[:,i]*dx[:,j]>0)),
                    response_5=sum(done),no_response=sum(mask&~done&(s==ahead(s,5))),
                    unknown=sum(mask&~done&(s!=ahead(s,5)))))
    l=pd.DataFrame(leader)
    la=pd.DataFrame(lag)
    l=l.merge(la.groupby(['first','other','filt'])[['agreed','opposite']].sum().reset_index())
    l.to_csv(out/'leadership.csv',index=False)
    la.to_csv(out/'response_lag.csv',index=False)
    pd.DataFrame(imbalance).to_csv(out/'price_first.csv',index=False)
    dis=[]
    over,under=payout(arr(p,'price1')),payout(arr(p,'price2'))
    for i,b in enumerate(BOOKS):
        for j,c in enumerate(BOOKS[:i]):
            delta=lines[:,i]-lines[:,j]
            for kind,condition in [('line_ge1',np.abs(delta)>=1),
                         ('equal_line_profit_gap_ge_005',(delta==0)&
                           (np.maximum(np.abs(over[:,i]-over[:,j]),np.abs(under[:,i]-under[:,j]))>=.05))]:
                signal=p.ready.to_numpy()&condition
                starts=prev & signal & ~ahead(signal,-1)
                intact=starts.copy()
                for k in range(1,11):
                    intact &= ahead(signal,k)&(s==ahead(s,k))
                    if k in (1,2,5,10):
                        dis.append(dict(book=b,other=c,rule=kind,polls=k,panel_n=sum(p.ready),
                         discrepant=sum(signal),games=p.loc[signal,'pl_event'].nunique(),
                         new_episodes=sum(starts),continuously_detected=sum(intact),
                         complete_path=sum(starts&(s==ahead(s,k)))))
    pd.DataFrame(dis).to_csv(out/'disagreements.csv',index=False)


def panels(p,h):
    # Select current poll before applying quality checks. No cherry-picking.
    d=p[p.mins.between(h,h+2.25)].copy()
    d['decision']=d.tip-pd.Timedelta(minutes=h)
    d=(d.sort_values(['decision','obs_ts_utc']).drop_duplicates(['pl_event','decision'],keep='last')
          .drop_duplicates('pl_event'))
    age=arr(d,'age').max(axis=1)+(d.decision-d.obs_ts_utc).dt.total_seconds()
    d=d[d.ready & age.le(180)].reset_index(drop=True)
    d['h']=h
    return attach_close(p,d,h)

def attach_close(p,d,h):
    # Outcome only. One synchronous four-book closing snapshot, never extrapolated.
    z=p[p.ready & p.mins.le(5)].drop_duplicates('pl_event',keep='last')
    z=z.set_index('pl_event').reindex(d.pl_event).reset_index()
    g=(z.tip==d.tip)&(z.obs_ts_utc>d.decision)
    d['closed']=z.obs_ts_utc.where(g)
    return d,np.where(g.to_numpy()[:,None],arr(z,'mu'),np.nan),np.where(g.to_numpy()[:,None],arr(z,'point'),np.nan)

def prior_mse(errors,decision,closed):
    """Flat pseudo-sample of 20 equally good peers, learned strictly before decision day."""
    mse=np.ones_like(errors)
    days=pd.DatetimeIndex(decision).floor('D')
    for day in days.unique():
        train=errors[closed<day]
        mse[days==day]=(20+np.nansum(train**2,axis=0))/(20+np.isfinite(train).sum(axis=0))
    return mse

def compare(d,cl,raw,rows,paired):
    h=d.h.iat[0]
    mu=arr(d,'mu')
    n=len(d)
    valid=d.closed.notna().to_numpy()
    if not valid.any(): return
    # Same benchmark for all four books. A second, independent close excludes each target.
    common=cl.mean(axis=1)
    def export(target,model,pred,y):
        e=(pred-y)[valid]
        rows.append(dict(h=h,target=target,model=model,opportunities=n,paired=len(e),
                      mae=np.mean(abs(e)),rmse=np.sqrt(np.mean(e**2)),bias=np.mean(e)))
    for i,b in enumerate(BOOKS):
        export('all_mean_close',b,mu[:,i],common)
        peer=np.delete(mu,i,axis=1)
        own=cl[:,i]
        independent=np.delete(cl,i,axis=1).mean(axis=1)
        w=1/prior_mse(peer-own[:,None],d.decision,d.closed)
        w /= w.sum(axis=1,keepdims=True)
        target_weighted=(peer*w).sum(axis=1)
        for j,c in enumerate(BOOKS):
            export(b,c,mu[:,j],own)
        export(b,'three_equal',peer.mean(axis=1),own)
        export(b,'three_weighted',target_weighted,own)
        export('other3_for_'+b,b,mu[:,i],independent)
        export('other3_for_'+b,'three_equal',peer.mean(axis=1),independent)
        export('raw_'+b,'unchanged',arr(d,'point')[:,i],raw[:,i])
        export('raw_'+b,'three_equal',peer.mean(axis=1),raw[:,i])
        a=d[['pl_event','espn_id','h','decision','tip','closed']].copy()
        a['book']=b
        a['own']=mu[:,i]
        a['loo']=peer.mean(axis=1)
        a['loo_weighted']=target_weighted
        a['own_close']=own
        a['independent_close']=independent
        a['all_close']=common
        paired.append(a)
    export('all_mean_close','four_equal',mu.mean(axis=1),common)
    w=1/prior_mse(mu-common[:,None],d.decision,d.closed)
    export('all_mean_close','four_weighted',np.average(mu,axis=1,weights=w),common)

def signal(lines,over,under,sd=SD,allowed=BOOKS):
    """One choice per game by maximum expected unit return. Opposing books only."""
    mu=invert(lines,dejuice(over,under),sd)
    loo=(mu.sum(axis=1,keepdims=True)-mu)/3
    po,pu=prices(lines,loo,sd)
    evo=po*payout(over)-pu
    evu=pu*payout(under)-po
    ev=np.maximum(evo,evu)
    ev[:,~np.isin(BOOKS,allowed)]=-np.inf
    j=ev.argmax(axis=1)
    idx=(np.arange(len(lines)),j)
    side=np.where(evo[idx]>evu[idx],1,-1)
    return j,side,ev[idx],loo[idx],np.where(side>0,po[idx],pu[idx])/(po[idx]+pu[idx])

def path_test(seq,t,tip,line,price,side,delay):
    """First available poll at/after latency. No bridging gaps, stale or changed terms."""
    if delay==0:
        return t
    expiry=t+pd.Timedelta(minutes=delay)
    if expiry>=tip: return pd.NaT
    times,tipvec,fresh,points,price1,price2=seq
    a=times.searchsorted(t,side='right')-1
    b=times.searchsorted(expiry)
    if a<0 or b>=len(times) or times[b]>=tip or times[b]-expiry>pd.Timedelta(seconds=135):
        return pd.NaT
    if (np.diff(times.asi8[a:b+1])>135*10**9).any(): return pd.NaT
    ix=slice(a,b+1)
    priceside=price1 if side==1 else price2
    if not (fresh[ix].all() and (tipvec[ix]==tip).all() and
            (points[ix]==line).all() and (priceside[ix]==price).all()): return pd.NaT
    return times[b]

def strategies(d,cl,raw,results,paths,sd=SD,allowed=BOOKS):
    line,over,under=(arr(d,x) for x in ['point','price1','price2'])
    j,side,ev,forecast,prob=signal(line,over,under,sd,allowed)
    idx=(np.arange(len(d)),j)
    a=d[['pl_event','espn_id','decision','tip','obs_ts_utc','closed','h']].copy()
    a['book']=np.asarray(BOOKS)[j]
    a['access']='shop' if len(allowed)>1 else allowed[0]
    a['side']=side
    a['ev']=ev
    a['sd']=sd
    a['p_given_no_push']=prob
    a['forecast']=forecast
    a['line']=line[idx]
    a['price']=np.where(side>0,over[idx],under[idx])
    a['age_s']=arr(d,'age')[idx]+(a.decision-a.obs_ts_utc).dt.total_seconds()
    a['selected']=ev>0
    a['independent_close']=(cl.sum(axis=1)-cl[idx])/3
    a['signed_clv']=side*(raw[idx]-a.line)
    po,pu=prices(a.line,a.independent_close,sd)
    a['priced_clv']=np.where(side>0,po*payout(a.price)-pu,pu*payout(a.price)-po)
    a=a.merge(results,on='espn_id',how='left',validate='m:1')
    for delay in DELAYS:
        times=[path_test(paths[r.pl_event,r.book],r.decision,r.tip,r.line,r.price,r.side,delay)
               if r.selected else pd.NaT for r in a.itertuples()]
        a['observed_'+str(delay)]=pd.to_datetime(times,utc=True)
    return a

def simul(a,delay,points=0.,cents=0):
    t=a['observed_'+str(delay)]
    seen=t.notna()
    ok=seen & a.total.notna() & (t<a.tip_utc) & (t<a.tip)
    x=a.price-cents
    price=np.where((a.price>0)&(x<100),x-200,x)
    diff=(a.total-a.line)*a.side-points
    pnl=np.where(diff>0,payout(price),np.sign(diff))
    pnl=np.where(ok,pnl,0.)
    h=a.h.iat[0]
    sel=a.selected
    # Date-aggregated drawdown prevents arbitrary ordering of same-slate outcomes.
    days=a.tip.dt.tz_convert('America/New_York').dt.date
    equity=np.r_[0,pd.Series(pnl).groupby(days.to_numpy()).sum().cumsum()]
    cl=seen & a.closed.gt(t)
    known=ok & diff.ne(0)
    return dict(access=a.access.iat[0],h=h,sd=a.sd.iat[0],delay=delay,points=points,cents=cents,
                panels=len(a),selected=sum(sel),seen=sum(seen),graded=sum(ok),wins=sum(ok&(diff>0)),
                pushes=sum(ok&(diff==0)),units=sum(pnl),roi=sum(pnl)/sum(ok) if sum(ok) else np.nan,
                units_per_panel=np.nan if (seen&~ok).any() else pnl.mean(),ungraded_seen=sum(seen&~ok),
                units_per_selection=np.nan if (seen&~ok).any() or not sum(sel) else sum(pnl)/sum(sel),
                drawdown=(np.maximum.accumulate(equity)-equity).max(),
                close_n=sum(cl),signed_clv=a.signed_clv[cl].mean()-points,
                price_clv=a.priced_clv[cl].mean() if points==0 and cents==0 else np.nan,
                brier=np.nan if points else ((a.p_given_no_push[known]-(diff[known]>0).astype(float))**2).mean(),
                mean_actual_delay_s=(t-a.decision).dt.total_seconds().mean())


def run(root):
    out=root/'market'
    out.mkdir(parents=True,exist_ok=True)
    r=pd.read_parquet(root/'totals.parquet')
    r=r[r.espn_id.notna()].copy()
    assert r.groupby('espn_id').pl_event.nunique().max()==1
    assert r.groupby('pl_event').espn_id.nunique().max()==1
    q,p=quote_panel(r)
    movement(p,out)
    paths={(event,book):(pd.DatetimeIndex(g.obs_ts_utc),pd.DatetimeIndex(g.commence_utc),
                        g.fresh.to_numpy(),g.point.to_numpy(),g.price1.to_numpy(),g.price2.to_numpy())
           for (event,book),g in q.groupby(['pl_event','book'])}
    results=pd.read_csv(root/'results.csv',parse_dates=['tip_utc','settled_utc'])
    if (results.tip_utc>=END).any() or (results.settled_utc>=END).any():
        raise ValueError('No future outcomes')
    rows,paired,bet,agg,counts=[],[],[],[],[]
    for h in HORIZONS:
        d,cl,raw=panels(p,h)
        counts.append(dict(h=h,matched_events=p.pl_event.nunique(),any_at_h=p[p.mins.between(h,h+2.25)].pl_event.nunique(),
                           fresh_four=len(d),paired=d.closed.notna().sum()))
        if not len(d): continue
        compare(d,cl,raw,rows,paired)
        for sd,allowed in [(SD,BOOKS)]+([(15.,BOOKS),(19.,BOOKS)]+[(SD,[b]) for b in BOOKS] if h in (60,120) else []):
            a=strategies(d,cl,raw,results,paths,sd,allowed)
            bet.append(a)
            agg.extend(simul(a,lag) for lag in DELAYS)
            if h in (60,120) and len(allowed)==4 and sd==SD:
                agg.extend(simul(a,lag,x,c) for lag in (0,2) for x,c in
                     [(0.5,0),(1,0),(2,0),(0,5),(0,10),(1,5)])
    stream(p,results,paths,out)
    from .validate import infer
    infer(pd.concat(paired),pd.concat(bet),out)
    pd.DataFrame(counts).to_csv(out/'coverage.csv',index=False)
    pd.DataFrame(rows).to_csv(out/'forecast.csv',index=False)
    pd.concat(paired).to_csv(out/'paired.csv',index=False)
    pd.concat(bet).to_csv(out/'v3d_games.csv',index=False)
    pd.DataFrame(agg).to_csv(out/'execution.csv',index=False)
    print('Four-way fresh polls',sum(p.ready),'of',len(p))
    print(pd.DataFrame(counts).to_string(index=False))


def stream(p,results,paths,out):
    """First positive observed signal, once/event. No re-entry after missing fill."""
    universe=p[p.mins.between(15,360)]
    live=universe[universe.ready].copy()
    live['h']='first'
    live['decision']=live.obs_ts_utc
    _,_,ev,_,_=signal(arr(live,'point'),arr(live,'price1'),arr(live,'price2'))
    live['candidate']=ev>0
    eligible=live[live.candidate].drop_duplicates('pl_event')
    # Keep first observed panel for games which never signalled, as opportunity costs.
    eligible=pd.concat([eligible,live.drop_duplicates('pl_event')]).drop_duplicates('pl_event')
    eligible=eligible.reset_index(drop=True)
    d,cl,raw=attach_close(p,eligible,'first')
    a=strategies(d,cl,raw,results,paths)
    a.to_csv(out/'stream_games.csv',index=False)
    summary=pd.DataFrame([simul(a,lag) for lag in DELAYS]+[
        simul(a,lag,x,c) for lag in (0,2) for x,c in
        [(.5,0),(1,0),(2,0),(0,5),(0,10),(1,5)]])
    summary['any_book_events']=universe.pl_event.nunique()
    summary['ready_polls']=len(live)
    summary['units_per_any_book_event']=np.where(summary.ungraded_seen>0,np.nan,
                                           summary.units/summary.any_book_events)
    summary.to_csv(out/'stream.csv',index=False)
    split=a[a.selected].copy()
    split['seen_2']=split.observed_2.notna()
    split.groupby('seen_2')[['ev','age_s','signed_clv','priced_clv']].agg(['mean','count']).to_csv(out/'attrition.csv')
    audit=[]
    for max_age,cutoff in [(180,0.02),(120,0.),(90,0.)]:
        # Restrict the initial decision only. Follow-up path and close keep the original filters.
        z=live[arr(live,'age').max(axis=1)<=max_age]
        qualified=z[z.candidate & (pd.Series(ev,index=live.index).reindex(z.index)>cutoff)]
        first=pd.concat([qualified.drop_duplicates('pl_event'),z.drop_duplicates('pl_event')])
        first=first.drop_duplicates('pl_event').reset_index(drop=True)
        ds,cs,rs=attach_close(p,first,'first')
        b=strategies(ds,cs,rs,results,paths)
        b['selected']=b.ev>cutoff
        for delay in DELAYS:
            b.loc[~b.selected,'observed_'+str(delay)]=pd.NaT
        for delay in (0,2):
            audit.append(dict(max_decision_age=max_age,ev_cutoff=cutoff,**simul(b,delay)))
    pd.DataFrame(audit).to_csv(out/'stream_sensitivity.csv',index=False)

if __name__=='__main__':
    ap=ArgumentParser()
    ap.add_argument('--root',type=Path,default=Path('work3'))
    run(ap.parse_args().root)

