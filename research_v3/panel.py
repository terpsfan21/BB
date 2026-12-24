"""One as-of record per game and horizon. No forward filling across failed polls."""
import json
from pathlib import Path
import numpy as np, pandas as pd
from scipy.special import ndtr,ndtri
from .store import RAW,F,OUT,BOOKS,time,schedule
HORIZONS=['first',4320,2880,1440,720,480,360,240,120,60,30,15,5]
def payout(o):
    o=np.asarray(o,float)
    return np.where(o>0,o/100,-100/o)
def vigfree(a,b):
    x,y=1/(1+payout(a)),1/(1+payout(b))
    return x/(x+y)
def probs(mu,k,sd=17):
    """Rounded normal, including a refund at an integer."""
    ov=ndtr((mu-np.floor(k)-.5)/sd)
    un=ndtr((np.ceil(k)-.5-mu)/sd)
    return ov,un
def fair(k,a,b,sd=17):
    p=vigfree(a,b)
    m=k+ndtri(p)*sd
    for _ in range(3):
        x,y=probs(m,k,sd)
        m=m+(p-x/(x+y))*sd*2.5
    return m
def avail(panel):
    paths=Path('data/raw/propline_history')
    team_map={'Michigan State':'Michigan St.','Ohio State':'Ohio St.'}
    rows=[]
    for file in paths.glob('*.json'):
        d=json.loads(file.read_text())
        for r in d['players']:
            rows.append((d['captured_utc'],team_map.get(r['team'],r['team']),r.get('espn_athlete_id') or r['player_name'],r['status']))
    if not rows:
        panel['inj']=0
        panel['report']=0
        return panel
    d=pd.DataFrame(rows,columns=['ts','team','player','status'])
    d['ts']=time(d.ts)
    d=d[d.ts<pd.Timestamp('2026-12-22',tz='UTC')]
    a=d.groupby(['ts','team']).status.agg(count='size',out=lambda v:v.eq('Out').sum())
    times=pd.DatetimeIndex(d.ts.unique()).sort_values()
    def get(r):
        i=times.searchsorted(r.decision,side='right')-1
        if i<0 or r.decision-times[i]>pd.Timedelta('120min'):return 0,0
        g=a.loc[times[i]].reindex([r.team1_away,r.team2_home])
        return int(g['count'].sum()>0),g.out.sum()
    panel[['report','inj']]=[get(r) for r in panel.itertuples()]
    pd.Series(dict(files=len(list(paths.glob('*.json'))),snapshots=len(times),reports=len(d),teams=d.team.nunique(),players=d.player.nunique(),changes=(d.groupby('player').status.nunique()>1).sum(),start=times.min(),end=times.max())).to_csv(OUT/'availability.csv',header=['value'])
    return panel
