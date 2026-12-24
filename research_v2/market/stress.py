"""Historical posted prices, execution stress, and deterministic paper risk scenarios.

Run at repo root with python -m research_v2.market.stress --help.
No network, wagers, production actions, or reads from a future holdout.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit, logit, ndtr, ndtri
from scipy.stats import t as student

from ..estimator import (fit_grid, apply_head, movement_design, calibrate, probability, GRID)
from ..features import design, unique, KEY
from ..forward import valid_quote, quotes

END = pd.Timestamp("2026-12-23")
K = ["season","espn_id"]
BOOKS = ["DraftKings","ESPN BET"]
SEED = 241226


def payouts(prices):
    a = np.asarray(prices, dtype=float)
    return np.where(a >= 100, a / 100., np.where(a <= -100, -100 / a, np.nan))


def losses(price, cents):
    """Add cents of juice at −110; continuous through evens."""
    price = np.asarray(price, dtype=float)
    wider = price - cents
    return np.where((price >= 100) & (wider < 100), wider - 200, wider)


def grade(side, final, line, prices):
    outcome = np.sign((np.asarray(final)-np.asarray(line))*side)
    return np.where(outcome>0,payouts(prices),outcome)


def check_frame(d):
    unique(d, K)
    if (d.date > END).any() or d.date.isna().any():
        raise ValueError("Data beyond registered audit or date missing")
    if not np.isfinite(d.total).all():
        raise ValueError("Missing outcome")


def history(a, processed):
    # Re-score each opening number without using any same-season target in the fit.
    g = pd.read_parquet(processed/"games.parquet")
    g = g[g.season.between(2016,2026)].reset_index(drop=True)
    unique(a)
    if not a[KEY].equals(g[KEY]):
        raise ValueError("Historical keys differ; rerun research baseline")
    for col in ("total","close_total"):
        if not np.allclose(a[col], g[col], equal_nan=True):
            raise ValueError("Historical targets do not match")
    x,_ = design(g)
    book = pd.read_parquet(processed/"odds_books.parquet")
    book = book[book.book.isin(BOOKS) & book.season.between(2024,2026)].copy()
    unique(book, K+["book"])
    hist = a[a.v1.notna() & a.espn_id.notna() & a.season.between(2024,2026)].copy()
    check_frame(hist)
    hist["rowid"] = hist.index
    hist = hist.rename(columns={"open_total":"median_open","close_total":"median_close"})
    hist = hist.merge(book.rename(columns={"total":"close_total","over_odds":"close_over",
                      "under_odds":"close_under"}),on=K,validate="1:m")
    hist = hist[hist.open_total.between(80,250)].reset_index(drop=True)
    z = movement_design(x,a.open_total)
    y = a.close_total-a.open_total
    cumulative=np.zeros(len(GRID))
    for yr in range(2017,2027):
        past = (a.season<yr)&y.notna()
        test = (a.season==yr)&y.notna()
        fits = fit_grid(z[past],y[past])
        best = int(cumulative.argmin()) if cumulative.sum() else GRID.index(.2)
        if test.any():
            for i,fit in enumerate(fits):
                pr = apply_head(fit,z[test])
                if i==best and not np.allclose(pr,a.loc[test,"move"],atol=1e-7):
                    raise ValueError("Reference movement disagreement")
                cumulative[i]+=np.square(y[test].to_numpy()-pr).sum()
        if yr<2024:
            continue
        cal = calibrate(a.loc[past,"open_mean"],(a.total-a.open_total)[past])
        ids = hist.season==yr
        sl = hist[ids]
        bs = movement_design(x.iloc[sl.rowid].set_axis(sl.index),sl.open_total)
        move = apply_head(fits[best],bs)
        hist.loc[ids,"p"] = probability(cal,sl.close_mean + move)
        hist.loc[ids,"movement_pred"] = move
        if not np.allclose(probability(cal,sl.open_mean),sl.open_p,equal_nan=True):
            raise ValueError("Reference probability disagreement")
    # Non-close-field quotes can still contribute at open, never as verified closes.
    hist.loc[~hist.is_close_field,["close_total","close_over","close_under"]] = np.nan
    return hist


def quote_mask(d, kind="normal"):
    ok = valid_quote(d.line,d.over,d.under)
    margin = 1/(1+payouts(d.over))+1/(1+payouts(d.under))-1
    ok &= (margin >= -1e-9)&(margin<=.12)
    if kind=="normal":
        ok &= d.over.between(-120,-100)&d.under.between(-120,-100)
    elif kind=="symmetric":
        ok &= (d.over==-110)&(d.under==-110)
    elif kind!="broad":
        raise ValueError(kind)
    return ok


def quote(d, stage):
    e=d.copy()
    e["line"] = e["entry" if stage=="entry" else stage+"_total"]
    e["over"],e["under"] = e[stage+"_over"],e[stage+"_under"]
    return e


def select(d, rule, gate="normal", held=None):
    """Pick once per event. Edge conditional on no push, equal side hurdle 1 percentage point."""
    check_frame(d)
    q=d.loc[quote_mask(d,gate)].copy()
    if held is not None:
        q["pick"] = q.espn_id.map(held)
    elif rule=="v1":
        q["pick"] = np.sign(q.v1).where(q.v1.abs()>=1.5)
    elif rule=="v2":
        eo=q.p-1/(1+payouts(q.over))
        eu=1-q.p-1/(1+payouts(q.under))
        q["pick"] = np.select([(eo>=.01)&(eo>eu),(eu>=.01)&(eu>eo)],[1.,-1.],np.nan)
    else:
        raise ValueError(rule)
    e = q.dropna(subset=["pick"]).copy()
    e["price"] = np.where(e.pick==1,e.over,e.under)
    if rule=="v2":
        e["chosen"] = np.where(e.pick==1,e.p,1-e.p)
    e["clv"] = e.pick*(e.close_total-e.line)
    # Approximation using a pre-set 17 point final-total SD; signed close probability
    # shifted to entry line. Calibrate by no-vig close. No push mass assumed here.
    co = 1/(1+payouts(e.close_over))
    cu = 1/(1+payouts(e.close_under))
    prob = np.where(e.pick==1,co,cu)/(co+cu)
    e["clv_adj"] = ndtr(ndtri(prob)+e.clv/17)*(1+payouts(e.price))-1
    e["gain"] = grade(e.pick,e.total,e.line,e.price)
    return e


def bootstrap(e, col="gain", weekly=False):
    """Cluster ratio percentile CI, resample whole active dates or calendar weeks within season."""
    d=e[e[col].notna()]
    key=d.date.dt.to_period("W-SUN") if weekly else d.date
    days=d.groupby(["season",key])[col].agg(["size","sum"])
    if len(days)<8:
        return [len(days),np.nan,np.nan]
    rng = np.random.default_rng(SEED)
    val=np.zeros((3000,2))
    for _,group in days.groupby(level=0):
        v=group.to_numpy(float)
        idx=rng.integers(len(v),size=(len(val),len(v)))
        val+=v[idx].sum(axis=1)
    return [len(days),*np.quantile(val[:,1]/val[:,0],[.025,.975])]


def report(e, tag, n, intervals=True):
    agg=dict(case=tag,opportunities=n,bets=len(e),wins=int((e.gain>0).sum()),
             losses=int((e.gain<0).sum()),pushes=int((e.gain==0).sum()),
             units=e.gain.sum(),roi=e.gain.mean(),clv_n=e.clv.count(),
             clv_points=e.clv.mean(),adj_n=e.clv_adj.count(),adj_clv_roi=e.clv_adj.mean())
    if len(e):
        daily=e.groupby("date").gain.sum()
        path=np.r_[0,daily.cumsum()]
        agg.update(win_rate=agg["wins"]/max(1,agg["wins"]+agg["losses"]),
                   dd_units=np.max(np.maximum.accumulate(path)-path),
                   daily_sharpe=daily.mean()/daily.std() if len(daily)>1 and daily.std()>0 else np.nan)
    if intervals:
        agg["days"],agg["day_lo"],agg["day_hi"]=bootstrap(e)
        agg["weeks"],agg["week_lo"],agg["week_hi"]=bootstrap(e,weekly=True)
        _,agg["clv_lo"],agg["clv_hi"]=bootstrap(e,col="clv",weekly=True)
        _,agg["adj_lo"],agg["adj_hi"]=bootstrap(e,col="clv_adj",weekly=True)
    return agg


def paired(first, second, d, label):
    """Differential of per-opportunity profits, zero when a model passes."""
    base=d[K+["date"]].set_index(K)
    base["v1"]=first.set_index(K).gain
    base["v2"]=second.set_index(K).gain
    base=base.fillna(0).reset_index()
    base["gain"]=base.v2-base.v1
    n,lo,hi=bootstrap(base,weekly=True)
    diff=base.gain.mean()
    shocks=(base.gain-diff).groupby([base.season,base.date.dt.to_period("W-SUN")]).sum()
    if n>=8 and (shocks**2).sum()>0:
        se=np.sqrt(n/(n-1)*(shocks**2).sum())/len(base)
        p=2*student.sf(abs(diff/se),n-1)
    else:
        p=np.nan
    return dict(case=label,opportunities=len(base),weeks=n,week_p=p,v1_units=base.v1.sum(),
                v2_units=base.v2.sum(),delta_per_opportunity=base.gain.mean(),week_lo=lo,week_hi=hi)


def stress(d, label):
    out=[]
    for delta,cents in [(0,0),(0,5),(.5,0),(1,0),(1,5),(2,5)]:
        e=d.copy()
        e["gain"]=grade(e.pick,e.total,e.line+e.pick*delta,losses(e.price,cents))
        m=report(e,label,len(e),intervals=False)
        out.append(dict(case=label,adverse_points=delta,extra_juice_cents=cents,
                        bets=len(e),units=m["units"],roi=m["roi"],dd_units=m.get("dd_units")))
    return out


def bankroll(d, label, use_kelly):
    """Order archived quotes deterministically by event ID; replay chronologically when stamped."""
    out=[]
    order=["date"]+(["observed_at"] if "observed_at" in d else [])+["espn_id"]
    d=d.sort_values(order)
    for cost in [False,True]:
        gain=grade(d.pick,d.total,d.line+(d.pick if cost else 0),
                   losses(d.price,5 if cost else 0))
        for how in (["flat","eighth","eighth_halved","eighth_brake"] if use_kelly else ["flat"]):
            if how=="flat":
                fractions=np.full(len(d),.0025)
            else:
                q=d.chosen.to_numpy()
                if how=="eighth_halved":
                    q=.5+(.5*(q-.5))
                b=payouts(d.price)
                fractions=np.clip((q*(1+b)-1)/b/8,0,.005)
            cash=peak=10000.
            dd=0.
            deployed=0.
            max_day=0.
            bets=0
            stopped=False
            for _,idx in d.groupby("date",sort=True).indices.items():
                if stopped:
                    break
                if how=="flat":
                    amounts=fractions[idx]*10000.
                else:
                    # Causal order. Never borrow from wins within that day's slate.
                    amounts=np.diff(np.minimum(.02,np.r_[0,np.cumsum(fractions[idx])]))*cash
                max_day=max(max_day,amounts.sum()/cash)
                bets+=np.sum(amounts>1e-8)
                cash+=amounts@gain[idx]
                deployed+=amounts.sum()
                peak=max(peak,cash)
                dd=max(dd,1-cash/peak)
                if how=="eighth_brake" and dd>=.10:
                    stopped=True
            out.append(dict(case=label,policy=how,stress_1pt_and_5c=cost,bets=bets,
                            start=10000,finish=cash,total_risk=deployed,max_day_fraction=max_day,
                            max_drawdown=dd,halted=stopped))
    return out


def delays(live, folder):
    """Use only changes actually observed. Absence of a subsequent observation is not a rejection."""
    flagged=live[live.v1.abs().ge(1.5)]
    lines=pd.read_csv(folder/"lines.csv",dtype={"espn_id":str})
    quotes=lines[lines.provider.isin(["DraftKings","Draft Kings"])&(lines.observed=="pre_tip")].copy()
    quotes["when"]=pd.to_datetime(quotes.obs_ts_utc,utc=True)
    quotes=quotes.rename(columns={"total":"line","over_odds":"over","under_odds":"under"})
    quotes=quotes[["espn_id","when","line","over","under"]].merge(flagged,on="espn_id",validate="m:1")
    quotes=quotes[quote_mask(quotes,"broad")&(quotes.when<quotes.tip)].sort_values("when")
    out=[]
    for name,lag in [("same_run_allowed",0),("strict_after_run",-1),("after_entry_5m",5),
                     ("after_entry_30m",30),("after_entry_120m",120)]:
        mask=quotes.when>=quotes.run
        if lag<0:
            mask &= quotes.when>quotes.run
        if lag>0:
            mask &= quotes.when>=quotes.observed_at+pd.Timedelta(minutes=lag)
        f=quotes[mask].drop_duplicates("espn_id")
        e=select(f,"v1","broad")
        m=report(e,name,len(flagged))
        entry=grade(e.pick,e.total,e.entry,np.where(e.pick==1,e.entry_over,e.entry_under))
        m.update(no_observation=len(flagged)-len(e),median_minutes_after_entry=(e.when-e.observed_at).dt.total_seconds().median()/60,
                 matched_initial_roi=np.nanmean(entry),adverse_points=(e.pick*(e.line-e.entry)).mean())
        out.append(m)
    return out


def stale_records(live, folder):
    """Regrade both signals at one identical, observed quote after the game-day run."""
    out=[]
    original=quote(live,"entry")
    age=(original.date-pd.to_datetime(original.ratings_snapshot)).dt.days
    for lo,hi in [(1,1),(2,2),(3,5),(6,10)]:
        d=original[age.between(lo,hi)]
        out.append(report(select(d,"v1","broad"),f"original at first quote age {lo}-{hi}",len(d)))
    p=pd.read_csv(folder/"predictions.csv",dtype={"espn_id":str})
    p=p[(p.kind=="prospective") & (p.model=="frozen_v1") & np.isfinite(p.signal)].copy()
    p["run"]=pd.to_datetime(p.run_ts_utc,utc=True)
    p=p.merge(live[K+["date","total","tip","close_total","close_over","close_under","v1"]],
              on=K,validate="m:1")
    day=p.run.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    p=p[(day==p.date) & (p.run<p.tip)].sort_values("run",kind="stable").drop_duplicates("espn_id")
    lines=pd.read_csv(folder/"lines.csv",dtype={"espn_id":str})
    p=p.merge(quotes(p,lines),on="espn_id",validate="1:1",how="left")
    p=quote(p,"entry")
    age=(p.date-pd.to_datetime(p.ratings_snapshot)).dt.days
    for lo,hi in [(1,1),(2,2),(3,10),(1,10)]:
        q=p[age.between(lo,hi)]
        for col,model in [("v1","original"),("signal","gameday")]:
            e=select(q.assign(v1=q[col]),"v1","broad")
            row=report(e,f"{model} at gameday quote gameday age {lo}-{hi}",len(q))
            row.update(quoted=int(quote_mask(q,"broad").sum()),
                       flag_changes=int((q.v1.abs().ge(1.5)!=q.signal.abs().ge(1.5)).sum()),
                       median_signal_diff=float((q.v1-q.signal).abs().median()))
            out.append(row)
    return out


def matched_prices(e, label):
    """Replay identical event sides, with entry and paired close prices separately."""
    rows=e[valid_quote(e.close_total,e.close_over,e.close_under)].copy()
    win_price=np.where(rows.pick==1,rows.close_over,rows.close_under)
    close_gain=grade(rows.pick,rows.total,rows.close_total,win_price)
    rows["improvement"]=rows.gain-close_gain
    n,lo,hi=bootstrap(rows,col="improvement",weekly=True)
    row=dict(case=label,matched=len(rows),weeks=n,entry_roi=rows.gain.mean(),
             same_side_close_roi=np.mean(close_gain),delta=rows.improvement.mean(),
             week_lo=lo,week_hi=hi,clv_pts=rows.clv.mean())
    co=1/(1+payouts(rows.close_over))
    cu=1/(1+payouts(rows.close_under))
    prob=np.where(rows.pick==1,co,cu)/(co+cu)
    for scale in [15,17,19]:
        est=ndtr(ndtri(prob)+rows.clv/scale)*(1+payouts(rows.price))-1
        row[f"close_value_sd{scale}"]=est.mean()
    return row


def bootstrap_risk(d, label):
    """Preserve all bets within game day and week. Capped one-eighth Kelly with no brake."""
    d=d.sort_values(["date","espn_id"]).copy()
    b=payouts(d.price)
    d["want"]=np.clip((d.chosen*(1+b)-1)/b/8,0,.005)
    spent=d.groupby("date").want.cumsum()-d.want
    d["staked"]=np.minimum(d.want,(.02-spent).clip(lower=0))
    # Scale scenarios use identical signals and opening fractions, no resizing after slippage.
    rows=[]
    for scenario, cost in [("posted",False),("1pt+5c",True)]:
        gains=grade(d.pick,d.total,d.line+(d.pick if cost else 0),losses(d.price,5 if cost else 0))
        d["day_return"]=gains*d.staked
        d["week"]=d.date.dt.to_period("W-SUN")
        d["dow"]=d.date.dt.weekday
        days=d.groupby(["season","week","dow"]).day_return.sum().unstack(fill_value=0)
        rng=np.random.default_rng(SEED)
        samples=[]
        for _,part in days.groupby(level=0):
            block=part.to_numpy()
            take=rng.integers(len(block),size=(3000,len(block)))
            samples.append(block[take].reshape(3000,-1))
        returns=np.concatenate(samples,axis=1)
        wealth=np.column_stack((np.ones(len(returns)),(1+returns).cumprod(axis=1)))
        dd=(1-wealth/np.maximum.accumulate(wealth,axis=1)).max(axis=1)
        terminal=wealth[:,-1]-1
        rows.append(dict(case=label,scenario=scenario,weeks=len(days),paths=len(dd),
                         frac_loss=float((terminal<0).mean()),frac_dd10=float((dd>=.10).mean()),
                         dd_p50=np.median(dd),dd_p95=np.quantile(dd,.95),
                         return_p05=np.quantile(terminal,.05),return_p50=np.median(terminal),
                         return_p95=np.quantile(terminal,.95)))
    return rows


def adjusted_tests(pairs):
    """Exploratory two-sided paired t-tests over week clusters; Holm across all named book comparisons."""
    df=pd.DataFrame(pairs)
    eligible=df.week_p.notna()
    raw=df.loc[eligible,"week_p"].sort_values()
    df["p_holm"]=np.nan
    df.loc[raw.index,"p_holm"]=np.minimum(1.,np.maximum.accumulate(raw.values*np.arange(len(raw),0,-1)))
    return df.to_dict(orient="records")


def run(args):
    base=Path(args.work)
    output=Path(args.out)
    output.mkdir(exist_ok=True,parents=True)
    if getattr(args,"rebuild",False):
        from ..history import backtest
        from ..forward import audit_live, replay
        base.mkdir(exist_ok=True,parents=True)
        a,weights,_,_ = backtest(Path(args.data).resolve().parent)
        lf=Path(args.data)/"forward"
        l,m,p=audit_live(lf)
        check_frame(l)
        r,_=replay(lf,m,p,weights)
        for key,frame in [("ans",a),("live",l),("replay",r)]:
            frame.to_parquet(base/(key+".parquet"))
    a=pd.read_parquet(base/"ans.parquet")
    l=pd.read_parquet(base/"live.parquet")
    r=pd.read_parquet(base/"replay.parquet")
    for d in (l,r):
        check_frame(d)
    if not a.season.between(2016,2026).all() or not a.date.le("2026-06-30").all():
        raise ValueError("Historical season boundary breached")
    for d in (l,r):
        observed=d.observed_at.notna()
        if not ((d.loc[observed,"observed_at"]>=d.loc[observed,"run"]) &
                (d.loc[observed,"observed_at"]<d.loc[observed,"tip"])).all():
            raise ValueError("Quote recorded away from the pre-tip decision window")
    h=history(a,Path(args.data)/"processed")
    stats,delta,sens,risk,flow=[],[],[],[],[]
    matrix,paths=[],[]
    for book in BOOKS:
        z=h[h.book==book].copy()
        for year in ["all",*sorted(z.season.unique())]:
            d=z if year=="all" else z[z.season==year]
            for stage in ("open","close"):
                q=quote(d,stage)
                if stage=="close":
                    q["p"]=q.close_p
                for gate in (["normal","broad","symmetric"] if stage=="open" else ["normal","broad"]):
                    name=f"{book} {year} {stage} {gate}"
                    incl=q[quote_mask(q,gate)]
                    sets={rule:select(q,rule,gate) for rule in ["v1","v2"]}
                    delta.append(paired(sets["v1"],sets["v2"],incl,name))
                    for rule,e in sets.items():
                        key=f"{name} {rule}"
                        stats.append(report(e,key,len(incl)))
                        if year=="all" and stage=="open" and gate=="normal":
                            matrix.append(matched_prices(e,key))
                            if rule=="v2":
                                paths+=bootstrap_risk(e,key)
                            sens+=stress(e,key)
                            risk+=bankroll(e,key,rule=="v2")
        source=quote(z,"open")
        broad=select(source,"v2","broad")
        for label,keep in [("both -120..-100",quote_mask(broad)),("other",~quote_mask(broad))]:
            candidate=quote_mask(source,"broad") & (quote_mask(source) if label!="other" else ~quote_mask(source))
            flow.append(report(broad[keep],book+" v2 "+label,int(candidate.sum())))
    # The v1 entry has a real timestamp. Entry probabilities for v2 are a transport experiment only.
    opencal=calibrate(a.open_mean,a.total-a.open_total)
    r["entry_p"]=expit(logit(r.open_p)+opencal["slope"]*(r.open_total-r.entry))
    for tag,q,rules in [("logged DK",quote(l,"entry"),["v1"]),
                        ("replay DK as-opened",quote(r,"open"),["v1","v2"]),
                        ("replay DK unchanged",quote(r[r.open_total.eq(r.entry)],"entry"),["v1","v2"]),
                        ("replay DK entry transport",quote(r,"entry"),["v1","v2"])]:
        if "v2" in rules:
            q["p"]=q.entry_p if "transport" in tag else q.open_p
        sets={rule:select(q,rule,"broad") for rule in rules}
        if len(sets)==2:
            delta.append(paired(sets["v1"],sets["v2"],q[quote_mask(q,"broad")],tag))
        for rule,e in sets.items():
            name=tag+" "+rule
            stats.append(report(e,name,int(quote_mask(q,"broad").sum())))
            matrix.append(matched_prices(e,name))
            if "transport" in tag or "logged" in tag:
                sens+=stress(e,name)
                risk+=bankroll(e,name,rule=="v2")
    for name,rows in [("posted",stats),("paired",adjusted_tests(delta)),("matched",matrix),("risk_paths",paths),("friction",sens),("risk",risk),
                      ("delays",delays(l,Path(args.data)/"forward")),("snapshots",stale_records(l,Path(args.data)/"forward")),("price_tails",flow)]:
        pd.DataFrame(rows).to_csv(output/(name+".csv"),index=False,float_format="%.8f")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--rebuild",action="store_true",help="Reconstruct the three work files from a fixed repo snapshot under data/")
    p.add_argument("--data",default="data")
    p.add_argument("--work",default="work")
    p.add_argument("--out",default="research_v2/market/results")
    run(p.parse_args())
