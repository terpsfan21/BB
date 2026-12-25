"""Validate the unmodified decoded PropLine payload passed to the legacy parser."""
import datetime as dt
import math
from collections import Counter, defaultdict

BOOKS = {'draftkings':'DraftKings', 'fanduel':'FanDuel', 'betmgm':'BetMGM', 'pinnacle':'Pinnacle'}
MARKETS = {'totals':'total', 'spreads':'spread', 'h2h':'moneyline'}
UTC = dt.timezone.utc


def iso(t):
    return t.astimezone(UTC).isoformat(timespec='microseconds').replace('+00:00','Z')


def stamp(value):
    try:
        t = dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return t.astimezone(UTC) if t.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def number(x):
    if isinstance(x, bool) or not isinstance(x,(int,float)) or abs(x)>1e9 or not math.isfinite(x):
        return None
    return x


def short(s):
    return s if isinstance(s,str) and 0<len(s)<=200 else ''


def key(e):
    if not isinstance(e,dict):
        return ''
    k = e.get('id')
    return short(str(k)) if type(k) in (int,str) else ''


def items(x):
    return x if isinstance(x, list) else []


def side(e,o,market):
    if market == 'total':
        return {'Over':0,'Under':1}.get(short(o.get('name')))
    matches = [i for i,tag in enumerate(('home','away'))
               if o.get('side')==tag or (short(o.get('name')) and o.get('name')==e.get(tag+'_team'))]
    return matches[0] if len(matches)==1 else None


def parse_market(e, m, market):
    errors=[]
    sides=[[],[]]
    outcomes=items(m.get('outcomes'))
    for o in outcomes:
        pos=side(e,o,market) if isinstance(o,dict) else None
        if pos is not None:
            sides[pos].append(o)
    if len(outcomes)!=2 or list(map(len,sides))!=[1,1]:
        errors.append('duplicate_side' if any(len(v)>1 for v in sides) else 'missing_or_ambiguous_side')
    a,b=[v[0] if len(v)==1 else {} for v in sides]
    p,r=[number(o.get('price')) for o in (a,b)]
    if None in (p,r) or min(abs(p),abs(r))<100:
        errors.append('invalid_price')
    x,y=[number(o.get('point')) for o in (a,b)] if market!='moneyline' else [0,0]
    if None in (x,y):
        errors.append('missing_strike')
    elif (market=='total' and x!=y) or (market=='spread' and x!=-y):
        errors.append('strike_mismatch')
    if market=='total':
        if x is not None and not 90<=x<=220:
            errors.append('total_range')
        if 'invalid_price' not in errors:
            hold=sum(100/(v+100) if v>0 else -v/(100-v) for v in (p,r))-1
            if not -1e-10<=hold<=.1200000001:
                errors.append('total_hold')
    return x,p,r,y,errors


def inspect_payload(db, poll_id, events, parsed, clock_warning):
    """Append observed main listings including failures. Absence is a separate record."""
    if not isinstance(events,list):
        raise ValueError('invalid odds shape')
    rejects=[]
    records=[]
    counts=Counter(key(e) for e in events)
    def reject(event,book,market,reason,detail=None):
        rejects.append((poll_id,event,book,market,reason,detail))
    for e in events:
        eid=key(e)
        if not eid:
            reject(None,None,None,'missing_id')
            continue
        a,h=[short(e.get(k+'_team_key')).replace('_',' ') for k in ('away','home')]
        tip=stamp(e.get('commence_time'))
        base=[]
        if e.get('live') or (tip and tip<=parsed):
            reject(eid,None,None,'live_or_started')
            continue
        if counts[eid]>1:
            base.append('duplicate_event')
        if not a or not h or a==h or not tip:
            base.append('bad_identity_or_tip')
        if clock_warning:
            base.append('clock_warning')
        found=defaultdict(list)
        for b in items(e.get('bookmakers')):
            bk=BOOKS.get(short(b.get('key'))) if isinstance(b,dict) else None
            if not bk:
                reject(eid,None,None,'unrequested_or_bad_book')
                continue
            found[bk].append(b)
        for book in BOOKS.values():
            if book not in found:
                reject(eid,book,None,'missing_book')
                continue
            menus=defaultdict(list)
            for b in found[book]:
                for m in items(b.get('markets')):
                    market=MARKETS.get(short(m.get('key'))) if isinstance(m,dict) else None
                    if not market or m.get('line_type')!='main' or m.get('team') or m.get('period'):
                        reject(eid,book,market,'out_of_scope')
                        continue
                    menus[market].append(m)
            for market in MARKETS.values():
                group=menus[market]
                if not group:
                    reject(eid,book,market,'missing_market')
                    continue
                prior=db.execute('SELECT book_ts_utc,point,price1,price2 FROM quotes WHERE '
                                 'pl_event=? AND book=? AND market=? ORDER BY rowid DESC LIMIT 1',
                                 (eid,book,market)).fetchone()
                for m in group:
                    errors=base.copy()
                    if len(found[book])>1:
                        errors.append('duplicate_book')
                    if len(group)>1:
                        errors.append('duplicate_main')
                    suspended=bool(m.get('suspended_at') or m.get('suspended') or m.get('is_suspended'))
                    if suspended:
                        errors.append('suspended')
                    x,p,r,y,problems=parse_market(e,m,market)
                    errors.extend(problems)
                    provider=stamp(m.get('last_update'))
                    if provider is None:
                        errors.append('provider_clock_missing')
                    else:
                        age=(parsed-provider).total_seconds()
                        if age<0:
                            errors.append('provider_future')
                        if age>180:
                            errors.append('stale')
                        if prior and prior[0]:
                            if iso(provider)<prior[0]:
                                errors.append('provider_reversal')
                            elif iso(provider)==prior[0] and tuple(prior[1:])!=(x,p,r):
                                errors.append('provider_tie_changed')
                    records.append([poll_id,iso(parsed),eid,a,h,iso(tip) if tip else None,
                                    book,market,x,p,r,iso(provider) if provider else None,y,int(suspended),
                                    errors,stamp(m.get('suspended_at'))])
    board=defaultdict(list)
    for v in records:
        if v[7]=='total' and not v[14]:
            board[v[2]].append(v[8])
    rows=[]
    for v in records:
        errors=v[14]
        pts=board[v[2]]
        if v[7]=='total' and not errors and max(pts)-min(pts)>8:
            errors.append('board_dispersion')
        for err in errors:
            reject(v[2],v[6],v[7],err,iso(v[15]) if err=='suspended' and v[15] else None)
        rows.append(v[:14]+['|'.join(errors) or 'pass',int(not errors)])
    # Unseen schedules require an outside registry. Only flag events previously listed and still due.
    for (eid,) in db.execute('SELECT pl_event FROM active WHERE tip>?',(iso(parsed),)):
        if eid not in counts:
            reject(eid,None,None,'missing_event')
    db.execute('DELETE FROM active WHERE tip<=?',(iso(parsed),))
    for e in events:
        if key(e) and (t:=stamp(e.get('commence_time'))) and not e.get('live') and t>parsed:
            db.execute('INSERT OR REPLACE INTO active VALUES (?,?)',(key(e),iso(t)))
    db.executemany('INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',rows)
    db.executemany('INSERT INTO rejects VALUES (?,?,?,?,?,?)',rejects)
    return len(rows),sum(v[-1] for v in rows),len(rejects)
