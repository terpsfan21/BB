"""Rebuild team performance from completed D1 games only.

Historical dates act as end-of-day result proxies. Do not use these features on
a live record unless its box receipt also precedes the decision.
"""
import numpy as np
import pandas as pd
from research_v2.features import rates

BLOCKS = dict(
    efficiency=['off','def','eff_gap','sos_off','sos_def','interaction','pace','pace_gap','environment','early'],
    defense=['def_three','def_ftr','def_to','def_block','def_efg'],
    shooting=['att3','three','two','free','efg'],
    rebounding=['orb','allow_orb'],
    form=['ewm_eff','ewm_pace'],
    stability=['three_variance','recent_three','three_volume_sd'],
    foul_proxy=['close_ft','foul_rate','overtime'])
HALF = ['h2_share_proxy']


def daily_state(g):
    _, _, _, valid = rates(g)
    a = []
    for i in [1,2]:
        cols = 'pts fga fgm tpm tpa fta ftm oreb dreb to pf blk'.split()
        b = g[[f't{i}_{k}' for k in cols]].astype(float)
        b.columns=cols
        a.append(b)
    possessions = sum(u.fga + .475*u.fta - u.oreb + u.to for u in a)/2
    tempo = possessions*40/(40+5*g.overtimes)
    h2_good = (g.overtimes.eq(0) & (g.h1_total+g.h2_total==g.total)
               & g.h1_total.gt(0) & g.h2_total.gt(0))
    bars = []
    for i in [0,1]:
        u,v = a[i],a[1-i]
        bar = pd.DataFrame(dict(season=g.season, date=g.date, team=g[f'team{i+1}'],
            n=1., points=u.pts, allowed=v.pts, possessions=possessions, pace=tempo,
            tpm=u.tpm,tpa=u.tpa,fgm=u.fgm,fga=u.fga,ftm=u.ftm,fta=u.fta,oreb=u.oreb,
            opp_dreb=v.dreb,opp_oreb=v.oreb,dreb=u.dreb,opp_tpm=v.tpm,opp_tpa=v.tpa,
            opp_fta=v.fta,opp_fga=v.fga,opp_fgm=v.fgm,opp_to=v.to,blk=u.blk,pf=u.pf,
            three_pct=u.tpm/u.tpa.clip(lower=1), volume=u.tpa/u.fga,
            off_eff=u.pts/possessions, total_eff=(u.pts+v.pts)/possessions,
            near_ft=((u.fta+v.fta)/possessions).where((u.pts-v.pts).abs()<=6,0),
            ot=g.overtimes.gt(0).astype(float), h2=g.h2_total.where(h2_good,0),
            hsum=g.total.where(h2_good,0), hn=h2_good.astype(float)))
        bar['three_sq']=bar.three_pct**2
        bar['volume_sq']=bar.volume**2
        bar.loc[~valid,bar.columns[3:]]=0.
        bars.append(bar)
    long = pd.concat(bars,ignore_index=True)
    # Each previous opponent's shrunk offensive and defensive rating at that meeting.
    keys = ['season','team','date']
    prev = long.groupby(keys)[['n','points','allowed','possessions']].sum()
    prev = prev.groupby(level=[0,1]).cumsum() - prev
    prev = long[keys].join(prev,on=keys,validate='many_to_one')
    other = np.r_[np.arange(len(g),len(long)),np.arange(len(g))]
    long['sos_off'] = ((prev.points+355)/(prev.possessions+345)).to_numpy()[other]*long.n
    long['sos_def'] = ((prev.allowed+355)/(prev.possessions+345)).to_numpy()[other]*long.n
    sums = long.groupby(keys).sum()
    subset = ['total_eff','pace','three_pct']
    recent = sums[subset].div(sums.n.replace(0,np.nan),axis=0)
    recent = recent.groupby(level=[0,1]).ewm(halflife=3,adjust=True,ignore_na=True).mean()
    recent.index = recent.index.droplevel([0,1])
    team = sums.groupby(level=[0,1]).cumsum().join(recent.add_prefix('ewm_')).reset_index()
    league = sums.groupby(level=[0,2])[['points','n']].sum().groupby(level=0).cumsum().reset_index()
    return team, league