def build():
    from research_v2.forward import audit_live,replay
    from research_v2.independent import verify,remaining
    verify.OUT=OUT
    remaining.run()
    live,m,p=audit_live(F)
    rp,_=replay(F,m,p,json.loads(Path('research_v2/artifacts/model.json').read_text()))
    rp=rp[['espn_id','observed_at','predicted_total']].rename(columns={'predicted_total':'V2_replay'})
    rp['espn_id']=rp.espn_id.astype(int)
    base=live[['espn_id','run','signal','close_total']].copy()
    base['espn_id']=base.espn_id.astype(int)
    raw=pd.read_parquet(OUT/'totals.parquet')
    raw=raw[raw.espn_id.notna()].sort_values('obs_ts_utc')
    raw['espn_id']=raw.espn_id.astype(int)
    t=raw[raw.valid & (raw.obs_ts_utc<raw.tip)&(raw.obs_ts_utc>=time(raw.scheduled_seen))].copy()
    t['fair']=fair(t.point,t.price1,t.price2)
    t['start']=t.groupby(['espn_id','book']).point.transform('first')
    t['chg']=t.point-t.start
    t['velocity']=t.groupby(['espn_id','book']).point.diff().fillna(0)/t.groupby(['espn_id','book']).obs_ts_utc.diff().dt.total_seconds().clip(lower=60)*60
    key=['espn_id','obs_ts_utc']
    dk=t[t.book.eq('DraftKings')].copy()
    dk=dk[dk.point.ge(95)]
    close=dk[dk.mins.le(5)&(dk.tip-dk.obs_ts_utc).le(pd.Timedelta('5min'))].drop_duplicates('espn_id',keep='last')[['espn_id','point','fair','obs_ts_utc']].rename(columns={'point':'close','fair':'closefair','obs_ts_utc':'close_time'})
    polls=pd.DatetimeIndex(time(pd.Series((RAW/'quote_polls.txt').read_text().splitlines()))).unique().sort_values()
    sp=schedule()
    sp=sp[sp.tip.between(pd.Timestamp('2026-12-09T17:47:30Z'),pd.Timestamp('2026-12-23T02:00:00Z'))].copy()
    frames=[];counts=[]
    for h in HORIZONS:
        if h=='first':
            z=dk.drop_duplicates('espn_id').copy()
            z['decision']=z.obs_ts_utc
            univ=len(sp)
        else:
            s=sp[['espn_id','tip','run_ts_utc']].copy()
            s['decision']=s.tip-pd.Timedelta(minutes=h)
            s=s[(s.decision>=time(s.run_ts_utc)) & s.decision.between(polls.min(),polls.max())]
            univ=len(s)
            s['obs_ts_utc']=polls[polls.searchsorted(s.decision,side='right')-1]
            z=dk.merge(s[key+['decision']],on=key,validate='1:1')
            z=z[((z.decision-z.book_ts_utc).dt.total_seconds()<=180)&(z.decision<z.commence_utc)]
        counts.append(dict(horizon=h,scheduled_in_window=univ,good_dk=len(z)))
        z['horizon']=str(h)
        frames.append(z)
    panel=pd.concat(frames,ignore_index=True)
    for b,k in zip(BOOKS[1:],['fd','mg','pin']):
        y=t[t.book.eq(b)][key+['fair','point','price1','price2','age','chg','commence_utc']].rename(columns=lambda c:c if c in key else k+'_'+c)
        panel=panel.merge(y,on=key,how='left',validate='m:1')
        late=((panel.decision-panel.obs_ts_utc).dt.total_seconds()+panel[k+'_age']>180)|(panel.decision>=panel[k+'_commence_utc'])
        panel.loc[late,y.columns[2:]]=np.nan
    cols=['fd_fair','mg_fair','pin_fair']
    panel['peers']=panel[cols].notna().sum(axis=1)
    panel['consensus']=panel[cols].mean(axis=1).where(panel.peers>=2)
    panel['range']=panel[cols].max(axis=1)-panel[cols].min(axis=1)
    panel=panel.merge(sp[['espn_id','team1_away','team2_home']],on='espn_id').merge(close,on='espn_id',how='left')
    panel.loc[panel.close_time<=panel.decision,['close','closefair']]=np.nan
    panel=panel.merge(base,on='espn_id',how='left').merge(rp,on='espn_id',how='left').merge(pd.read_csv(OUT/'results.csv'),on='espn_id',how='left')
    panel.loc[~(panel.observed_at<=panel.decision),'V2_replay']=np.nan
    panel['V1']=panel.point+panel.signal.where(panel.run<=panel.decision)
    a=pd.read_csv(OUT/'basket/forecast_updates.csv')[['espn_id','asof','v3a','sigma']]
    a['asof']=time(a['asof'])
    panel=pd.merge_asof(panel.sort_values('decision'),a.sort_values('asof'),by='espn_id',left_on='decision',right_on='asof',direction='backward')
    panel=avail(panel)
    panel['day']=panel.decision.dt.floor('D')
    panel['date']=panel.tip.dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')
    panel['settled_utc']=time(panel.settled_utc)
    panel['age_at_decision']=panel.age+(panel.decision-panel.obs_ts_utc).dt.total_seconds()
    panel['disagreement']=panel.consensus-panel.point
    panel['pin_gap']=(panel.pin_fair-panel.point).fillna(0)
    panel['pin_chg']=panel.pin_chg.fillna(0)
    panel['skew']=panel.fair-panel.point
    panel['a_gap']=panel.v3a-panel.point
    panel['loglead']=np.log1p(panel.mins)
    panel['Market']=panel.point
    panel['V3D']=panel.consensus
    panel['V3A']=panel.v3a
    assert not panel.duplicated(['espn_id','horizon']).any()
    assert (panel.obs_ts_utc<=panel.decision).all() and panel.age_at_decision.between(0,180).all()
    panel.to_parquet(OUT/'panel.parquet',index=False)
    pd.DataFrame(counts).to_csv(OUT/'opportunities.csv',index=False)
    print(panel.groupby('horizon')[['point','V3D','V2_replay','close','V3A','total','report']].agg('count'))
if __name__=='__main__':build()
