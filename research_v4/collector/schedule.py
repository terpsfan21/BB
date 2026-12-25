"""Independent schedule denominator and offline 60-second burst budget. No polling or scheduling."""
from collections import Counter
import pandas as pd

from .history import SEC,save


def read_schedule():
    path='data/forward/predictions.csv'
    schedule=pd.read_csv(path,usecols=['espn_id','run_ts_utc','kind','tip_utc','game_date'])
    schedule=schedule[schedule.kind.eq('prospective') & schedule.game_date.between('2026-12-07','2026-12-24')].dropna().copy()
    for col in ['run_ts_utc','tip_utc']:
        schedule[col]=pd.to_datetime(schedule[col],utc=True,format='mixed')
    schedule['espn_id']=schedule.espn_id.astype(int)
    return schedule.sort_values('run_ts_utc').drop_duplicates('espn_id').set_index('espn_id')


def coverage(schedule,totals,arrivals):
    cohort=schedule[schedule.tip_utc.between(arrivals.min(),arrivals.max()) & schedule.run_ts_utc.lt(schedule.tip_utc)].copy()
    cohort['any_poll_close']=cohort.tip_utc.apply(lambda t: bool(((arrivals>=t-300*SEC)&(arrivals<t)).any()))
    valid_id=totals[totals.espn_id.notna() & totals.espn_id.isin(cohort.index)].copy()
    valid_id['tip']=valid_id.espn_id.map(cohort.tip_utc)
    valid_id=valid_id[valid_id.obs_ts_utc.lt(valid_id.tip)]
    valid_id['good_close']=valid_id.valid & valid_id.obs_ts_utc.ge(valid_id.tip-300*SEC)
    valid_id['raw_close']=valid_id.obs_ts_utc.ge(valid_id.tip-300*SEC)
    out=[]
    for book in ['Any',*sorted(valid_id.book.unique())]:
        frame=valid_id if book=='Any' else valid_id[valid_id.book.eq(book)]
        has_data=cohort.index.isin(frame.espn_id)
        has_close=cohort.index.isin(frame[frame.raw_close].espn_id)
        good=cohort.index.isin(frame[frame.good_close].espn_id)
        out.append(dict(book=book,scheduled=len(cohort),mapped_total=has_data.sum(),no_mapping_or_total=(~has_data).sum(),
                        no_heartbeat_5m=(~cohort.any_poll_close).sum(),
                        heartbeat_but_no_book_or_link=(cohort.any_poll_close & ~has_close).sum(),
                        listed_but_invalid_5m=(has_close & ~good).sum(),valid_5m=good.sum()))
    save(pd.DataFrame(out),'schedule_totals')


def burst_plan(schedule,day,extra_cap=90):
    """Return offline candidate 120-second cells, each allowing one additional midpoint if ever approved."""
    tomorrow=day+pd.Timedelta('1d')
    seen=schedule[schedule.run_ts_utc.lt(day)]
    scores=Counter()
    for tip in seen.tip_utc:
        for begin,end in [(-1470,-1410),(-30,0)]:
            a=max(day,tip+pd.Timedelta(minutes=begin))
            b=min(tomorrow,tip+pd.Timedelta(minutes=end))
            if b>a:
                for t in pd.date_range(a.ceil('120s'),b,freq='120s',inclusive='left'):
                    if t+60*SEC<b:
                        scores[t]+=1
    chosen=sorted(scores,key=lambda t:(-scores[t],t))[:extra_cap]
    return set(chosen),len(scores)


def main():
    schedule=read_schedule()
    totals=pd.read_parquet('work3/totals.parquet',columns=['obs_ts_utc','espn_id','book','pl_event','valid'])
    series=pd.to_datetime(open_polls(),utc=True)
    coverage(schedule,totals,series)
    first=totals.groupby(['pl_event','book']).obs_ts_utc.min().dt.floor('120s')
    out=[]
    for day in pd.date_range(series.min().ceil('D'),series.max().floor('D'),inclusive='left',freq='D'):
        plan,n=burst_plan(schedule,day)
        mask=first.dt.floor('D').eq(day)
        out.append(dict(day=day.date(),hot_cells=n,extra_calls=len(plan),daily_requests=816+len(plan),
                        headroom_after_reserve=144-len(plan),first_listings=mask.sum(),first_inside_plan=first[mask].isin(plan).sum()))
    save(pd.DataFrame(out),'adaptive')


def open_polls():
    from .history import ROOT
    return [s for s in (ROOT/'quote_polls.txt').read_text().splitlines() if s[:10]<'2026-12-22']


if __name__=='__main__':
    main()
