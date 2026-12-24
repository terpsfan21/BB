"""Exploratory residual line-move forecast using information actually captured at first quote."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from .forward import read, quotes, original
from .lab import paired, bh


def conditional(folder):
    p=original(read(folder,"predictions"))
    l=read(folder,"lines")
    post=l[l.provider.isin(["DraftKings","Draft Kings"]) & l.observed.eq("post_game")].copy()
    post["receipt"]=pd.to_datetime(post.obs_ts_utc,utc=True)
    post=post.dropna(subset=["close_total"]).sort_values("receipt").drop_duplicates("espn_id")
    d=p.merge(quotes(p,l),on="espn_id",validate="1:1").merge(
        post[["espn_id","receipt","close_total"]],on="espn_id",validate="1:1")
    d=d[(d.receipt>d.tip)&d.seen_open.between(80,250)&d.close_total.between(80,250)].reset_index(drop=True)
    d["snapshot"]=d.observed_at.dt.floor("D")
    d["target"]=d.close_total-d.entry
    def imp(a):
        return np.where(a<0,-a/(100-a),100/(100+a))
    d["lean"]=imp(d.entry_over)-imp(d.entry_under)
    d["elapsed"]=(d.tip-d.observed_at).dt.total_seconds()/3600
    d["moved"]=d.entry-d.seen_open
    d["hour_x_move"]=d.moved*d.elapsed
    sets={"quote":["lean","elapsed","moved","hour_x_move"],"signal":["signal"],
          "combined":["lean","elapsed","moved","hour_x_move","signal"]}
    for start in sorted(d.snapshot.unique()):
        # Day batches and actual closing-record receipt time prevent label overlap.
        train=d.receipt < start
        test=d.snapshot==start
        if train.sum()<250:
            continue
        d.loc[test,"history"]=int(train.sum())
        for name,cols in sets.items():
            a=d.loc[train,cols]
            z=((d[cols]-a.mean())/a.std().replace(0.,1.)).clip(-5,5)
            model=Ridge(alpha=.2*train.sum()).fit(z[train],d.target[train])
            d.loc[test,name+"_pred"]=model.predict(z[test])
    return d[d.history.notna()].copy()


def evaluate_timing(folder,out):
    d=conditional(folder)
    d["carry_pred"]=0.
    rows=[]
    for name in ["quote","signal","combined"]:
        v=d[name+"_pred"]
        for baseline in (["carry","quote"] if name=="combined" else ["carry"]):
            b=d[baseline+"_pred"]
            err=d.target-v
            gain=(d.target-b).abs()-err.abs()
            # UTC snapshot-day clustering; repeat separately on early/late halves.
            mid=d.snapshot.median()
            rows.append(dict(model=name,baseline=baseline,dates=d.snapshot.nunique(),start=d.snapshot.min(),end=d.snapshot.max(),
                 mae=err.abs().mean(),base_mae=(d.target-b).abs().mean(),rmse=np.sqrt((err**2).mean()),
                 correlation=v.corr(d.target),early_gain=gain[d.snapshot<mid].mean(),late_gain=gain[d.snapshot>=mid].mean(),
                 **paired(gain,d.snapshot)))
    t=pd.DataFrame(rows)
    t["bh_q"]=bh(t.p)
    t.to_csv(out/"timing.csv",index=False)
    return t

