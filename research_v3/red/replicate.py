"""Independent raw-data challenge. Purely historical. No network or trading code."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtr

OUT=Path('work3/red')
RAW=Path('data/raw/propline')
OUT.mkdir(parents=True,exist_ok=True)
BOOKS=['BetMGM','DraftKings','FanDuel','Pinnacle']
KEY=['pl_event','obs_ts_utc']
DK='DraftKings'
def utc(x):return pd.to_datetime(x,format='mixed',utc=True)
def pay(x):return np.where(x<0,100/-x,x/100.)
def imp(x):return 1/(1+pay(x))
def raw():
    parts=[]
    for f in [RAW/'quotes.csv', *sorted((RAW/'daily').glob('2026-12-*.csv.gz'))]:
        if f.suffix=='.gz' and f.name[:10]>'2026-12-21':continue
        a=pd.read_csv(f)
        parts.append(a[a.market=='total'])
    q=pd.concat(parts,ignore_index=True)
    for c in ('obs_ts_utc','book_ts_utc','commence_utc'):q[c]=utc(q[c])
    assert q.obs_ts_utc.max()<pd.Timestamp('2026-12-22',tz='UTC')
    assert not q.duplicated(KEY+['book']).any()
    q.sort_values(['pl_event','book','obs_ts_utc'],inplace=True)
    q['age']=(q.obs_ts_utc-q.book_ts_utc).dt.total_seconds()
    q['lead']=(q.commence_utc-q.obs_ts_utc).dt.total_seconds()
    hold=imp(q.price1)+imp(q.price2)-1
    ind=q.groupby(['pl_event','book'])
    prev=ind.book_ts_utc.shift()
    same=ind[['point','price1','price2']].diff().eq(0).all(axis=1)
    good=((q.lead>0)&q.age.between(0,180)&q.point.between(90,220)&
          q.price1.abs().ge(100)&q.price2.abs().ge(100)&(hold>=0)&(hold<=.12)&
          (prev.isna()|(q.book_ts_utc>prev)|(q.book_ts_utc.eq(prev)&same)))
    w=q.point.where(good).groupby([q.pl_event,q.obs_ts_utc])
    q['fresh']=good & (w.transform('max')-w.transform('min')).le(8)&q.point.ge(95)
    # Shared outcome-blind crosswalk. Independently validate dates, pair, uniqueness.
    cross=pd.read_csv('work3/event_map.csv')
    cross['commence_utc']=utc(cross.commence_utc)
    cross['tip']=utc(cross.tip)
    m=cross.dropna(subset=['espn_id']).copy()
    m['espn_id']=m.espn_id.astype(int)
    assert m.groupby('pl_event').espn_id.nunique().max()==m.groupby('espn_id').pl_event.nunique().max()==1
    sched=pd.read_csv('data/forward/predictions.csv',usecols=['espn_id','tip_utc','run_ts_utc','kind','team1_away','team2_home','game_date'])
    sched=sched[(sched.kind=='prospective')&(sched.game_date<='2026-12-23')].sort_values('run_ts_utc').drop_duplicates('espn_id')
    z=m.merge(sched,on='espn_id',validate='m:1')
    assert len(z)==len(m) and (z.tip==utc(z.tip_utc)).all()
    assert all({r.team_a,r.team_h}=={r.team1_away,r.team2_home} for r in z.itertuples())
    q=q.merge(cross[['pl_event','away','home','commence_utc','espn_id','tip','scheduled_seen']],on=['pl_event','away','home','commence_utc'],how='left',validate='m:1')
    q['scheduled_seen']=utc(q.scheduled_seen)
    heart=pd.DatetimeIndex(utc(pd.read_csv(RAW/'quote_polls.txt',header=None)[0])).unique().sort_values()
    assert q.obs_ts_utc.isin(heart).all()
    return q,heart

def first(q,h):
    d=q[q.book==DK].copy()
    a=d.drop_duplicates('pl_event')
    b=a[a.fresh & a.espn_id.notna()]
    c=b[b.tip==b.commence_utc]
    old=pd.read_csv(RAW/'totals.csv')
    old=old[old.book==DK]
    legacy=c.merge(old[['espn_id','obs_ts_utc']],on='espn_id',suffixes=['','_orig'])
    assert (legacy.obs_ts_utc>utc(legacy.obs_ts_utc_orig)).all()
    v=c[~c.espn_id.isin(old.espn_id)].copy()
    f=pd.read_csv('work3/basket/forecasts.csv')
    x=v.merge(f[['espn_id','asof','v3a']],on='espn_id',validate='1:1')
    x=x[x.obs_ts_utc>utc(x['asof'])].copy()
    latest=d[d.tip.eq(d.commence_utc)&d.fresh & d.lead.le(300)].drop_duplicates('espn_id',keep='last')
    x=x.merge(latest[['espn_id','obs_ts_utc','point']],how='left',on='espn_id',suffixes=['','_last'])
    x['paired']=x.obs_ts_utc_last.gt(x.obs_ts_utc)
    i=h.searchsorted(x.obs_ts_utc)
    x['prev']=h[i-1]
    x['gap']=(x.obs_ts_utc-x.prev).dt.total_seconds()
    x['bracket']=x.gap.between(105,135)
    x['peer']=pd.MultiIndex.from_frame(x[['pl_event','prev']]).isin(pd.MultiIndex.from_frame(q[KEY]))
    x['recent']=x.book_ts_utc>x.prev
    z=pd.read_csv('data/forward/lines.csv')
    z['espn_id']=pd.to_numeric(z.espn_id,errors='coerce')
    m=z[(z.observed=='pre_tip')&z.provider.isin(['DraftKings','Draft Kings'])&z.total.notna()].sort_values('obs_ts_utc').drop_duplicates('espn_id')
    x=x.merge(m[['espn_id','obs_ts_utc','open_total','total']],on='espn_id',suffixes=['','_espn'],how='left',validate='1:1')
    x['earlier_espn']=utc(x.obs_ts_utc_espn)<x.obs_ts_utc
    x['same_reported']=x.open_total.eq(x.point)
    earliest=q.groupby('pl_event').obs_ts_utc.min()
    x['pre_all']=utc(x['asof'])<x.pl_event.map(earliest)
    print('DK first events/mapped/strict tip/no legacy/forecast',len(a),len(b),len(c),len(v),len(x))
    rows=[]
    for name,u in [('full',x),('paired',x[x.paired]),('bracket',x[x.paired&x.bracket]),('peer',x[x.paired&x.bracket&x.peer]),('late_delivery',x[x.paired&x.bracket&x.recent]),('strict',x[x.paired&x.bracket&x.recent&x.peer])]:
        rows.append(dict(panel=name,n=len(u),pre_all=u.pre_all.sum(),earlier_espn_dk=u.earlier_espn.sum(),reported_n=u.open_total.count(),reported_same=u.same_reported.sum(),same_no_earlier=(~u.earlier_espn & u.same_reported).sum(),mean_move=(u.point_last-u.point).abs().mean()))
    tab=pd.DataFrame(rows)
    print(tab.to_string(index=False))
    tab.to_csv(OUT/'opener.csv',index=False)
    x[['espn_id','paired','bracket','peer','recent','earlier_espn','same_reported','pre_all']].to_csv(OUT/'flags.csv',index=False)
def prob(mu,k):
    return ndtr((mu-(np.floor(k)+.5))/17),ndtr((np.ceil(k)-.5-mu)/17)
def stream(raw,h):
    q=raw.dropna(subset=['espn_id']).copy()
    valid=q[q.fresh].copy()
    # Invert conditional probabilities by bisection, separate from primary solver.
    k=valid.point.to_numpy()
    high=k+80
    low=k-80
    t=imp(valid.price1)/(imp(valid.price1)+imp(valid.price2))
    for _ in range(35):
        m=(high+low)*.5
        o,u=prob(m,k)
        below=o/(o+u)<t
        low[below]=m[below]
        high[~below]=m[~below]
    valid['mid']=m
    valid['nbooks']=valid.groupby(KEY).book.transform('size')
    ready=valid[valid.nbooks==4].copy()
    assert ready.groupby(KEY).commence_utc.nunique().max()==1
    ready['others']=(ready.groupby(KEY).mid.transform('sum')-ready.mid)/3
    close=ready[ready.lead<=300].drop_duplicates(['pl_event','book'],keep='last')
    x=ready[ready.lead.between(900,21600)].copy()
    o,u=prob(x.others,x.point)
    eov,eun=o*pay(x.price1)-u,u*pay(x.price2)-o
    x['side']=np.where(eov>eun,1,-1)
    x['price']=np.where(x.side==1,x.price1,x.price2)
    x['ev']=np.maximum(eov,eun)
    x=x[x.ev>0].sort_values(['pl_event','obs_ts_utc','ev','book'],ascending=[True,True,False,True],kind='stable').drop_duplicates('pl_event')
    ref=pd.read_csv('work3/market/stream_games.csv').query('selected').sort_values('pl_event')
    assert x.pl_event.tolist()==ref.pl_event.tolist()
    assert (x.book.values==ref.book.values).all() and (x.side.values==ref.side.values).all()
    assert x.obs_ts_utc.tolist()==utc(ref.decision).tolist()
    final=pd.read_csv('data/forward/finals_espn.csv')
    final=final[(final.status=='STATUS_FINAL')&(final.game_date<='2026-12-23')]
    actual=(final.away_pts+final.home_pts).set_axis(final.espn_id)
    move=(x.espn_id.map(actual)-x.point)*x.side
    x['unit']=np.where(move>0,pay(x.price),np.sign(move))
    x=x.merge(close[['pl_event','book','commence_utc','obs_ts_utc','point','others']],on=['pl_event','book'],how='left',validate='1:1',suffixes=['','_close'])
    path={(e,b):frame for (e,b),frame in q.groupby(['pl_event','book'])}
    rows=[]
    for delay in [0,2,5,10,15,30,60]:
        ts=[]; misses=[]
        for z in x.itertuples():
            offer=path[z.pl_event,z.book]
            stamps=pd.DatetimeIndex(offer.obs_ts_utc)
            goal=z.obs_ts_utc+pd.Timedelta(minutes=delay)
            j=stamps.searchsorted(goal)
            if j==len(offer) or stamps[j]>=min(z.commence_utc,z.tip) or (stamps[j]-goal).total_seconds()>135:
                ts.append(pd.NaT);misses.append(True);continue
            i=stamps.searchsorted(z.obs_ts_utc)
            check=offer.iloc[i:j+1]
            ok=(check.fresh.all() and check.point.eq(z.point).all() and check.commence_utc.eq(z.commence_utc).all() and
              check['price1' if z.side==1 else 'price2'].eq(z.price).all() and not check.obs_ts_utc.diff().dt.total_seconds().gt(135).any())
            ts.append(stamps[j] if ok else pd.NaT)
            misses.append(len(h[(h>=z.obs_ts_utc)&(h<=stamps[j])])!=len(check))
        seen=utc(pd.Series(ts))
        assert np.array_equal(seen.notna(),ref['observed_'+str(delay)].notna().values)
        good=seen.notna()
        closed=(x.obs_ts_utc_close>seen)&x.commence_utc.eq(x.commence_utc_close)
        po,pu=prob(x.others_close,x.point)
        clv=np.where(x.side==1,pay(x.price)*po-pu,pay(x.price)*pu-po)
        rows.append(dict(delay=delay,signals=len(x),confirmed_observations=good.sum(),wins=(x.unit[good]>0).sum(),roi=x.unit[good].mean(),paired=closed.sum(),clv=clv[closed].mean(),
             clock_or_receipt_issue=((x.scheduled_seen>x.obs_ts_utc)&good).sum(),missed_heartbeat=(good & np.array(misses)).sum(),tip_disagreement=(good & x.tip.ne(x.commence_utc)).sum(),
             strict_tip_roi=x.loc[good & x.tip.eq(x.commence_utc),'unit'].mean(),graded_if_missing_loses=(x.unit[good].sum()-sum(~good))/len(x)))
    df=pd.DataFrame(rows)
    df.to_csv(OUT/'stream.csv',index=False)
    print(df.round(5).to_string(index=False))
def sixty(q,h):
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    p=pd.read_parquet('work3/scored.parquet')
    p=p[p.horizon=='60'].sort_values('decision').copy()
    d=q[q.espn_id.notna()&(q.book==DK)&q.fresh&q.tip.gt(q.obs_ts_utc)&q.obs_ts_utc.ge(q.scheduled_seen)].copy()
    d['decision']=d.tip-pd.Timedelta(hours=1)
    last=h[h.searchsorted(d.decision,side='right')-1]
    entry=d[d.obs_ts_utc.eq(last)&(d.decision-d.book_ts_utc).le(pd.Timedelta('180s'))&(d.decision<d.commence_utc)]
    close=d[(d.tip-d.obs_ts_utc).le(pd.Timedelta('5min'))&d.lead.le(300)].drop_duplicates('espn_id',keep='last')
    assert set(p.espn_id)==set(entry.espn_id)
    assert np.array_equal(p.point.to_numpy(),entry.set_index('espn_id').point.reindex(p.espn_id).to_numpy())
    assert np.allclose(p.close,p.espn_id.map(close.set_index('espn_id').point),equal_nan=True)
    assert (p['asof']<=p.decision).all() and p.close_time.dropna().gt(p.decision.loc[p.close_time.notna()]).all()
    cols=['point','chg','skew','loglead','velocity','age_at_decision','disagreement','pin_gap','pin_chg','range','peers','a_gap']
    X=p[cols].fillna(0)
    y=p.close-p.point
    def fit(train,test,weight):
        scaler=StandardScaler().fit(X.loc[train])
        model=Ridge(alpha=weight*sum(train),fit_intercept=False,solver='svd')
        def Z(mask):
            return np.c_[np.ones(sum(mask)),scaler.transform(X.loc[mask])]
        return model.fit(Z(train),y[train]).predict(Z(test))
    pred=pd.Series(np.nan,index=p.index)
    days=sorted(p.day.unique())
    available=p[['tip','commence_utc']].max(axis=1)
    for j,day in enumerate(days):
        train=y.notna() & (p.day<day) & (available<day)
        test=p.day.eq(day)
        if sum(train)<45:continue
        prior=days[max(0,j-4):j]
        weights=[.1,1,10]
        scores=[];n=0
        for vday in prior:
            past=train&(p.day<vday)&(available<vday)
            valid=train&p.day.eq(vday)
            if sum(past)<22 or not sum(valid):continue
            n+=sum(valid)
            scores.append([sum((fit(past,valid,w)-y[valid])**2) for w in weights])
        alpha=weights[np.argmin(np.sum(scores,axis=0))] if n>=20 else 1
        pred.loc[test]=fit(train,test,alpha)
    assert np.allclose(pred+p.point,p.V3B,equal_nan=True,atol=1e-7,rtol=0)
    pair=pred.notna()&y.notna()
    mae=(pred-y).abs()
    tab=pd.DataFrame([dict(n=len(p),forecasts=pred.count(),paired=sum(pair),tip_disagree=sum(pair&p.tip.ne(p.commence_utc)),
         mae_b=mae[pair].mean(),mae_hold=y[pair].abs().mean(),max_delta=(pred+p.point-p.V3B).abs().max(),first_day=str(p.day[pair].min()),last_day=str(p.day[pair].max()))])
    tab.to_csv(OUT/'sixty.csv',index=False)
    print(tab.to_string(index=False))
def opener_fit(q,h):
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    s=pd.read_csv('work3/speed/predictions.csv')
    flags=pd.read_csv(OUT/'flags.csv')
    assert set(s.espn_id)==set(flags.espn_id)
    m=s.merge(flags,on='espn_id',validate='1:1',suffixes=['','_check'])
    assert (m.closing.notna()==m.paired).all() and (m.bracket==m.bracket_check).all()
    for c in ['observed','tip','closed','observed_day']: s[c]=utc(s[c])
    fields=['opening','skew','gap','peer','peer_count','pin','lead']
    def fit(a,b,w):
        scaler=StandardScaler().fit(a[fields])
        def xx(d):return np.c_[np.ones(len(d)),scaler.transform(d[fields])]
        return Ridge(alpha=len(a)*w,fit_intercept=False,solver='svd').fit(xx(a),a.actual).predict(xx(b))
    pred=pd.Series(np.nan,index=s.index)
    for day,g in s.groupby('observed_day'):
        past=s[(s.tip<day)&s.actual.notna()]
        if len(past)<45:continue
        assert (past.closed<day).all()
        candidates=[.1,1.,10.]
        losses=[];N=0
        for v in sorted(past.observed_day.unique())[-4:]:
            a=past[past.tip<v]; b=past[past.observed_day==v]
            if len(a)<25:continue
            N+=len(b)
            losses.append([abs(fit(a,b,w)-b.actual).sum() for w in candidates])
        w=candidates[np.argmin(np.sum(losses,0))] if N>=20 else 1.
        pred.loc[g.index]=fit(past,g,w)
    assert np.allclose(pred,s.expected_move,equal_nan=True,rtol=0,atol=1e-7)
    y=s[s.bracket & s.expected_move.notna()]
    pairs=y[y.actual.notna()]
    trades=y[y.expected_move.abs()>=1]
    hit=[]
    paths={ev:t for ev,t in q[q.book==DK].groupby('pl_event')}
    for r in trades.itertuples():
        game=paths[r.pl_event]
        xtime=r.observed+pd.Timedelta(minutes=2)
        j=game.obs_ts_utc.searchsorted(xtime)
        if j==len(game):continue
        path=game.iloc[:j+1]
        over=r.expected_move>0
        price=path.price1 if over else path.price2
        if not (path.fresh.all() and path.point.eq(r.opening).all() and price.nunique()==1
             and path.commence_utc.eq(r.tip).all() and not path.obs_ts_utc.diff().dt.total_seconds().gt(135).any()):continue
        assert len(path)==sum((h>=r.observed)&(h<=path.obs_ts_utc.iloc[-1]))
        diff=np.sign(r.expected_move)*(r.total-r.opening)
        hit.append(float(pay(price.iloc[0])) if diff>0 else np.sign(diff))
    tab=pd.DataFrame([dict(bracket_eligible=len(y),paired=len(pairs),mae_hold=pairs.actual.abs().mean(),
          mae_oof=(pairs.actual-pairs.expected_move).abs().mean(),max_delta=(pred-s.expected_move).abs().max(),
          signals=len(trades),seen=len(hit),wins=sum(np.array(hit)>0),units=sum(hit),roi=np.mean(hit) if hit else None)])
    print(tab.to_string(index=False));tab.to_csv(OUT/'primary.csv',index=False)
if __name__=='__main__':
    q,h=raw()
    first(q,h)
    stream(q,h)
    sixty(q,h)
    opener_fit(q,h)
