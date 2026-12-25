"""Offline rehearsal. No account, market calls, live enrollment or grading interface."""
import json,sqlite3
from collections import Counter
from pathlib import Path
from .pregame.pricing import stamp,digest,score_state
from .distribution import summary
from .collector.adapter import BOOKS

def pack(x):
    return json.dumps(x,allow_nan=False,separators=(',',':'),sort_keys=True)

class Rehearsal:
    def __init__(self,path,distribution):
        self.tables=distribution
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.executescript("""
        pragma synchronous=FULL;
        create table if not exists log(seq integer primary key,kind text,k text,body text,prev text,h text unique);
        create unique index if not exists once on log(kind,k) where kind in ('policy','fixture','first','poll','state','retention','close');
        create trigger if not exists no_edit before update on log begin select raise(abort,'sealed');end;
        create trigger if not exists no_delete before delete on log begin select raise(abort,'sealed');end;
        """)
        self.verify()
        policy={'simulation':True,'table_digest':digest(distribution),'version':'draft-b.2','stake':0}
        with self.atomic():
            saved=self.get('policy','B')
            if saved is None:self.add('policy','B',policy)
            elif saved!=policy:raise ValueError('incompatible policy')
    def atomic(self):
        self.db.execute('BEGIN IMMEDIATE')
        return self.db
    def anchor(self):
        x=self.db.execute('select h from log order by seq desc limit 1').fetchone()
        return x[0] if x else '0'*64
    def verify(self,anchor=None):
        prev='0'*64
        for n,(seq,t,k,b,p,h) in enumerate(self.db.execute('select * from log order by seq'),1):
            if n!=seq or p!=prev or digest([p,t,k,b])!=h:raise ValueError('chain damaged')
            prev=h
        if anchor is not None and prev!=anchor:raise ValueError('anchor mismatch')
        return prev
    def add(self,t,k,d):
        prev=self.anchor();b=pack(d)
        self.db.execute('insert into log(kind,k,body,prev,h) values(?,?,?,?,?)',(t,k,b,prev,digest([prev,t,k,b])))
    def get(self,t,k):
        a=self.db.execute('select body from log where kind=? and k=?',(t,k)).fetchone()
        return json.loads(a[0]) if a else None
    def fixture(self,game,tip,recorded):
        if stamp(recorded)>=stamp(tip):raise ValueError('late schedule')
        with self.atomic():self.add('fixture',str(game),dict(tip=tip,recorded=recorded))
    def prepare(self,state,completed):
        g=str(state['game_id']);f=self.get('fixture',g)
        if state['simulation'] is not True or not f or stamp(f['tip'])!=stamp(state['tip_utc']):
            raise ValueError('wrong fixture or clock')
        if not stamp(f['recorded'])<=stamp(state['asof'])<=stamp(completed)<stamp(f['tip']):
            raise ValueError('invalid preparation time')
        with self.atomic():self.add('state',g,dict(completed=completed,state=state))
    def decide(self,g,f,q,observed,decided,crosswalk,prev):
        book=q['book'];state=self.get('state',g)
        reason=None
        result={'poll_id':q['poll_id'],'pl_event':q['pl_event'],'observed':q['receipt_utc'],
                'time':decided,'book':book,'original':q,'identity':crosswalk,'stake':0,
                'state_sha256':state['state']['state_sha256'] if state else None}
        try:
            pub=stamp(q['publication_utc']) if q.get('publication_utc') else None
            check=min(observed,pub) if pub else observed
            age=(observed-stamp(q['book_ts_utc'])).total_seconds()
            if not (stamp(f['recorded'])<check and stamp(crosswalk['verified'])<check
                and crosswalk['away']==q['away'] and crosswalk['home']==q['home']
                and stamp(f['tip'])==stamp(q['commence_utc']) and crosswalk['verified_ids'] is True):
                reason='identity_or_schedule'
            elif not stamp(q['request_utc'])<=observed<=stamp(q['parse_utc'])<=stamp(q['completed_utc'])<=stamp(decided)<stamp(f['tip']) or (pub and pub>observed):
                reason='clock_order'
            elif (stamp(decided)-observed).total_seconds()>30:reason='late_decision'
            elif q['poll_status']!='ok' or q['clock_warning']!=0 or q['valid']!=1 or q['suspended']!=0:
                reason='unsafe_listing'
            elif not 0<=age<=180 or not 0<=(stamp(decided)-stamp(q['book_ts_utc'])).total_seconds()<=180:
                reason='stale'
            elif q['point']!=q['point2'] or not all(100<=abs(q[x])<=5000 for x in ('price1','price2')):
                reason='terms'
            elif not prev or not 105<=(observed-stamp(prev)).total_seconds()<=135:reason='unbracketed'
            elif not state or stamp(state['completed'])>=check:reason='no_prior_state'
            elif state['state']['status']!='ready':reason=state['state'].get('reason') or 'unready'
            else:
                result.update(score_state(state['state'],q['receipt_utc'],q['point'],simulation=True))
                result['basis']='publication' if pub else 'first_observation_only'
                result['signal']=book=='DraftKings' and abs(result['expected_movement'])>=1
                result['action']='observe' if book!='DraftKings' else ('track' if result['signal'] else 'pass')
                if book in self.tables:
                    from zoneinfo import ZoneInfo
                    month=stamp(f['tip']).astimezone(ZoneInfo('America/New_York')).month
                    result['diagnostic_only']=summary(self.tables[book],result['expected_movement'],month)
        except (TypeError,KeyError,ValueError,OverflowError):
            reason='malformed_or_invalid_input'
        result['reason']=reason
        if reason:
            for k in ('expected_movement','estimated_close','signal','diagnostic_only'):result.pop(k,None)
        return result

    def consume(self,poll,quotes,crosswalk,decided):
        """One durable transaction per poll. Only a documented absence brackets an opener."""
        pid=poll['poll_id']
        with self.atomic():
            quotes=list(quotes)
            snapshot=digest([poll,quotes])
            old=self.get('poll',pid)
            if old:
                if old['snapshot']!=snapshot:raise ValueError('conflicting poll replay')
                return
            dup=Counter((str(q['pl_event']),q['book']) for q in quotes if q['market']=='total')
            self.check_terms(quotes,poll,decided)
            prev=self.db.execute("select body from log where kind='poll' order by seq desc limit 1").fetchone()
            last=json.loads(prev[0]) if prev else {}
            if last and stamp(last['decision'])>stamp(decided):raise ValueError('out of order replay')
            seen=set()
            for raw in quotes:
                if raw['market']!='total' or raw['book'] not in BOOKS.values():continue
                if raw['poll_id']!=pid:raise ValueError('wrong poll')
                q={**raw,'poll_status':poll['status'],'clock_warning':poll['clock_warning']}
                event=str(q['pl_event']);book=q['book'];eid=event+'|'+book
                if dup[event,book]>1 or q.get('receipt_utc')!=poll['receipt_utc']:q['valid']=0
                seen.add(eid)
                x=crosswalk.get(event)
                g=str(x['game_id']) if x else ''
                f=self.get('fixture',g)
                if not f:
                    self.add('unmapped',eid,q)
                    continue
                key=g+'|'+book
                if self.get('first',key):
                    self.add('follow',key,dict(**q,decision_utc=decided))
                    continue
                # No backfilling a missed linkage by matching a later quote.
                if self.get('unmapped',eid):
                    self.add('first',key,dict(reason='missed_link_or_late',original=q,stake=0))
                    continue
                before=last.get('receipt') if eid in last.get('absent',[]) else None
                try:
                    obs=stamp(q['receipt_utc'])
                    if q['receipt_utc']!=poll['receipt_utc']:raise ValueError('clock')
                    result=self.decide(g,f,q,obs,decided,x,before)
                except (ValueError,TypeError,KeyError):
                    result=dict(reason='missing_clock',original=q,stake=0)
                self.add('first',key,result)
            clean=poll['status']=='ok' and poll['clock_warning']==0
            self.add('poll',pid,dict(decision=decided,receipt=poll['receipt_utc'],snapshot=snapshot,status=poll['status'],
                absent=sorted(set(poll.get('absent',[]))-seen) if clean else []))
    @staticmethod
    def usable(q,original,when):
        try:
            obs=stamp(q['receipt_utc'])
            return (q['valid']==1 and q['suspended']==0 and q['poll_status']=='ok'
                and q['clock_warning']==0 and q['point']==q['point2'] and 80<=q['point']<=250
                and all(100<=abs(q[k])<=5000 for k in ('price1','price2'))
                and all(q[k]==original[k] for k in ('away','home','pl_event','book','market'))
                and stamp(q['commence_utc'])==stamp(original['commence_utc'])
                and stamp(q['request_utc'])<=obs<=stamp(q['parse_utc'])<=stamp(q['completed_utc'])
                <=stamp(when)<stamp(original['commence_utc'])
                and stamp(q['book_ts_utc'])<=obs
                and (stamp(when)-stamp(q['book_ts_utc'])).total_seconds()<=180)
        except (KeyError,TypeError,ValueError,OverflowError):
            return False

    def check_terms(self,quotes,poll,decided):
        # Missing polls, visible changes and confirmed persistence are distinct outcomes.
        active=self.db.execute("""select k,body from log a where kind='first'
            and json_extract(body,'$.signal')=1 and not exists
            (select 1 from log z where z.k=a.k and z.kind='retention')""").fetchall()
        for key,body in active:
            first=json.loads(body)
            orig=first['original']
            side='price1' if first['expected_movement']>0 else 'price2'
            found=[q for q in quotes if q['market']=='total' and q['book']==orig['book']
                   and str(q['pl_event'])==str(orig['pl_event'])]
            status='unresolved'
            if len(found)==1:
                q=dict(found[0],poll_status=poll['status'],clock_warning=poll['clock_warning'])
                last=self.db.execute("select body from log where kind='follow' and k=? order by seq desc limit 1",
                                      (key,)).fetchone()
                prev=json.loads(last[0]) if last else orig
                if self.usable(q,orig,decided) and q['receipt_utc']==poll['receipt_utc']:
                    elapsed=(stamp(q['receipt_utc'])-stamp(first['observed'])).total_seconds()
                    gap=(stamp(q['receipt_utc'])-stamp(prev['receipt_utc'])).total_seconds()
                    if 0<gap<=135:
                        if q['point']!=orig['point'] or q[side]!=orig[side]:status='changed'
                        elif elapsed>=120:status='retained'
                        else:continue
                elif q.get('suspended')==1 and poll['status']=='ok' and poll['clock_warning']==0:
                    status='suspended'
            self.add('retention',key,dict(status=status,poll_id=poll['poll_id'],time=decided,
                                          paper_units=int(status=='retained'),stake=0))

    def close_at_tip(self,key,tip,through):
        first=self.get('first',key)
        if not first or first.get('reason') or self.get('close',key):return
        if first['signal'] and not self.get('retention',key):
            self.add('retention',key,dict(status='unresolved',time=through,paper_units=0,stake=0))
        # Final suitable same-book receipt in the last five minutes, recorded without grading.
        for (body,) in self.db.execute("select body from log where kind='follow' and k=? order by seq desc",(key,)):
            q=json.loads(body)
            if not self.usable(q,first['original'],q['decision_utc']):continue
            t=stamp(q['receipt_utc'])
            if stamp(first['observed'])<t and 0<(stamp(tip)-t).total_seconds()<=300:
                self.add('close',key,dict(status='proxy',poll_id=q['poll_id'],time=through,stake=0))
                return
        self.add('close',key,dict(status='missing',time=through,stake=0))


    def finalize_missing(self,through):
        with self.atomic():
            for g,f in self.db.execute("select k,body from log where kind='fixture'").fetchall():
                if stamp(json.loads(f)['tip'])>stamp(through):continue
                for b in BOOKS.values():
                    k=g+'|'+b
                    self.close_at_tip(k,json.loads(f)['tip'],through)
                    if not self.get('first',k):
                        self.add('first',k,dict(reason='no_mapped_listing_by_tip',time=through,stake=0))
    def health(self):
        self.verify()
        c=dict(self.db.execute('select kind,count(*) from log group by kind'))
        counts={k:c.get(k,0) for k in ('fixture','state','poll','first','unmapped','follow')}
        counts['pending']=4*counts['fixture']-counts['first']
        counts['abstained']=self.db.execute("select count(*) from log where kind='first' and json_extract(body,'$.reason') is not null").fetchone()[0]
        counts['missing_closes']=self.db.execute("select count(*) from log where kind='close' and json_extract(body,'$.status')='missing'").fetchone()[0]
        return counts

def from_snapshot(path,engine,crosswalk):
    """Simulate a 1s callback after completion. Requires event-specific evidence of absence."""
    from datetime import timedelta
    src=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    src.row_factory=sqlite3.Row
    try:
        for r in src.execute("select * from polls where job='odds' order by rowid"):
            poll=dict(r);pid=poll['poll_id']
            completion=poll['completed_utc'] or poll['started_utc']
            if not completion:raise ValueError('missing clock on poll')
            poll['absent']=[str(e)+'|'+b for e,b in src.execute(
                """select pl_event,book from rejects where poll_id=? and
                   (reason='missing_book' or (reason='missing_market' and market='total'))""",(pid,)) if e and b]
            quotes=[dict(x) for x in src.execute("select * from observations where poll_id=? and market='total'",(pid,))]
            engine.consume(poll,quotes,crosswalk,(stamp(completion)+timedelta(seconds=1)).isoformat())
    finally:src.close()
    return engine.health()
