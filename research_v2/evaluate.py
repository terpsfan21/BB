"""Matched comparisons, pricing, reliability, sensitivity and uncertainty."""
import numpy as np
import pandas as pd
from .features import KEY
from .history import ROOT
from .estimator import calibrate, probability
from .uncertainty import offsets
from .lab import bh, paired


def boot(x,dt,B=2500):
    """Ratio of sums, sampling calendar weeks within season. All games in a block stay together."""
    a=pd.DataFrame({"x":np.asarray(x),"dt":pd.to_datetime(np.asarray(dt))}).dropna()
    if len(a)<2:
        return np.nan,np.nan
    a["season"]=a.dt.dt.year+(a.dt.dt.month>6)
    a["block"]=a.dt.dt.to_period("W")
    rng=np.random.default_rng(735)
    num,den=np.zeros(B),np.zeros(B)
    for _,gr in a.groupby("season"):
        t=gr.groupby("block").x.agg(["sum","size"]).to_numpy()
        j=rng.integers(len(t),size=(B,len(t)))
        num+=t[:,0][j].sum(axis=1)
        den+=t[:,1][j].sum(axis=1)
    return np.quantile(num/den,[.025,.975])


def decisions(prob,over=-110,under=-110,buffer=.01):
    def be(odds):
        odds=np.asarray(odds,dtype=float)
        return 1/(1+np.where(odds>0,odds/100,100/np.abs(odds)))
    a,b=prob-be(over),1-prob-be(under)
    return np.where((a>=buffer)&(a>=b),1,np.where(b>=buffer,-1,0))


def ledger(g,kind,version,buffer=.01,th=1.5,vig=110,actual=False):
    d=g.copy()
    d["line"]=d[kind+"_total"] if kind!="entry" else d.entry
    over,under=(d[kind+"_over"],d[kind+"_under"]) if actual else (-vig,-vig)
    d["side"]=np.where(d.v1.abs()>=th,np.sign(d.v1),0) if version=="v1" else decisions(d[kind+"_p"],over,under,buffer)
    d["price"]=np.where(d.side>0,over,under)
    d=d.loc[d.side.ne(0)&d.line.notna()&d.price.notna()].copy()
    d["outcome"]=np.sign(d.side*(d.total-d.line))
    d["profit"]=np.where(d.outcome==1,np.where(d.price>0,d.price/100,100/d.price.abs()),d.outcome)
    d["clv"]=d.side*(d.close_total-d.line)
    return d


def stats(b,interval=False):
    n=len(b)
    if not n:
        return {"bets":0}
    w,l=(b.outcome>0).sum(),(b.outcome<0).sum()
    ret=b.groupby("date").profit.sum().sort_index()
    pnl=np.r_[0,ret.cumsum()]
    r=dict(bets=n,wins=w,losses=l,push=n-w-l,win_rate=w/max(1,w+l),units=b.profit.sum(),
           roi=b.profit.mean(),clv=b.clv.mean(),dd_units=np.max(np.maximum.accumulate(pnl)-pnl),
           active_days=len(ret),daily_sharpe=ret.mean()/ret.std() if len(ret)>1 and ret.std()>0 else np.nan)
    if interval:
        r["roi_low"],r["roi_high"]=boot(b.profit,b.date)
        non=b[b.outcome.ne(0)]
        r["win_low"],r["win_high"]=boot(non.outcome.eq(1).astype(float),non.date)
        r["roi_day_p"]=paired(b.profit,b.date)["p"]
    return r


def enrich(d):
    d=d.copy()
    for k in ["open","close"]:
        err=d.total-d[k+"_total"]
        d[k+"_p1"]=np.nan
        d[k+"_v1move"]=np.nan
        for y in range(2019,2027):
            old=(d.season<y)&d.v1.notna()
            cur=(d.season==y)&d.v1.notna()&err.notna()
            tr=old&err.notna()
            if tr.sum()>1000 and cur.any():
                cal=calibrate(d.v1[tr],err[tr])
                d.loc[cur,k+"_p1"]=probability(cal,d.v1[cur])
                if k=="open":
                    coef=np.polyfit(d.v1[tr],(d.close_total-d.open_total)[tr],1)
                    d.loc[cur,k+"_v1move"]=np.polyval(coef,d.v1[cur])
            r=offsets(d[d.season<y],k)
            for q in [5,10,90,95]:
                d.loc[cur,k+f"_q{q}"]=d.loc[cur,k+"_mean"]+r[f"q{q:02d}"]
    return d


