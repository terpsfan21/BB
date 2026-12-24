"""Can logged market state predict the remaining move? A single, fixed rolling experiment.
No v2 reconstructed inputs, no final scores for training and no price imputation.
"""
import numpy as np
import pandas as pd
from .verify import END, ET, csv, read


def implied(odds):
    return np.where(odds>0,100/(100+odds),-odds/(100-odds))


def run():
    p=read("predictions","run_ts_utc")
    p["tip"]=pd.to_datetime(p.tip_utc,utc=True)
    p=p[p.kind.eq("prospective") & p.model.eq("frozen_v1") & p.run_ts_utc.lt(p.tip) & p.espn_id.notna()]
    p=p[p.tip<END].drop_duplicates("espn_id").set_index("espn_id")
    q=read("lines","obs_ts_utc")
    q=q[q.provider.isin(["Draft Kings","DraftKings"])]
    c=q[q.observed.eq("post_game")].dropna(subset=["close_total"]).drop_duplicates("espn_id")
    c=c.set_index("espn_id")[["close_total","obs_ts_utc"]].rename(columns={"close_total":"settled","obs_ts_utc":"learned"})
    e=q[q.observed.eq("pre_tip")].join(p[["tip","run_ts_utc","signal"]],on="espn_id",validate="m:1")
    # First two-sided quote at least 15 minutes after prediction, at least 30 minutes before scheduled tip.
    e=e[(e.obs_ts_utc>=e.run_ts_utc+pd.Timedelta(minutes=15)) & (e.obs_ts_utc+pd.Timedelta(minutes=30)<=e.tip)
        & e.total.between(80,250) & e.over_odds.abs().between(100,500) & e.under_odds.abs().between(100,500)]
    e=e.drop_duplicates("espn_id").set_index("espn_id").join(c,validate="1:1")
    e=e[e.open_total.between(80,250)].copy()
    e["day"]=e.obs_ts_utc.dt.tz_convert(ET).dt.normalize()
    e["gameday"]=e.tip.dt.tz_convert(ET).dt.normalize()
    e["move_so_far"]=e.total-e.open_total
    o=implied(e.over_odds); u=implied(e.under_odds)
    e["vig_free_skew"]=o/(o+u)-.5
    e["remaining"]=e.settled-e.total
    e["log_hours"]=np.log1p((e.tip-e.obs_ts_utc).dt.total_seconds()/3600)
    fields={"carry":[], "v1":["signal"], "quote":["move_so_far","vig_free_skew","log_hours"],
            "joint":["signal","move_so_far","vig_free_skew","log_hours"]}
    counts=[]
    for day,te in e.groupby("day"):
        past=e[(e.learned<day)&e.settled.notna()&(e.day<day)]
        if len(past)<250:
            continue
        counts.append(dict(entry_day=day,train=len(past),test=len(te)))
        e.loc[te.index,"carry"]=0.
        for name,cols in fields.items():
            if name=="carry":
                continue
            mu,sd=past[cols].mean(),past[cols].std().replace(0.,1.)
            x=((past[cols]-mu)/sd).to_numpy()
            y=past.remaining.to_numpy()
            b=np.linalg.solve(x.T@x+.1*len(past)*np.eye(len(cols)),x.T@(y-y.mean()))
            e.loc[te.index,name]=y.mean()+((te[cols]-mu)/sd).to_numpy()@b
    scores=read("finals_espn","obs_ts_utc").drop_duplicates("espn_id",keep="last")
    s=scores[scores.status=="STATUS_FINAL"].set_index("espn_id")
    test=e[e.joint.notna()&e.remaining.notna()].copy()
    test["final"]=s.away_pts+s.home_pts-test.total
    rows=[]
    for method in fields:
        for target in ["remaining","final"]:
            y=test[target].dropna()
            f=test.loc[y.index,method]
            err=y-f
            daily=pd.DataFrame({"gain":y.abs()-err.abs(),"sq_gain":y**2-err**2,"n":1}).groupby(test.gameday).sum().to_numpy()
            rng=np.random.default_rng(88132)
            b=daily[rng.integers(0,len(daily),size=(5000,len(daily)))].sum(axis=1)
            ci=np.quantile(b[:,:2]/b[:,2:], [.025,.975],axis=0)
            rows.append(dict(target=target,model=method,n=len(y),dates=len(daily),mae=err.abs().mean(),
                rmse=np.sqrt(np.mean(err**2)),corr=f.corr(y) if f.std()>0 else np.nan,
                mae_gain=(y.abs()-err.abs()).mean(),mae_lo=ci[0,0],mae_hi=ci[1,0],
                mse_gain=(y**2-err**2).mean(),mse_lo=ci[0,1],mse_hi=ci[1,1]))
    csv("remaining",rows)
    csv("remaining_folds",counts)
    print(pd.DataFrame(rows).round(4).to_string(index=False))


if __name__=="__main__":
    run()
