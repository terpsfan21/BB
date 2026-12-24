"""Build a small offline development view from the archived panel. No outcome lookup in journals."""
from html import escape as e
from pathlib import Path
import json
import pandas as pd
from ..panel import probs,payout
from .journal import COHORTS,health,BASE

WORK=Path('work3')
END=pd.Timestamp('2026-12-21T22:48:01Z')
NAMES={'':'DraftKings','fd_':'FanDuel','mg_':'BetMGM','pin_':'Pinnacle'}
def n(x):
    return '—' if pd.isna(x) else f'{x:.2f}'
def label(h):
    return ('First' if h=='first' else f'{int(h)//60}h' if int(h)%60==0 else f'{h}m')
def when(t):
    return t.tz_convert('America/New_York').strftime('%b %d, %H:%M')
def inputs():
    p=pd.read_parquet(WORK/'scored.parquet')
    for c in ['decision','tip','obs_ts_utc']:
        if p[c].isna().any() or not p[c].between(pd.Timestamp('2026-12-09T00:00Z'),END if c!='tip' else pd.Timestamp('2026-12-23T02:00Z')).all():
            raise ValueError('development window only')
    if not (p.obs_ts_utc.le(p.decision)&p.decision.lt(p.tip)&p.valid&p.age_at_decision.between(0,180)).all():
        raise ValueError('invalid primary quote')
    lines=pd.read_csv('data/forward/lines.csv',usecols=['source','observed','espn_id','obs_ts_utc','provider','open_total'])
    lines=lines[(lines.observed=='pre_tip')&(lines.source=='espn')&lines.provider.isin(['Draft Kings','DraftKings'])].dropna()
    lines['posted']=pd.to_datetime(lines.obs_ts_utc,utc=True)
    lines=lines[lines.posted<=END].sort_values('posted')
    lines['espn_id']=lines.espn_id.astype(int)
    return pd.merge_asof(p.sort_values('decision'),lines[['espn_id','posted','open_total']],by='espn_id',left_on='decision',right_on='posted',direction='backward')
SPEED=['espn_id','opening','expected_move','p_up','p_flat','p_down','p_60','pre_model','asof','observed']
def load_speed():
    """Separate first-observation model. Restrict fields and reject ambiguous joins."""
    file=WORK/'speed'/'predictions.csv'
    if not file.exists():return {}
    d=pd.read_csv(file,usecols=SPEED)
    d['espn_id']=pd.to_numeric(d.espn_id,errors='raise').astype(int)
    for k in ('asof','observed'):
        d[k]=pd.to_datetime(d[k],format='mixed',utc=True)
    for k in ('opening','expected_move','p_up','p_flat','p_down','p_60','pre_model'):
        d[k]=pd.to_numeric(d[k],errors='coerce')
    if d.espn_id.duplicated().any() or not d.observed.between(pd.Timestamp('2026-12-09T00:00Z'),END).all():
        raise ValueError('ambiguous or out-of-window opening forecasts')
    for k in ('p_up','p_flat','p_down','p_60'):
        if not d[k].dropna().between(0,1).all():raise ValueError('invalid probability')
    return {r.espn_id:r for r in d.itertuples()}
def forecast(row,speed):
    z=speed.get(int(row.espn_id))
    eligible=(z is not None and z.observed<=row.decision and pd.notna(z.asof)
              and z.asof<z.observed and pd.notna(z.expected_move) and pd.notna(z.opening))
    if eligible:
        direction='Up' if z.expected_move>0 else ('Down' if z.expected_move<0 else 'Flat')
        pre='Before first observation' if z.asof<z.observed else 'At first observation'
        def pct(x):
            return '—' if pd.isna(x) else f'{x:.1%}'
        return f"""<div class="forecast"><small>OPENING FORECAST &nbsp; / &nbsp; FIRST OBSERVED DK TOTAL {z.opening:g} AT {when(z.observed)} ET</small>
         <p><strong>{direction} {z.expected_move:+.2f} pts &nbsp; · &nbsp; Forecast close {n(z.opening+z.expected_move)}</strong></p>
         <p>Up {pct(z.p_up)} &nbsp; · &nbsp; Flat {pct(z.p_flat)} &nbsp; · &nbsp; Down {pct(z.p_down)}
         &nbsp; / &nbsp; First observed change within 60 minutes {pct(z.p_60)}</p>
         <p>{pre} &nbsp; · &nbsp; Early basketball model {n(z.pre_model)} as of {when(z.asof)} ET</p></div>"""
    move=row.V3B-row.point
    out='No eligible movement fit' if pd.isna(move) else f'Expected change {move:+.2f} pts · Forecast close {n(row.V3B)}'
    return f"""<div class="forecast"><small>V3B REMAINING MOVE &nbsp; / &nbsp; OPENING PROBABILITIES UNAVAILABLE HERE</small>
       <p><strong>{out}</strong></p><p>Estimated from the current DK total. Basketball model as of {when(row['asof']) if pd.notna(row['asof']) else '—'} ET.</p></div>"""