def breakdown(d,kind,version):
    b=ledger(d,kind,version)
    if len(b)<5:
        return []
    value=b.v1.abs() if version=="v1" else (b[kind+"_p"]-.5).abs()
    groups={"side":b.side.map({1:"over",-1:"under"}),"line":pd.cut(b.line,[0,130,140,150,160,999]),
            "month":b.date.dt.month,"venue":b.neutral.map({0:"campus",1:"neutral"}),
            "game_type":b.game_type,"major_teams":b.majors,"conference_home":b.t2_conf,
            "conference_away":b.t1_conf,"top25_count":b.t1_tm_rank.le(25).astype(int)+b.t2_tm_rank.le(25).astype(int),
            "avg_tempo":pd.cut((b.t1_tm_adjt+b.t2_tm_adjt)/2,[0,67,71,100]),
            "early":b.date.dt.month.isin([11,12]),"confidence":pd.cut(value,[0,1.75,2,2.5,99] if version=="v1" else [0,.04,.05,.07,1]),
            "point_distance":pd.cut(b.v1.abs() if version=="v1" else b[kind+"_mean"].abs(),[-1,1,1.5,2,3,99])}
    rows=[]
    for name,vals in groups.items():
        for level,part in b.groupby(vals,observed=True):
            row=dict(target=kind,model=version,split=name,level=str(level),**stats(part))
            if len(part)>=100 and part.date.nunique()>=20:
                r=paired(part.profit,part.date)
                row.update(p=r["p"],lo=r["lo"],hi=r["hi"])
            rows.append(row)
    return rows


