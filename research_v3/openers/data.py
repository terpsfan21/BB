"""Build early vintages and segregate explicit same-book closes from source proxies."""
from pathlib import Path
from collections import defaultdict
import pandas as pd
import numpy as np
from research_v2.features import design, KEY, BOX
from research_v2.context import travel
from research_v2.forward import valid_quote
from research_v3.basket import internal,early
F=Path('data/processed')
I=Path('work3/identity')
O=Path('work3/openers')
O.mkdir(exist_ok=True,parents=True)
def raw():
    g=pd.read_parquet(F/'games.parquet')
    p=pd.read_parquet(F/'p2_games.parquet')
    g=g[g.season.between(2016,2026)].merge(p[KEY+['open_total','h1_total','h2_total','venue_city','venue_state']],on=KEY,how='left',validate='1:1')
    assert g.date.notna().all() and not g.duplicated(KEY).any()
    return g

def rating_features(g,lag):
    # Insert a zero-weight query record on D-lag+1. V2's daily reducer
    # excludes everything on that date. Queries never update the sums.
    snap=early.snapshots(g,lag)
    u=g.copy()
    u['muid']='query:'+u.muid
    u['overtimes']=np.nan
    u['date']=u.date-pd.Timedelta(days=lag-1)
    for i in (1,2):
        u[f't{i}_tm_asof']=u.date-pd.Timedelta(days=1)
        for k,v in [('adjt',69.),('adjoe',103.),('adjde',103.)]:
            u[f't{i}_tm_{k}']=snap[k+str(i)].fillna(v)
    x,ok=design(pd.concat([g,u],ignore_index=True))
    assert not ok.iloc[len(g):].any()
    x=x.iloc[len(g):].reset_index(drop=True)
    x['no_vintage']=snap[['age1','age2']].isna().sum(axis=1)
    x['pre']=((snap.adjt1+snap.adjt2).fillna(138)*.5)*((snap.adjoe1+snap.adjoe2+snap.adjde1+snap.adjde2).fillna(412)/200)
    return x

def calendar_features(g,lag):
    # No within-day updates. All ratings and schedules use observed history through D-lag.
    rec=[]
    rating=defaultdict(float)
    for year,s in g.groupby('season'):
        for team in rating:rating[team]*=.5
        for day,d in s.groupby('date'):
            update=defaultdict(float)
            for r in d.itertuples():
                a,b=rating[r.team1],rating[r.team2]
                step=25*(float(r.t1_pts>r.t2_pts)-1/(1+10**((b-a-65*(1-r.neutral))/400)))
                update[r.team1]+=step
                update[r.team2]-=step
            for k,u in update.items():
                rating[k]+=u
                rec.append((year,day,k,rating[k]))
    z=pd.DataFrame(rec,columns=['season','date','team','elo']).sort_values('date')
    z['third']=z.groupby(['team','season']).date.shift(2)
    a=[]
    for i in (1,2):
        req=pd.DataFrame(dict(idx=g.index,season=g.season,team=g['team'+str(i)],cut=g.date-pd.Timedelta(days=lag)))
        t=pd.merge_asof(req.sort_values('cut'),z,left_on='cut',right_on='date',by=['season','team']).set_index('idx').sort_index()
        days=(g.date-t.date).dt.days
        a.append(pd.DataFrame(dict(rest=days.clip(upper=12).fillna(7),busy=(g.date-t.third).dt.days.le(7).astype(float),elo=t.elo.fillna(0))))
    extra=a[0]+a[1]
    extra['rest_gap']=(a[0].rest-a[1].rest).abs()
    extra['elo_gap']=(a[0].elo-a[1].elo).abs()
    extra['home_strength']=(1-g.neutral)*(a[1].elo-a[0].elo)
    extra['conf']=g.game_type.eq('conf').astype(float)
    extra['tourney']=g.game_type.isin(['postseason','conf_tourney']).astype(float)
    return pd.concat([extra,travel(g)],axis=1)

def build():
    g=raw()
    x=rating_features(g,4)
    st=internal.daily_state(g)
    box=internal.cutoff(g,st,4).add_prefix('box_')
    box['box_h2_share_proxy']=box.box_h2_share_proxy.fillna(.53)
    extra=pd.concat([box,calendar_features(g,4)],axis=1)
    for key,z in [('x',x),('extra',extra),('x7',rating_features(g,7))]:
        assert z.index.equals(g.index) and np.isfinite(z).all().all()
        z.to_parquet(O/(key+'.parquet'))
    g['rowid']=g.index
    base=g[KEY+['date','rowid','total','team1','team2','espn_id']]
    old=g[g.season.le(2021)&g.open_total.between(80,250)&g.close_total.between(80,250)]
    hist=old[KEY+['open_total','close_total']].assign(book='mixed',source='mixed').merge(base,on=KEY,validate='1:1')
    odds=pd.read_parquet(F/'odds_books.parquet')
    odds=odds[odds.book.isin(['DraftKings','ESPN BET'])&odds.season.between(2024,2026)].copy()
    odds=odds.rename(columns={'total':'close_total'})
    s=base.dropna(subset=['espn_id']).merge(odds,on=['season','espn_id'],validate='1:m')
    s['valid_open']=valid_quote(s.open_total,s.open_over,s.open_under)
    s['valid_label']=s.close_total.between(80,250)
    s['source']=np.where(s.is_close_field,'explicit','last_only')
    c=pd.read_parquet(I/'lines.parquet')
    c=c[c.verified_identity & c.both].copy()
    c['book']=c.book.replace({'Draft Kings':'DraftKings'})
    c=c.rename(columns={'reported_open':'open_total','reported_total':'close_total'})[KEY+['book','open_total','close_total']].merge(base,on=KEY,validate='m:1')
    c['source']='independent_schedule'
    cc=c.merge(s[s.source.eq('explicit')],on=KEY+['book'],validate='1:1')
    cc['equal_open']=cc.open_total_x.eq(cc.open_total_y)
    cc['equal_close']=cc.close_total_x.eq(cc.close_total_y)
    cc['both_equal']=cc.equal_open & cc.equal_close
    cc.groupby(['season','book']).agg(n=('muid','size'),same_open=('equal_open','sum'),same_close=('equal_close','sum'),both=('both_equal','sum')).to_csv(O/'source_check.csv')
    s.groupby(['season','book','source']).agg(rows=('muid','size'),open_valid=('valid_open','sum'),label=('valid_label','sum')).to_csv(O/'coverage.csv')
    s=s[s.valid_open & s.valid_label].copy()
    allrows=pd.concat([hist,s,c],ignore_index=True).sort_values(['season','date','muid','book']).reset_index(drop=True)
    allrows['move_actual']=allrows.close_total-allrows.open_total
    allrows.to_parquet(O/'sample.parquet',index=False)
    print(allrows.groupby(['season','source']).size(),flush=True)
if __name__=='__main__':build()