def view(row,speed):
    same=(row.decision-row.obs_ts_utc).total_seconds()
    offers=[]
    for k,b in NAMES.items():
        v=[row[k+c] for c in ('point','price1','price2','age','fair')]
        if any(pd.isna(x) for x in v) or not 0<=same+v[3]<=180: continue
        offers.append((b,*v))
    bets=[];table=''
    for b,t,o,u,age,m in offers:
        peers=[z[-1] for z in offers if z[0]!=b]
        vals=['—']*3
        if len(peers)>=2:
            fair=sum(peers)/len(peers)
            a,c=probs(fair,t,17.)
            vals=[n(fair),f'{a:.1%} / {c:.1%}',f'{1-a-c:.1%}' if t%1==0 else '0%']
            for side,price,prob,other in [('Over',o,a,c),('Under',u,c,a)]:
                bets.append((prob*payout(price)-other,b,side,t,price))
        table+=f'<tr><th>{b}</th><td>{t:g}</td><td>{o:+g} / {u:+g}</td><td>{age+same:.0f}s</td>'+''.join(f'<td>{v}</td>' for v in vals)+'</tr>'
    for b in NAMES.values():
        if not any(z[0]==b for z in offers):table+=f'<tr><th>{b}</th><td colspan="6">Missing or filtered at this poll</td></tr>'
    note='Insufficient peers'
    if bets:
        ev,book,side,k,price=max(bets)
        note=f'{book} · {side} {k:g} at {price:+g} &nbsp; / &nbsp; EV {ev:+.2%}'
    reason='No policy cleared for execution'
    if len(offers)<4:reason='Incomplete four-book snapshot'
    elif max(bets)[0]<=.02:reason='No peer estimate exceeds +2% EV'
    models=[('V1 · DK + signal',row.V1),('V2 · revised replay',row.V2_replay),('V3A · latest',row.V3A),('V3B · DK close',row.V3B),('V3C · score*',row.V3C),('V3D · ex-DK',row.V3D),('V3E · stack*',row.V3E)]
    blocks=''.join(f'<div><small>{label}</small><b>{n(z)}</b></div>' for label,z in models)
    return f"""<header><div><small>TIP {when(row.tip)} ET &nbsp; / &nbsp; ESPN {int(row.espn_id)}</small>
      <h2>{e(row.team1_away)} <span>vs</span> {e(row.team2_home)}</h2>
      Decision {when(row.decision)} ET &nbsp; · &nbsp; {label(row.horizon)} &nbsp; · &nbsp; {len(offers)}/4 fresh &nbsp; · &nbsp; {e(row.status)} identity</div>
      <div class="pass">PASS <br><small>{reason}</small></div></header>
      <p>ESPN reported DK open <strong>{n(row.open_total)}</strong> &nbsp; / &nbsp; First eligible DK observation <strong>{n(row.start)}</strong> &nbsp; / &nbsp; V3A σ <strong>{n(row.sigma)} pts</strong></p>
      {forecast(row,speed)}
      <div class="models">{blocks}</div>
      <div class="scroll"><table><thead><tr><th>Book</th><th>Total</th><th>Over / under</th><th>Age</th><th>Peer fair</th><th>P(over / under)</th><th>Push</th></tr></thead>
      <tbody>{table}</tbody></table></div>
      <p class="band">Highest modeled return among displayed offers &nbsp; <strong>{note}</strong></p>
      <p>Quote times measure provider delivery age at decision. Suspension and fill status remain unverified. The highest estimate uses an independent consensus for each target. It can still have negative expected value.</p>"""
def render():
    p=inputs()
    speed=load_speed()
    o=pd.read_csv(WORK/'opportunities.csv',dtype={'horizon':str})
    h=json.loads((WORK/'health.json').read_text())
    controls=[];cards=[];rules=[]
    # Deterministic chronological sample, no performance filtering
    for key in ['first','60']+[x for x in o.horizon if x not in ('first','60')]:
        d=p[p.horizon==key].sort_values(['decision','espn_id'])
        if d.empty:continue
        if key=='first' and speed:
            ok=d.apply(lambda r:'OPENING FORECAST' in forecast(r,speed),axis=1)
            if ok.any():d=d[ok]
        for j in ([-1,len(d)//2,0] if key in ('first','60') else [-1]):
            row=d.iloc[j]
            i=len(controls)
            controls.append(f'<input type="radio" name="event" id="e{i}" '+('checked' if i==0 else '')+f'><label for="e{i}">{label(key)} · {when(row.tip)[4:6]} Dec · {e(row.team1_away)}</label>')
            cards.append(f'<section id="v{i}">{view(row,speed)}</section>')
            rules.append(f'#e{i}:checked ~ #v{i} {{display:block}}')
    cov=''
    for r in o.itertuples():
        s=p[p.horizon==r.horizon]
        if r.good_dk!=len(s):raise ValueError('counts inconsistent')
        paired=s.dropna(subset=['V3B','close'])
        pct=r.good_dk/r.scheduled_in_window if r.scheduled_in_window else 0
        cov+=f'<tr><th>{label(r.horizon)}</th><td>{len(s)} / {r.scheduled_in_window}</td><td><meter min="0" max="1" value="{pct}"></meter> {pct:.1%}</td><td>{s.peers.eq(3).sum()}</td><td>{len(paired)}</td><td>{n((paired.point-paired.close).abs().mean())}</td><td>{n((paired.V3B-paired.close).abs().mean())}</td></tr>'
    journals=''
    for key in COHORTS:
        stats=health(key)
        journals+=f'<p><strong>{key.upper()}</strong> · {stats["status"]} · {stats["records"]} events · {stats["quotes"]} valid offers · {stats["forecasts"]} forecasts · Last receipt {e(stats.get("last") or "—")}</p>'
    template=Path(__file__).with_name('layout.html').read_text()
    for key,value in {'rules':''.join(rules),'controls':''.join(controls),'cards':''.join(cards),'coverage':cov,'journals':journals,
                       'panel':f'{p.espn_id.nunique()} games · {len(p):,} decision rows · {h["unique_slots"]:,} / {h["expected"]:,} poll slots with heartbeats'}.items():
        template=template.replace('@@'+key+'@@',value)
    BASE.mkdir(exist_ok=True,parents=True)
    (BASE/'CBB-V3-Desk.html').write_text(template,encoding='utf-8')
if __name__=='__main__': render()
