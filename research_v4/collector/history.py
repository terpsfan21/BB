"""Private offline audit, UTC. No quotes or team names in aggregate exports."""
from pathlib import Path
import json
import re
import numpy as np
import pandas as pd

ROOT = Path('data/raw/propline')
OUT = Path('work4/collector')
KEY = ['pl_event', 'book', 'market']
SEC = pd.Timedelta(seconds=1)


def save(df, name):
    df.to_csv(OUT / f'{name}.csv', index=False, float_format='%.5f')


def audit_polls():
    audit = pd.read_csv('work3/poll_audit.csv', index_col=0, parse_dates=True)
    arrivals = pd.DatetimeIndex(pd.to_datetime((ROOT/'quote_polls.txt').read_text().splitlines(), utc=True)).sort_values()
    arrivals = arrivals[arrivals < pd.Timestamp('2026-12-22', tz='UTC')]
    slots = arrivals.floor('120s')
    assert slots.value_counts().reindex(audit.index, fill_value=0).eq(audit.polls).all()
    assert slots.min() == audit.index.min() and slots.max() == audit.index.max()
    commits = pd.DatetimeIndex(pd.to_datetime(pd.read_csv('work4/backup_commits.csv').committed_utc, utc=True)).sort_values()
    audit['missed'] = audit.polls.eq(0)
    audit['duplicates'] = (audit.polls-1).clip(lower=0)
    audit['empty'] = audit.polls.gt(0) & audit.rows.eq(0)
    audit['expected'] = 1
    for label, key in [('utc_date', audit.index.date), ('utc_hour', audit.index.hour)]:
        frame = audit.groupby(key).sum(numeric_only=True)
        frame['capture'] = 1-frame.missed/frame.expected
        frame['max_misses_for_99pct'] = frame.expected//100
        save(frame.rename_axis(label).reset_index(), label)
    gaps = []
    for _, group in audit[audit.missed].groupby((~audit.missed).cumsum()):
        first, last = group.index.min(), group.index.max()
        left, right = arrivals[arrivals < first][-1], arrivals[arrivals > last][0]
        c = commits[commits >= right]
        gaps.append(dict(left_utc=left, right_utc=right, first_missing=first, missing_slots=len(group),
                         elapsed_s=(right-left)/SEC, commits_inside=int(((commits > left)&(commits < right)).sum()),
                         next_commit_delay_s=(c[0]-right)/SEC if len(c) else None,
                         reason='unknown_no_attempt_log'))
    gaps = pd.DataFrame(gaps)
    save(gaps, 'gap_runs')
    assert gaps.missing_slots.sum() == audit.missed.sum()
    log = (ROOT/'collector.log').read_text().splitlines()
    # Emit counts only. Never copy log lines, arbitrary errors, request headers, URLs or bodies.
    remain = [int(m[1]) for line in log if (m := re.search(r'(\d+) requests left', line))]
    meta = dict(slots=len(audit), received=len(arrivals), observed=slots.nunique(), missing=int(audit.missed.sum()),
                duplicate_slot_excess=len(arrivals)-slots.nunique(), max_gap_s=float(arrivals.to_series().diff().max()/SEC),
                gap_runs=len(gaps), commits=len(commits), gap_runs_with_commit=int(gaps.commits_inside.gt(0).sum()),
                resume_within_120s_before_commit=int(gaps.next_commit_delay_s.le(120).sum()),
                polls_within_120s_before_commit=int(sum(((commits>=t)&(commits<=t+120*SEC)).any() for t in arrivals)),
                log_lines=len(log), log_quota=len(remain), min_remaining=min(remain), max_remaining=max(remain),
                logged_odds=sum(bool(re.match(r'PropLine odds:', x)) for x in log),
                logged_injuries=sum(bool(re.match(r'PropLine injuries:', x)) for x in log),
                error_lines=sum(bool(re.search('HTTP [4-5][0-9]{2}|poll failed', line)) for line in log))
    return arrivals, audit, meta


