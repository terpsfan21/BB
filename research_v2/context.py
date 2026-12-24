"""Exploratory covariates. All updates lagged by game date. No sportsbook input here."""
from collections import defaultdict
from zoneinfo import ZoneInfo
import datetime as dt
import numpy as np
import pandas as pd
from .features import prior_sums


def travel(g):
    """Campus proxy = most common previous-season home venue, never today's realized venue."""
    import geonamescache
    cities = geonamescache.GeonamesCache(min_city_population=1000).get_cities()
    loc = {}
    for c in cities.values():
        if c["countrycode"]=="US":
            k = (c["name"].lower(), c["admin1code"])
            if k not in loc or loc[k]["population"] < c["population"]:
                loc[k] = c
    v = g.loc[g.neutral.eq(0)].dropna(subset=["venue_city","venue_state"])
    top = v.groupby(["season","team2","venue_city","venue_state"]).size().sort_values(ascending=False)
    homes = {}
    for (season,team,city,state), count in top.items():
        c = loc.get((city.lower(),state))
        if c and count>=3 and (season+1,team) not in homes:
            # Standard-time offsets, ignoring DST, campus moves and actual departure city.
            hrs = dt.datetime(2020,1,1,tzinfo=ZoneInfo(c["timezone"])).utcoffset().total_seconds()/3600
            homes[season+1,team] = (np.radians(c["latitude"]),np.radians(c["longitude"]),hrs)
    default = (np.nan,)*3
    def coords(col):
        return np.array([homes.get(k,default) for k in zip(g.season,col)]).T
    a,b,t = coords(g.team1)
    c,d,u = coords(g.team2)
    h = np.sin((a-c)/2)**2 + np.cos(a)*np.cos(c)*np.sin((b-d)/2)**2
    known = g.neutral.eq(0) & np.isfinite(h)
    return pd.DataFrame({"campus_km":np.where(known,12742*np.arcsin(np.sqrt(h)),0.),
                         "tz":np.where(known,np.abs(t-u),0.), "known_trip":known.astype(float)})


def elo(g):
    """Partial carry across years. No updates within date."""
    current = defaultdict(float)
    out = np.zeros((len(g), 2))
    last = None
    for (season,_), games in g.groupby(["season","date"],sort=True):
        if season != last:
            for key in current:
                current[key] *= .5
            last=season
        delta=defaultdict(float)
        for r in games.itertuples():
            a,b = current[r.team1], current[r.team2]
            out[r.Index] = [a+b,abs(a-b)]
            pred=1/(1+10**((b-a-65*(1-r.neutral))/400))
            step=25*(int(r.t1_pts>r.t2_pts)-pred)
            delta[r.team1]+=step
            delta[r.team2]-=step
        for team,z in delta.items():
            current[team]+=z
    return pd.DataFrame(out,columns=["elo_sum","elo_gap"])


def extra(g):
    # Prior opponent strength, rest, congestion, form and OT. Lagged point totals include OT.
    both=[]
    for i,j in [(1,2),(2,1)]:
        t=g[["date","season","total"]].copy()
        t["team"]=g[f"team{i}"]
        t["opponent"]=g[f"t{j}_tm_adjoe"]-g[f"t{j}_tm_adjde"]
        t["margin"]=g[f"t{i}_pts"]-g[f"t{j}_pts"]
        t["ot"]=g.overtimes.gt(0).astype(float)
        t["home"]=np.where(g.neutral==1,0,1 if i==2 else -1)
        t["efg"]=(g[f"t{i}_fgm"]+.5*g[f"t{i}_tpm"])/g[f"t{i}_fga"].clip(lower=1)
        t["shoot"]=(g[f"t{i}_tpm"]+2)/(g[f"t{i}_tpa"]+6)
        t["foulproxy"]=((t.margin.abs()<=8)*(g.t1_fta+g.t2_fta)).clip(upper=70)
        t["one"]=1.
        both.append(t)
    z=pd.concat(both,ignore_index=True)
    ids=["season","team"]
    daily=z.groupby(ids+["date"],as_index=False).total.mean().sort_values(ids+["date"])
    grp=daily.groupby(ids)
    daily["rest"]=grp.date.diff().dt.days.clip(upper=12).fillna(7)
    daily["busy"]=(daily.date-grp.date.shift(3)).dt.days.le(7).astype(float)
    daily["form"]=grp.total.transform(lambda a:a.shift().ewm(halflife=3,adjust=True).mean())
    f=z[ids+["date"]].merge(daily.drop(columns="total"),how="left",on=ids+["date"],validate="m:1").drop(columns=ids+["date"])
    z["shoot2"]=z.shoot**2
    lag=prior_sums(z,["one","margin","opponent","ot","total","efg","shoot","shoot2","foulproxy"],ids)
    f["form"]=(f.form-lag.total/lag.one.clip(lower=1)).fillna(0.)
    f["sos"]=lag.opponent/(lag.one+5)
    f["momentum"]=lag.margin/(lag.one+5)
    f["overtime"]=(lag.ot+.4)/(lag.one+8)
    f["efg"]=(lag.efg+2.5)/(lag.one+5)
    f["variance"]=(lag.shoot2+.68)/(lag.one+5)-((lag.shoot+1.7)/(lag.one+5))**2
    f["ft_close"]=(lag.foulproxy+70)/(lag.one+5)
    a,b=f.iloc[:len(g)].copy(),f.iloc[len(g):].reset_index(drop=True)
    x=a+b
    x["rest_gap"]=(a.rest-b.rest).abs()
    x["home_strength"]=(1-g.neutral)*(b.momentum-a.momentum)
    x["conf"]=g.game_type.eq("conf").astype(float)
    x["tourney"]=g.game_type.isin(["postseason","conf_tourney"]).astype(float)
    return pd.concat([x,elo(g),travel(g)],axis=1)

