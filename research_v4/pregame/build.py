"""Reduce a single-date, pre-quote basketball snapshot into sealed state records."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from research_v2.features import BOX, design
from research_v3.basket import early, internal
from research_v3.openers import curve, data
from .pricing import VERSION, MODEL_SHA, PRE_SHA, stamp, digest, seal

ROOT = Path(__file__).resolve().parents[2]
EAST = ZoneInfo('America/New_York')
GEOSHA = 'a6dffc566a3196e0995c7925defdafa548bb8a8fa951d6ab2ea78abedeb0dd60'
BASE = 'season date muid team1 team2 neutral venue_city venue_state'.split()
SCHEDULE = 'game_id season date tip_utc team1 team2 neutral venue_city venue_state game_type received_utc'.split()
HISTORY = BASE + ['t1_pts','t2_pts']
BOXES = BASE + [f't{i}_{k}' for i in (1,2) for k in BOX] + [
    'overtimes','h1_total','h2_total','final_utc','received_utc']
RATINGS = ['season','team','rated',*early.FEATURES,'received_utc']
FILES = {'schedule':SCHEDULE, 'history':HISTORY, 'boxes':BOXES, 'ratings':RATINGS}
COUNTS = dict(enumerate([5516,5535,5540,5603,5328,3944,5475,5714,5726,5764,5752],2016))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def present(v):
    return isinstance(v,str) and v.strip()==v and v.lower() not in {'','unknown','tbd','none','nan','null'}


def load_table(folder, manifest, key, asof):
    spec = manifest['files'][key]
    raw = (folder/(key+'.parquet')).read_bytes()
    require(sha256(raw).hexdigest()==spec['sha256'], key+' hash mismatch')
    receipt = stamp(spec['received_utc'])
    require(present(spec['source']) and receipt <= asof, key+' unverified source or late receipt')
    frame = pd.read_parquet(BytesIO(raw),engine='pyarrow',use_threads=False)
    require(len(frame)==spec['rows'] and sorted(frame.columns)==sorted(FILES[key]), key+' schema or count')
    frame = frame.reset_index(drop=True)
    if 'received_utc' in frame:
        times = frame.received_utc.map(stamp)
        require((times <= receipt).all(), key+' rows after receipt')
        frame['received_utc'] = times
    for name in ['date','rated']:
        if name in frame:
            d = pd.to_datetime(frame[name],errors='raise',format='%Y-%m-%d')
            require(d.dt.tz is None and d.eq(d.dt.normalize()).all(), key+' invalid calendar day')
            frame[name] = d.astype('datetime64[ns]')
            require((d.dt.year + d.dt.month.ge(7)).eq(frame.season).all(),key+' incorrect season')
    require(pd.api.types.is_integer_dtype(frame.season) and frame.season.notna().all(),key+' invalid season')
    return frame


def load_models():
    import geonamescache
    geo = Path(geonamescache.__file__).parent/'data'/'cities1000.json'
    require(sha256(geo.read_bytes()).hexdigest()==GEOSHA, 'geography lookup mismatch')
    def load(filename, expected):
        raw = (ROOT/'work3'/filename).read_bytes()
        require(sha256(raw).hexdigest()==expected,'model hash mismatch')
        return json.loads(raw)
    return load('openers/expanded.json',MODEL_SHA), load('basket/v3a.json',PRE_SHA)


def validate_history(h, b, r, m, season, day):
    cutoff = day-pd.Timedelta(days=4)
    require(season>2016 and h.groupby('season').size().to_dict()==
            {yr:COUNTS[yr] for yr in range(2016,season) if yr in COUNTS}
            and h.season.max()==season-1,'incomplete prior seasons')
    require(stamp(m['files']['history']['received_utc']).astimezone(EAST).date()>h.date.max().date(),
            'history received before season complete')
    for df in [h,b]:
        require(not df.duplicated(['season','muid']).any() and (df.team1!=df.team2).all()
                and df.neutral.isin([0,1]).all() and df[['muid','team1','team2']].map(present).all().all()
                and df[['t1_pts','t2_pts']].ge(0).all().all()
                and (df.t1_pts!=df.t2_pts).all(), 'invalid historical identity or final score')
        pairs = [tuple(sorted(t)) for t in zip(df.team1,df.team2)]
        require(not pd.DataFrame({'day':df.date,'pair':pairs}).duplicated().any(),'duplicate historical game')
    require(b.season.eq(season).all() and r.season.eq(season).all(),'wrong current season')
    require(len(b)>0 and len(r)>0,'missing current season history')
    end = pd.Timestamp(m['complete_through'])
    require(end==end.normalize() and cutoff<=end<day and b.date.le(end).all()
            and m['d1_finals_expected']==len(b)
            and stamp(m['files']['boxes']['received_utc']).astimezone(EAST).date()>end.date(),
            'D1 box coverage gap')
    final = b.final_utc.map(stamp)
    require((final<=b.received_utc).all(),'box received before final')
    final_day = pd.to_datetime(final.dt.tz_convert(EAST).dt.date)
    require((final_day-b.date).dt.days.between(0,1).all(),'final date mismatch')
    require(not r.duplicated(['season','team','rated']).any() and r.team.map(present).all(),
            'ambiguous rating')
    rating_day = pd.to_datetime(r.received_utc.dt.tz_convert(EAST).dt.date)
    require((r.rated < rating_day).all() and r.rated.lt(day).all(),'impossible rating vintage')
    require(r.adjt.between(40,110).all() and r.adjoe.between(40,180).all()
            and r.adjde.between(40,180).all(), 'rating out of range')
    b = b.loc[b.date<=cutoff].reset_index(drop=True)
    require(len(b)>0,'no eligible D-4 boxes')
    numeric = [f't{i}_{k}' for i in (1,2) for k in BOX]+['overtimes']
    require(np.isfinite(b[numeric]).all().all() and (b[numeric]%1==0).all().all(),
            'missing or fractional box data')
    b['total'] = b.t1_pts+b.t2_pts
    return b


def snapshots(s, r, lag):
    last = r.loc[r.rated<=s.date.iloc[0]-pd.Timedelta(days=lag)].sort_values(
        'rated').drop_duplicates('team',keep='last').set_index('team')
    snap = s[['season','date','neutral']].copy()
    for i in (1,2):
        for k in [*early.FEATURES,'rated','received_utc']:
            snap[k+str(i)] = s['team'+str(i)].map(last[k])
    return snap


def features(s, h, b, snap):
    # An empty query on D-3 elicits the V2 lagged sums at end of D-4.
    q = s[['season','date','team1','team2','neutral']].copy()
    q['muid'] = 'query:'+s.game_id
    q['date'] -= pd.Timedelta(days=3)
    for i in (1,2):
        q[f't{i}_tm_asof'] = q.date-pd.Timedelta(days=1)
        for k in early.FEATURES:
            q[f't{i}_tm_{k}'] = snap[k+str(i)]
    x, valid = design(pd.concat([b,q],ignore_index=True))
    require(not valid.iloc[len(b):].any(),'query contributed to history')
    x = x.iloc[len(b):].reset_index(drop=True)
    x['no_vintage'] = 0.
    x['pre'] = ((snap.adjt1+snap.adjt2)*.5)*((snap.adjoe1+snap.adjoe2+snap.adjde1+snap.adjde2)/200)
    box = internal.cutoff(s,internal.daily_state(b),4).add_prefix('box_')
    box['box_h2_share_proxy'] = box.box_h2_share_proxy.fillna(.53)
    # Prior years are essential to Elo carry-over and the previous-year campus lookup.
    # Query rows supply no game results. Their dates are outside the Elo merge boundary.
    cal = pd.concat([h,b[HISTORY],s],ignore_index=True)
    extra = data.calendar_features(cal,4).iloc[-len(s):].reset_index(drop=True)
    return pd.concat([x,box,extra],axis=1), int((~valid.iloc[:len(b)]).sum())


def eligibility(row, p, seen, at):
    if not all(present(row[k]) for k in ('team1','team2','game_id','venue_city','venue_state')):
        return 'missing team, identity or venue'
    if row.team1==row.team2 or row.neutral not in (0,1) or row.game_type not in ('conf','nonconf','conf_tourney','postseason'):
        return 'invalid schedule context'
    tip = stamp(row.tip_utc)
    if not at<tip or tip.astimezone(EAST).date()!=row.date.date():
        return 'started or tip date mismatch'
    if pd.isna(p.rated1) or pd.isna(p.rated2):
        return 'missing embargoed rating'
    if row.team1 not in seen or row.team2 not in seen:
        return 'missing eligible box history'
    return ''


def build(folder, asof, *, simulation=False, timings=None):
    if type(simulation) is not bool:
        raise ValueError('simulation must be boolean')
    at, folder = stamp(asof), Path(folder)
    start = perf_counter()
    elapsed = {} if timings is None else timings
    base = dict(game_id='',team1='',team2='',tip_utc=None,simulation=simulation,
                status='abstain',reason='',asof=at.isoformat(),last_receipt=None,pre_model=None,
                model_sha256=MODEL_SHA,pre_model_sha256=PRE_SHA,model_version=VERSION,
                manifest_sha256=None,curve=None)
    states = []
    try:
        m = json.loads((folder/'manifest.json').read_bytes())
        require(m['schema']=='basketball-v4.1' and m['simulation'] is simulation,'wrong manifest or clock domain')
        require(set(m['files'])==set(FILES),'missing or unexpected file')
        ts = stamp(m['sealed_utc'])
        require(max(stamp(a['received_utc']) for a in m['files'].values())<=ts<=at,'late snapshot')
        base.update(manifest=m,manifest_sha256=digest(m),last_receipt=ts.isoformat())
        s = load_table(folder,m,'schedule',at)
        require(len(s)>0 and s.date.nunique()==1 and s.season.nunique()==1, 'expected a single slate date')
        year, day = int(s.season.iloc[0]), s.date.iloc[0]
        require(simulation or year>2026,'training overlap')
        require(s.game_id.map(present).all() and s.game_id.is_unique, 'missing or duplicate game_id')
        teams = pd.concat([s.team1,s.team2],ignore_index=True)
        require(not teams.dropna().duplicated().any(),'team listed twice')
        for game in s.itertuples():
            states.append(dict(base,season=year,game_id=game.game_id,
                               team1=game.team1 if present(game.team1) else '',
                               team2=game.team2 if present(game.team2) else '',
                               tip_utc=str(game.tip_utc),date=day.date().isoformat()))
        h,b,r = (load_table(folder,m,k,at) for k in ('history','boxes','ratings'))
        checkpoint = perf_counter()
        elapsed['read_verify_inputs_ms'] = 1000*(checkpoint-start)
        b = validate_history(h,b,r,m,year,day)
        model,pre = load_models()
        p = snapshots(s,r,4)
        seen = set(b.team1)|set(b.team2)
        keep = []
        for i,row in s.iterrows():
            try:
                reason = eligibility(row,p.loc[i],seen,at)
            except (ValueError,TypeError):
                reason = 'invalid schedule row or clock'
            states[i]['reason'] = reason
            if not reason:
                keep.append(i)
        if not keep:
            return [seal(a) for a in states]
        s,p = (v.loc[keep].reset_index(drop=True) for v in (s,p))
        elapsed['validate_and_select_ms'] = 1000*(perf_counter()-checkpoint)
        with threadpool_limits(limits=1):
            checkpoint = perf_counter()
            latest = snapshots(s,r,1)
            pred,fresh = [early.predict(pre,early.design(t)[pre['features']]) for t in (p,latest)]
            elapsed['independent_totals_ms'] = 1000*(perf_counter()-checkpoint)
            checkpoint = perf_counter()
            frame,invalid = features(s,h,b,p)
            elapsed['expanded_features_ms'] = 1000*(perf_counter()-checkpoint)
        require(simulation or invalid==0,'invalid D1 boxes')
        require(set(frame)-{'pre'}==set(model['features'])-set(curve.SLOPE),'feature mismatch')
        checkpoint = perf_counter()
        for i,k in enumerate(keep):
            if not (np.isfinite(frame.iloc[i]).all() and np.isfinite(pred[i]) and np.isfinite(fresh[i])):
                states[k]['reason']='nonfinite projection'
                continue
            basketball = frame.iloc[i].to_dict()
            row = s.iloc[i]
            states[k].update(status='ready',reason='',tip_utc=stamp(row.tip_utc).isoformat(),
                 neutral=int(row.neutral),venue_city=row.venue_city,venue_state=row.venue_state,
                 game_type=row.game_type,pre_model=float(pred[i]),pre_latest=float(fresh[i]),
                 pre_version=pre['label'],curve=curve.prepare(model,basketball,at),basketball=basketball,
                 cutoff=(day-pd.Timedelta(days=4)).date().isoformat(),boxes_used=len(b)-invalid,
                 boxes_rejected=invalid,ratings=[
                    dict(team=row['team'+str(j)],rated=str(p['rated'+str(j)][i].date()),
                         received_utc=p['received_utc'+str(j)][i].isoformat(),
                         latest_rated=str(latest['rated'+str(j)][i].date()),
                         latest_received_utc=latest['received_utc'+str(j)][i].isoformat())
                    for j in (1,2)])
        results = [seal(a) for a in states]
        elapsed['compile_and_seal_ms'] = 1000*(perf_counter()-checkpoint)
        elapsed['prepare_total_ms'] = 1000*(perf_counter()-start)
        return results
    except (OSError,ValueError,KeyError,TypeError,ImportError,OverflowError,AttributeError) as exc:
        reason = f'{type(exc).__name__} {exc}'
        return [seal(dict(state,status='abstain',reason=reason,pre_model=None,curve=None))
                for state in (states or [base])]