def timing(q, arrivals):
    # Work on the unfiltered observation stream, including rejects. Audit-only final tip per event.
    q = q.sort_values('obs_ts_utc',kind='stable')
    q['both'] = q.price1.abs().ge(100) & q.price2.abs().ge(100)
    q['s'] = q.obs_ts_utc.dt.floor('120s')
    g = q.groupby('pl_event')
    events = g.agg(start=('obs_ts_utc','first'), tip=('commence_utc','last'),
                   tip_versions=('commence_utc','nunique'), mapped=('espn_id','nunique'))
    events['end'] = events.tip.clip(upper=arrivals.max()+SEC)
    events['eligible_close'] = events.tip.le(arrivals.max()) & events.tip_versions.eq(1)
    events['eligible_full_day'] = events.eligible_close & events.tip.ge(arrivals.min()+pd.Timedelta('24h'))
    events['life_slots'] = ((events.end.dt.ceil('120s')-events.start.dt.floor('120s'))/(120*SEC)).astype(int)
    slots = arrivals.floor('120s').unique()
    events['life_heartbeats'] = [int(((slots>=a.floor('120s')) & (slots<z)).sum()) for a,z in zip(events.start,events.end)]
    grid = pd.MultiIndex.from_product([events.index, sorted(q.book.unique()), sorted(q.market.unique())], names=KEY)
    pre = q[q.obs_ts_utc.lt(q.pl_event.map(events.tip))]
    x = pre.groupby(KEY).agg(first=('obs_ts_utc','first'), first_valid=('valid','first'), last=('obs_ts_utc','last'),
                             rows=('valid','size'), both=('both','sum'), valid=('valid','sum'),
                             quote_slots=('s','nunique'), unchanged=('unchanged','sum'))
    x['last_good'] = pre[pre.valid].groupby(KEY).obs_ts_utc.max()
    x['good_slots'] = pre[pre.valid].groupby(KEY).s.nunique()
    x = x.reindex(grid).reset_index().join(events,on='pl_event')
    counts = ['rows','both','valid','quote_slots','good_slots','unchanged','first_valid']
    x[counts] = x[counts].fillna(0).astype(int)
    x['seen'] = x['first'].notna()
    x['any_valid'] = x.valid.gt(0)
    x['first_lead_min'] = (x.tip-x['first'])/(60*SEC)
    x['last_lag_s'] = (x.tip-x['last'])/SEC
    x['last_good_lag_s'] = (x.tip-x.last_good)/SEC
    x['prev_poll_gap_s'] = x['first'].map(arrivals.to_series().diff()/SEC)
    x['first_with_prev_180'] = x.prev_poll_gap_s.le(180)
    x['early_12h'] = x.first_lead_min.ge(720)
    x['early_24h'] = x.first_lead_min.ge(1440)
    for s in [120,300,600]:
        x[f'last_good_{s}'] = x.last_good_lag_s.le(s) & x.eligible_close
    x['last_raw_300'] = x.last_lag_s.le(300) & x.eligible_close
    x['first_and_last_300'] = x.last_good_300 & x.first_valid.eq(1)
    x['first_bounded_and_last_300'] = x.first_and_last_300 & x.first_with_prev_180
    x['event_num'] = pd.factorize(x.pl_event, sort=True)[0]+1
    save(x.drop(columns=['pl_event','first','last','last_good','start','tip','end']),'event_book_market')
    rows=[]
    for subset, frame in [('all', x), ('mature_stable',x[x.eligible_close]), ('mature_24h',x[x.eligible_full_day])]:
        for (book,market), y in frame.groupby(['book','market']):
            sums = y[counts+['seen','any_valid','life_slots','life_heartbeats','first_with_prev_180',
                             'early_12h','early_24h','last_good_120','last_good_300','last_good_600',
                             'last_raw_300','first_and_last_300','first_bounded_and_last_300']].sum()
            rows.append(dict(subset=subset, book=book, market=market, events=len(y),
                             first_lead_min_median=y.first_lead_min.median(), last_good_lag_s_median=y.last_good_lag_s.median(),
                             **sums.astype(int).to_dict()))
    save(pd.DataFrame(rows),'coverage')
    totals=x[x.eligible_close & x.market.eq('total')]
    z=totals.groupby('event_num')[['seen','first_valid','last_good_300','first_bounded_and_last_300']].sum()
    save(z.apply(pd.Series.value_counts).reindex(range(5)).fillna(0).astype(int).rename_axis('n_books').reset_index(),'total_breadth')
    return dict(events=len(events), stable_mature=int(events.eligible_close.sum()), tip_revised=int(events.tip_versions.gt(1).sum()),
                right_censored=int(events.tip.gt(arrivals.max()).sum()), rows=len(q), two_prices=int(q.both.sum()), valid=int(q.valid.sum()))


def cadence():
    rows=[]
    for hot, hours, cold in [(60,24,60),(90,24,90),(105,24,105),(120,24,120),(180,24,180),(300,24,300),
                             (60,12,300),(60,4,120),(60,3,120),(90,16,300),(120,16,300)]:
        odds=int(np.ceil(3600*hours/hot)+np.ceil(3600*(24-hours)/cold))
        rows.append(dict(hot_s=hot,hot_hours=hours,cold_s=cold,odds=odds,injuries=96,nominal=odds+96,
                         reserve=40,headroom=1000-40-96-odds,feasible=odds+96<=960,
                         preserves_120s_grid=(120%hot==0 and 120%cold==0)))
    save(pd.DataFrame(rows),'cadence')


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    arrivals, audit, meta=audit_polls()
    q=pd.read_parquet('work3/observations.parquet', columns=KEY+['obs_ts_utc','commence_utc','espn_id','valid','unchanged','price1','price2'])
    assert q.obs_ts_utc.isin(arrivals).all() and q.obs_ts_utc.nunique()==len(arrivals)
    assert audit.rows.eq(q.groupby(q.obs_ts_utc.dt.floor('120s')).size().reindex(audit.index,fill_value=0)).all()
    meta.update(timing(q,arrivals))
    cadence()
    (OUT/'summary.json').write_text(json.dumps(meta,indent=2)+'\n')


if __name__ == '__main__':
    main()