def cutoff(g,states,lag):
    if lag<1:
        raise ValueError('lag must exclude all games on the target date')
    team,league = states
    def join(panel,side=None):
        by = ['season']
        queries = g[['season']].copy()
        queries['idx'] = g.index
        if side:
            queries['team'] = g[f'team{side}']
            by.append('team')
        queries['cut'] = (g.date-pd.Timedelta(days=lag)).astype(panel.date.dtype)
        df = pd.merge_asof(queries.sort_values('cut'),panel.sort_values('date'),
                    by=by,left_on='cut',right_on='date',direction='backward')
        assert not (df.date>df.cut).any()
        return df.set_index('idx').sort_index().drop(columns=['date','cut']+by)

    league_prior = join(league).fillna(0)
    scoring = (league_prior.points+35500)/(league_prior.n+500)
    f = []
    for side in [1,2]:
        v = join(team,side)
        recent = v.filter(regex='^ewm_').fillna({'ewm_total_eff':2.06,'ewm_pace':69,'ewm_three_pct':.34})
        v = v.fillna(0)
        n = v.n + 5
        three = (v.tpm+35)/(v.tpa+105)
        off=(v.points+355)/(v.possessions+345)
        defense=(v.allowed+355)/(v.possessions+345)
        f.append(pd.DataFrame({
            'off':off, 'def':defense, 'sos_off':(v.sos_off+5.15)/n,
            'sos_def':(v.sos_def+5.15)/n, 'pace':(v.pace+345)/n,
            'def_three':(v.opp_tpm+35)/(v.opp_tpa+105),'def_ftr':(v.opp_fta+100)/(v.opp_fga+290),
            'def_to':(v.opp_to+65)/(v.possessions+345),'def_block':(v.blk+15)/(v.opp_fga+290),
            'def_efg':(v.opp_fgm+.5*v.opp_tpm+142.5)/(v.opp_fga+290),
            'att3':(v.tpa+105)/(v.fga+290),'three':three,
            'two':(v.fgm-v.tpm+90)/(v.fga-v.tpa+185),'free':(v.ftm+70)/(v.fta+100),
            'efg':(v.fgm+.5*v.tpm+142.5)/(v.fga+290),
            'orb':(v.oreb+50)/(v.oreb+v.opp_dreb+175),
            'allow_orb':(v.opp_oreb+50)/(v.opp_oreb+v.dreb+175),
            'ewm_eff':recent.ewm_total_eff-(off+defense),
            'ewm_pace':recent.ewm_pace-(v.pace+345)/n,
            'three_variance':(v.three_sq+5*(.34**2+.011))/n-((v.three_pct+1.7)/n)**2,
            'recent_three':recent.ewm_three_pct-three,
            'three_volume_sd':np.sqrt(((v.volume_sq+5*(.36**2+.006))/n-((v.volume+1.8)/n)**2).clip(0)),
            'close_ft':(v.near_ft+.8)/n,'foul_rate':(v.pf+90)/(v.possessions+345),
            'overtime':(v.ot+.3)/n,'gp':v.n,'h2_share_proxy':(v.h2+300)/(v.hsum+568),'hn':v.hn}))
    a,b=f
    x = (a+b).drop(columns=['gp','hn'])
    x['eff_gap'] = (a.off-a['def']-b.off+b['def']).abs()
    x['interaction'] = (a.off-1.03)*(b['def']-1.03)+(b.off-1.03)*(a['def']-1.03)
    x['pace_gap'] = (a.pace-b.pace).abs()
    x['environment'] = scoring
    x['early'] = np.exp(-np.minimum(a.gp,b.gp)/6)
    x['neutral'] = g.neutral.astype(float)
    x.loc[np.minimum(a.hn,b.hn)<3,'h2_share_proxy'] = np.nan
    return x
