"""Write content-free gap records and coverage tables. Missing cannot be equated to suspension."""
from .store import RAW,OUT,BOOKS,time,schedule,F
import pandas as pd, numpy as np, re, json
from pathlib import Path
def check(q,t,p):
    polls=pd.Series(time(pd.Series((RAW/'quote_polls.txt').read_text().splitlines()))).sort_values()
    polls=polls[polls<pd.Timestamp('2026-12-22',tz='UTC')]
    seen=polls.dt.floor('120s')
    grid=pd.date_range(seen.min(),seen.max(),freq='120s')
    x=seen.value_counts().reindex(grid,fill_value=0).to_frame('polls')
    x['status']=np.where(x.polls>0,'observed','no_heartbeat_reason_unknown')
    x['rows']=q.groupby(q.obs_ts_utc.dt.floor('120s')).size().reindex(grid,fill_value=0)
    x.to_csv(OUT/'poll_audit.csv',index_label='slot')
    x.assign(missed=x.polls.eq(0),empty=(x.polls.gt(0)&x.rows.eq(0))).groupby(x.index.date).sum(numeric_only=True).to_csv(OUT/'daily_health.csv',index_label='date')
    stats=q.groupby(['book','market']).agg(rows=('point','size'),provider_games=('pl_event','nunique'),mapped_games=('espn_id','nunique'),valid=('valid','sum'),first=('obs_ts_utc','min'),last=('obs_ts_utc','max'),unchanged=('unchanged','sum'),median_age=('age','median'),p95_age=('age',lambda z:z.quantile(.95)))
    stats.to_csv(OUT/'coverage.csv')
    q.groupby(['market','book','quality']).size().to_csv(OUT/'flags.csv',header=['rows'])
    gaps=polls.diff().dt.total_seconds()
    gaps[gaps>180].to_csv(OUT/'gaps_seconds.csv',index=False)
    log=(RAW/'collector.log').read_text().splitlines()
    err=[[i,' '.join(re.findall('odds|injuries|HTTP [0-9]{3}|[A-Za-z]+Error',s))] for i,s in enumerate(log) if 'requests left' not in s]
    pd.DataFrame(err,columns=['log_line_zero','failure_class']).to_csv(OUT/'failed_polls.csv',index=False)
    files=sorted((RAW/'odd_quotes').glob('2026-12-*.csv'))
    odd=pd.concat([pd.read_csv(z) for z in files]) if files else pd.DataFrame(columns=['obs_ts_utc','pl_event','book','market','reason'])
    odd.to_csv(OUT/'rejected.csv',index=False)
    # Missing observations inside a provider event's known lifecycle. End at last poll or tip.
    span=q.groupby('pl_event').agg(start=('obs_ts_utc','min'),end=('commence_utc','max'))
    lifecycle=pd.concat([pd.DataFrame({'pl_event':i,'obs_ts_utc':polls[(polls>=r.start)&(polls<r.end)]}) for i,r in span.iterrows()],ignore_index=True)
    mask=t.assign(mask=t.book.map({b:2**i for i,b in enumerate(BOOKS)})).groupby(['pl_event','obs_ts_utc'])['mask'].sum()
    miss=lifecycle.join(mask,on=['pl_event','obs_ts_utc']).fillna({'mask':0})
    miss[miss['mask']!=15].to_parquet(OUT/'unavailable.parquet',index=False)
    p[~p.espn_id.isin(t.espn_id)&p.tip.between(polls.min(),polls.max())].to_csv(OUT/'missing_schedule.csv',index=False)
    # Retired change-only source remains separate. Its observation gaps give no survival evidence.
    l=pd.read_csv(RAW/'totals.csv').rename(columns={'total':'point'}).merge(p[['espn_id','tip','team1_away','team2_home']],on='espn_id',how='left')
    l['canonical']='espn:'+l.espn_id.astype(str)
    l['market']='total'
    l['age']=(time(l.obs_ts_utc)-time(l.book_ts_utc)).dt.total_seconds()
    l['mins']=(l.tip-time(l.obs_ts_utc)).dt.total_seconds()/60
    l['quality']='retired_changes_only'
    l.to_parquet(OUT/'legacy.parquet',index=False)
    keys={'heartbeats':len(polls),'unique_slots':seen.nunique(),'expected':len(grid),'missing':(x.polls==0).sum(),'start':str(polls.min()),'end':str(polls.max()),'median_gap':gaps.median(),'max_gap':gaps.max(),'gaps_over180':(gaps>180).sum(),'log_errors':len(err),'all_quotes':len(q),'totals':len(t),'legacy':len(l),'legacy_start':l.obs_ts_utc.min(),'miss_event_polls':int((miss['mask']!=15).sum()),'events':t.pl_event.nunique(),'games':t.espn_id.nunique(),'valid_matched':(t.valid&t.espn_id.notna()).sum(),'clock_negative':(t.age<0).sum(),'max_remaining':max(int(x) for x in re.findall(r'(\d+) requests left','\n'.join(log))),'min_remaining':min(int(x) for x in re.findall(r'(\d+) requests left','\n'.join(log)))}
    (OUT/'health.json').write_text(json.dumps(keys,default=int,indent=2))
    print(keys)
if __name__=='__main__':check(pd.read_parquet(OUT/'observations.parquet'),pd.read_parquet(OUT/'totals.parquet'),schedule())