def assess(ans,live,replay,folder,root=ROOT):
    h=enrich(ans)
    g=pd.read_parquet(root/"data/processed/games.parquet")
    p=pd.read_parquet(root/"data/processed/p2_games.parquet")
    h=h.merge(g[KEY+["neutral","game_type","t1_tm_adjt","t2_tm_adjt","t1_tm_rank","t2_tm_rank"]],on=KEY,validate="1:1")
    h=h.merge(p[KEY+["majors","t1_conf","t2_conf"]],on=KEY,validate="1:1")
    forecasts,returns,subgroups,sensitivity,rel,moves,intervals,diffs=[],[],[],[],[],[],[],[]
    def compare(d,kind,period,cohort):
        line=d[kind+"_total"]
        y=d.total-line
        tag=dict(cohort=cohort,period=period,target=kind)
        for nm,pred in [("market",0.),("v1",d.v1),("v2",d[kind+"_mean"])]:
            e=pred-y
            prob=pd.Series(.5,index=d.index) if nm=="market" else d.get(kind+("_p" if nm=="v2" else "_p1"),pd.Series(np.nan,index=d.index))
            non=(y!=0)&prob.notna()
            brier=(prob[non]-y[non].gt(0))**2
            ll=-np.log(np.where(y[non].gt(0),prob[non],1-prob[non]))
            row=dict(**tag,model=nm,n=len(y),mae=e.abs().mean(),rmse=np.sqrt((e**2).mean()),bias=e.mean(),
                     brier=brier.mean(),n_prob=int(non.sum()),log_loss=ll.mean() if len(ll) else np.nan)
            if period=="all":
                for i,j in prob[non].groupby(pd.cut(prob[non],[0,.42,.46,.48,.5,.52,.54,.58,1]),observed=True):
                    rel.append(dict(**tag,model=nm,band=str(i),n=len(j),mean_p=j.mean(),actual=y.loc[j.index].gt(0).mean()))
                if nm=="v2":
                    for base,v in [("v1",d.v1),("market",0.)]:
                        for metric,delta in [("MAE",(y-v).abs()-e.abs()),("MSE",(y-v)**2-e**2)]:
                            lo,hi=boot(delta,d.date)
                            diffs.append(dict(**tag,baseline=base,metric=metric,improvement=delta.mean(),low=lo,high=hi))
                    if kind+"_p1" in d:
                        ok=non&d[kind+"_p1"].notna()
                        for base,v in [("v1",d[kind+"_p1"][ok]),("market",.5)]:
                            delta=(y[ok].gt(0).astype(float)-v)**2-brier[ok]
                            lo,hi=boot(delta,d.date[ok])
                            diffs.append(dict(**tag,baseline=base,metric="Brier",improvement=delta.mean(),low=lo,high=hi))
            forecasts.append(row)
        for nm in ["v1","v2"]:
            led=ledger(d,kind,nm,actual=(cohort=="replay"))
            returns.append(dict(**tag,model=nm,**stats(led,period=="all")))
        if cohort=="historical":
            for q in [5,10]:
                left,right=d[kind+f"_q{q}"],d[kind+f"_q{100-q}"]
                intervals.append(dict(**tag,level=1-q/50,n=len(y),coverage=y.between(left,right).mean(),width=(right-left).mean()))
        if kind=="open":
            move=d.close_total-d.open_total
            for name,v in [("no_change",pd.Series(0.,index=d.index)),("v1_raw",d.v1),("v2",d.move),
                           ("v1_prior_fit",d.get("open_v1move",pd.Series(np.nan,index=d.index)))]:
                ok=v.notna()
                if not ok.any():continue
                e=v[ok]-move[ok]
                diff=move[ok].abs()-e.abs()
                lo,hi=boot(diff,d.date[ok]) if period=="all" else (np.nan,np.nan)
                moves.append(dict(**tag,model=name,n=len(e),mae=e.abs().mean(),rmse=np.sqrt((e**2).mean()),
                                  correlation=v[ok].corr(move[ok]) if v[ok].std()>0 else np.nan,
                                  gain=diff.mean(),lo=lo,hi=hi,v2_gain=(e.abs()-(d.move[ok]-move[ok]).abs()).mean()))
    for k in ["open","close"]:
        matched=h[h.v1.notna()&h[k+"_p"].notna()&h.season.ge(2019)].copy()
        compare(matched,k,"all","historical")
        for yr,d in matched.groupby("season"):
            compare(d,k,yr,"historical")
        for nm in ["v1","v2"]:
            subgroups.extend(breakdown(matched,k,nm))
            for price in [105,110,115,120]:
                for margin in ([1,1.5,2,2.5] if nm=="v1" else [0,.01,.02,.03]):
                    r=stats(ledger(matched,k,nm,buffer=margin,th=margin,vig=price))
                    sensitivity.append(dict(target=k,model=nm,price=-price,threshold=margin,**r))
        d=replay[replay[k+"_total"].notna()]
        compare(d,k,"all","replay")
    live_rows=[]
    for k in ["entry","open","close"]:
        line=live.entry if k=="entry" else live[k+"_total"]
        d=live[line.notna()]
        y=d.total-line.loc[d.index]
        live_rows.append(dict(line=k,games=len(d),v1_corr=d.v1.corr(y),v1_mae=(d.v1-y).abs().mean(),
                              market_mae=y.abs().mean(),bias=(d.v1-y).mean(),rmse=np.sqrt(((d.v1-y)**2).mean()),
                              **stats(ledger(d,k,"v1",actual=True),True)))
    groups=pd.DataFrame(subgroups)
    ok=groups.p.notna()
    groups.loc[ok,"bh_q"]=bh(groups.p[ok])
    for name,t in dict(forecasts=forecasts,returns=returns,paired=diffs,subgroups=groups,sensitivity=sensitivity,
                       reliability=rel,movement=moves,intervals=intervals,logged_v1=live_rows).items():
        pd.DataFrame(t).to_csv(folder/(name+".csv"),index=False)

