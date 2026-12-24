"""Private normalized Parquet database. Run from repository root. Never fetches odds."""
import json, re
from pathlib import Path
import numpy as np
import pandas as pd
from src.integrity.quotes import canonical_team,norm_team
RAW=Path('data/raw/propline')
F=Path('data/forward')
OUT=Path('work3')
OUT.mkdir(exist_ok=True)
BOOKS=['DraftKings','FanDuel','BetMGM','Pinnacle']
def time(x):
    return pd.to_datetime(x,utc=True,format='mixed',errors='coerce')
def schedule():
    p=pd.read_csv(F/'predictions.csv',usecols=['espn_id','team1_away','team2_home','tip_utc','run_ts_utc','kind','game_date'])
    p=p[p.kind.eq('prospective') & p.game_date.between('2026-12-07','2026-12-23')].dropna().sort_values('run_ts_utc').drop_duplicates('espn_id')
    p['espn_id']=p.espn_id.astype(int)
    p['tip']=time(p.tip_utc)
    return p
def mapping(q,p):
    # Alias dictionary pinned to the 2026-27 feed only. No global/fuzzy score fallback.
    names={norm_team(k):k for k in set(p.team1_away)|set(p.team2_home)}
    alias={}
    t=pd.read_csv('data/processed/team_map.csv').set_index('team').espn_team_id.to_dict()
    rows=[]
    for r in q[['pl_event','away','home','commence_utc']].drop_duplicates().itertuples():
        def team(k):
            return alias.get(k,canonical_team(k,names))
        a,h=team(r.away),team(r.home)
        cand=p[(p.tip-r.commence_utc).abs().le(pd.Timedelta('90min')) & ((p.team1_away.eq(a)&p.team2_home.eq(h))|(p.team1_away.eq(h)&p.team2_home.eq(a)))]
        m=dict(pl_event=r.pl_event,away=r.away,home=r.home,commence_utc=r.commence_utc,team_a=a,team_h=h,away_id=t.get(a),home_id=t.get(h),espn_id=None,status='unmatched',tip=None,scheduled_seen=None)
        if len(cand)==1:
            s=cand.iloc[0]
            m.update(espn_id=s.espn_id,status='exact' if s.team1_away==a else 'reversed',tip=s.tip,scheduled_seen=s.run_ts_utc)
        elif len(cand)>1:m['status']='ambiguous'
        rows.append(m)
    z=pd.DataFrame(rows)
    z['espn_id']=z.espn_id.astype('Int64')
    conflicts=(z.groupby('pl_event').espn_id.transform('nunique')>1)|(z.groupby('espn_id').pl_event.transform('nunique')>1)
    z.loc[conflicts,['espn_id','status']]=[None,'conflict']
    z.to_csv(OUT/'event_map.csv',index=False)
    return z
def ingest():
    files=[RAW/'quotes.csv',*sorted((RAW/'daily').glob('2026-12-*.csv.gz'))]
    q=pd.concat([pd.read_csv(x).assign(source=x.name) for x in files if x.name[:10]<'2026-12-22' or x.suffix=='.csv'],ignore_index=True)
    for c in ['obs_ts_utc','commence_utc','book_ts_utc']:q[c]=time(q[c])
    assert q.obs_ts_utc.max()<pd.Timestamp('2026-12-22',tz='UTC')
    p=schedule()
    z=mapping(q,p)
    q=q.merge(z.drop(columns=['team_a','team_h']),on=['pl_event','away','home','commence_utc'],how='left',validate='m:1')
    q['age']=(q.obs_ts_utc-q.book_ts_utc).dt.total_seconds()
    q['mins']=(q.commence_utc-q.obs_ts_utc).dt.total_seconds()/60
    q['canonical']=('espn:'+q.espn_id.astype('string')).fillna('pl:'+q.pl_event.astype(str))
    q['ncaa_id']=pd.NA
    q['suspended']=pd.NA  # absent in quote schema. Do not infer order acceptance.
    key=['pl_event','book','market']
    g=q.groupby(key,sort=False)
    q['first_observed']=g.point.transform('first')
    q['last_observed_audit_only']=g.point.transform('last')
    q['unchanged']=g[['point','price1','price2']].diff().eq(0).all(axis=1)
    q['over_price']=q.price1.where(q.market.eq('total'))
    q['under_price']=q.price2.where(q.market.eq('total'))
    def prob(x):return np.where(x>0,100/(x+100).replace(0,np.nan),-x/(100-x).replace(0,np.nan))
    hold=pd.Series(prob(q.price1)+prob(q.price2)-1)
    q['quality']=np.select([q.duplicated(key+['obs_ts_utc'],False),~q.mins.gt(0),~q.age.between(0,180),~q.price1.abs().ge(100)|~q.price2.abs().ge(100),q.market.eq('total') & (~q.point.between(90,220)|~hold.between(0,.12)),g.book_ts_utc.diff().dt.total_seconds().lt(0),g.book_ts_utc.diff().dt.total_seconds().eq(0)&~q.unchanged],['duplicate','started','age','odds','range_or_hold','clock_reversal','clock_tie_change'],default='pass')
    q['valid']=q.quality.eq('pass')
    t=q[q.market.eq('total')].copy()
    bg=t[t.valid].groupby(['pl_event','obs_ts_utc']).point
    bad=(bg.transform('max')-bg.transform('min')).gt(8)
    t.loc[bad[bad].index,'quality']='board_dispersion'
    t.loc[bad[bad].index,'valid']=False
    q.loc[bad[bad].index,'quality']='board_dispersion'
    q.loc[bad[bad].index,'valid']=False
    t.to_parquet(OUT/'totals.parquet',index=False,compression='zstd')
    results=pd.read_csv(F/'finals_espn.csv')
    results=results[(results.status=='STATUS_FINAL')&(results.game_date<='2026-12-23')].merge(p[['espn_id','tip_utc','team1_away','team2_home']],on='espn_id',validate='1:1')
    assert ((results.team1_away==results.away)&(results.team2_home==results.home)).all()
    results['total']=results.away_pts+results.home_pts
    results.rename(columns={'obs_ts_utc':'settled_utc'})[['espn_id','total','tip_utc','settled_utc']].to_csv(OUT/'results.csv',index=False)
    q.to_parquet(OUT/'observations.parquet',compression='zstd',index=False)
    from .health import check
    check(q,t,p)
if __name__=='__main__':ingest()
