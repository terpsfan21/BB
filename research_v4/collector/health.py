"""Read-only, fixed-window health reports. Use a closed UTC window [start,end)."""
import argparse
import collections
import json
from pathlib import Path
import sqlite3

from .adapter import stamp


def readonly(path, immutable=False):
    uri=Path(path).resolve().as_uri()+'?mode=ro'+('&immutable=1' if immutable else '')
    db=sqlite3.connect(uri,uri=True)
    db.row_factory=sqlite3.Row
    return db


def report(db, name, start, end):
    db=db.cursor()
    db.row_factory=sqlite3.Row
    interval={'odds':120, 'injuries':900}[name]
    left,right=start.timestamp(),end.timestamp()
    if right<=left or left%interval or right%interval:
        raise ValueError('Require ordered, aligned, complete UTC slots')
    left,right=int(left)//interval,int(right)//interval
    rows=db.execute('SELECT * FROM polls WHERE job=? AND slot>=? AND slot<? ORDER BY slot',
                    (name,left,right)).fetchall()
    # A pause after either job applies to both jobs under the existing collector.
    pauses=db.execute('SELECT started_utc,pause_until_epoch FROM polls WHERE pause_until_epoch>?',
                      (left*interval,)).fetchall()
    grouped=collections.defaultdict(list)
    for p in rows:
        grouped[p['slot']].append(p)
    counts=collections.Counter()
    longest=0
    gap=0
    latest=None
    for slot in range(left,right):
        items=grouped[slot]
        if len(items)>1:
            counts['duplicate_slot_excess']+=len(items)-1
        if items:
            counts['attempt_slots']+=1
        elif any(stamp(p[0]).timestamp()<=slot*interval<p[1] for p in pauses):
            counts['quota_or_retry_pause']+=1
        else:
            counts['no_attempt_unknown']+=1
        ok=[p for p in items if p['status'] in ('ok','empty') and p['completed_utc']]
        if ok:
            counts['completed_slots']+=1
            latest=max(x['completed_utc'] for x in ok)
            gap=0
        else:
            gap+=1
            longest=max(longest,gap)
        if any(p['status']=='ok' and not p['clock_warning'] and
               (name!='odds' or (p['accepted'] or 0)>0) for p in ok):
            counts['nonempty_usable_slots']+=1
    n=right-left
    issues=db.execute('SELECT reason,COUNT(*) FROM rejects JOIN polls USING(poll_id) '
                      'WHERE job=? AND slot>=? AND slot<? GROUP BY reason',(name,left,right))
    return dict(job=name,expected_slots=n,attempts=len(rows),counts=dict(counts),latest_completion=latest,
                heartbeat_ratio=counts['completed_slots']/n,usable_ratio=counts['nonempty_usable_slots']/n,
                below_99pct=counts['completed_slots']*100<99*n,longest_uncompleted_slots=longest,
                statuses=dict(collections.Counter(p['status'] for p in rows)),issues=dict(issues),
                clock_warnings=sum(bool(p['clock_warning']) for p in rows),
                min_remaining=min((p['daily_remaining'] for p in rows if p['daily_remaining'] is not None),default=None))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path')
    parser.add_argument('start',type=stamp)
    parser.add_argument('end',type=stamp)
    parser.add_argument('--job',choices=['odds','injuries'],default='odds')
    a=parser.parse_args()
    connection=readonly(a.path)
    try:
        result=report(connection,a.job,a.start,a.end)
        print(json.dumps(result,indent=2))
    finally:
        connection.close()
    raise SystemExit(1 if result['below_99pct'] else 0)
