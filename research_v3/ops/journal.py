"""Write-once, zero-stake operational records for separate research cohorts.

This module cannot schedule, call a provider, place orders or grade results.
A separate custodian must approve and externally verify an immutable manifest.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timezone, timedelta

BASE=Path('work3/ops')
START=datetime.fromisoformat('2027-11-01T05:00:00+00:00')
END=datetime.fromisoformat('2028-04-15T04:00:00+00:00')
GATE=datetime.fromisoformat('2028-04-15T05:00:00+00:00')
BOOKS=('DraftKings','FanDuel','BetMGM','Pinnacle')
COHORTS=('v3','propline')
KEYS={'game_id','tip','decision','book','observed','updated','status','total','over','under','asof','mu','sd'}
OPENING={'expected_move','p_up','p_flat','p_down','p_60'}
def now():
    return datetime.now(timezone.utc)
def stamp(x):
    if not isinstance(x,str):
        raise ValueError('expected ISO timestamp')
    d=datetime.fromisoformat(x.replace('Z','+00:00'))
    if d.utcoffset() is None:
        raise ValueError('timezone required')
    return d.astimezone(timezone.utc)
def canonical(x):
    return json.dumps(x,allow_nan=False,sort_keys=True,separators=(',',':'))
def digest(x):
    return hashlib.sha256(canonical(x).encode()).hexdigest()
def number(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
def path(cohort):
    if cohort not in COHORTS:
        raise ValueError('unknown cohort')
    return BASE/(cohort+'.sqlite')
def register(cohort,manifest):
    """External approval reference only. No internal signing or automatic activation."""
    p=path(cohort)
    fields={'cohort','policy_sha256','model_sha256','custodian_receipt','min_coverage','min_events','primary_endpoint'}
    if (set(manifest)!=fields or manifest['cohort']!=cohort or now()>=START
        or not all(re.fullmatch('[0-9a-f]{64}',manifest[k]) for k in ('policy_sha256','model_sha256','custodian_receipt'))
        or not number(manifest['min_coverage'],.01,1)
        or type(manifest['min_events'])!=int or manifest['min_events']<1
        or manifest['primary_endpoint'] not in ('opening_move_mae','direction_brier','time60_brier','score_mae','unit_return')):
        raise ValueError('incomplete or late research registration')
    p.parent.mkdir(parents=True,exist_ok=True)
    os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
    db=sqlite3.connect(p)
    try:
        with db:
            db.execute("create table freeze(k int primary key check(k=1), data text not null)")
            db.execute("insert into freeze values(1,?)",(canonical(dict(manifest,frozen=now().isoformat())),))
            db.execute("""create table journal(id integer primary key, game text unique not null, recorded text not null,
                 quotes int check(quotes in (0,1)), forecast int check(forecast in (0,1)), data text not null,
                 stake int not null check(stake=0), head text unique not null)""")
            for t in ['freeze','journal']:
                for op in ['delete','update']:
                    db.execute(f"create trigger guard_{t}_{op} before {op} on {t} begin select raise(abort,'immutable'); end")
    finally:
        db.close()
    return health(cohort)
def verify(db,cohort):
    m=json.loads(db.execute("select data from freeze where k=1").fetchone()[0])
    if m['cohort']!=cohort or stamp(m['frozen'])>=START:
        raise ValueError('wrong freeze')
    head=digest(m)
    for game,at,quotes,pred,data,stored in db.execute("select game,recorded,quotes,forecast,data,head from journal order by id"):
        head=digest([head,game,at,quotes,pred,data])
        if head!=stored:
            raise ValueError('integrity failure')
    return digest(m),head
def connect(cohort,mode):
    p=path(cohort)
    if p.is_symlink(): raise ValueError('symbolic link')
    return sqlite3.connect(p.resolve().as_uri()+'?mode='+mode,uri=True)
def health(cohort):
    p=path(cohort)
    if not p.exists():
        return dict(cohort=cohort,status='unregistered',records=0,quotes=0,forecasts=0)
    db=connect(cohort,'ro')
    try:
        db.execute('begin')
        manifest,head=verify(db,cohort)
        n,q,f,last=db.execute("select count(*),coalesce(sum(quotes),0),coalesce(sum(forecast),0),max(recorded) from journal").fetchone()
        return dict(cohort=cohort,status='sealed',records=n,quotes=q,forecasts=f,last=last,manifest=manifest,head=head)
    finally:
        db.close()
def append(cohort,row,approved_manifest):
    """Only first event-level decision. Include misses and unavailable observations."""
    if set(row)!=KEYS|OPENING or not re.fullmatch('espn:[0-9]{6,12}',row['game_id']) or row['book'] not in BOOKS:
        raise ValueError('invalid record shape')
    if cohort=='propline' and row['book']!='DraftKings':
        raise ValueError('paired comparator is DraftKings')
    lock=now()
    decision,tip=stamp(row['decision']),stamp(row['tip'])
    if not (START<=decision<=lock<tip<END and lock-decision<=timedelta(seconds=30)):
        raise ValueError('out of window or backdated')
    status=row['status']
    if status not in ('open','unavailable','failed','suspended','stale','unmatched','invalid'):
        raise ValueError('unknown market status')
    valid=int(status=='open')
    pred=int(row['mu'] is not None)
    if valid:
        updated,observed=stamp(row['updated']),stamp(row['observed'])
        if not (updated<=observed<=decision and lock-updated<=timedelta(seconds=180)
                and number(row['total'],95,220) and row['total']*2%1==0
                and all(number(row[k],-300,300) and abs(row[k])>=100 for k in ('over','under'))):
            raise ValueError('quote gate')
        def implied(x):
            return 100/(100+x) if x>0 else -x/(100-x)
        if not 1<=implied(row['over'])+implied(row['under'])<=1.12:
            raise ValueError('overround')
    elif any(row[k] is not None for k in ('observed','updated','total','over','under')):
        raise ValueError('record reason only for a nonoffer')
    if pred:
        if not (stamp(row['asof'])<=decision and number(row['mu'],60,300) and number(row['sd'],.1,80)):
            raise ValueError('model gate')
    elif row['sd'] is not None or row['asof'] is not None:
        raise ValueError('partial model')
    # Require a pre-observation independent projection plus an opening model.
    # The quote may inform the movement probabilities, never the projection.
    if pred and valid:
        if not (stamp(row['asof'])<observed and number(row['expected_move'],-50,50)
                and all(number(row[k],0,1) for k in ('p_up','p_flat','p_down','p_60'))
                and abs(sum(row[k] for k in ('p_up','p_flat','p_down'))-1)<1e-6):
            raise ValueError('opening forecast gate')
    elif any(row[k] is not None for k in OPENING):
        raise ValueError('orphan movement estimate')
    record=dict(row,decision_status='PASS',reason='NO_AUTHORIZED_POLICY' if valid else status)
    data=canonical(record)
    db=connect(cohort,'rw')
    try:
        with db:
            db.execute("begin immediate")
            manifest,head=verify(db,cohort)
            if manifest!=approved_manifest: raise ValueError('unexpected registration')
            at=now()
            if at<lock or at>=tip or at-decision>timedelta(seconds=30) or (valid and at-updated>timedelta(seconds=180)):
                raise ValueError('lock expired')
            key=row['game_id']
            body=[key,at.isoformat(),valid,pred,data]
            new=digest([head]+body)
            db.execute("insert into journal(game,recorded,quotes,forecast,data,stake,head) values(?,?,?,?,?,0,?)",body+[new])
            return new
    finally:
        db.close()
if __name__=='__main__':
    print(canonical([health(c) for c in COHORTS]))
