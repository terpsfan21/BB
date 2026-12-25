"""Policy checks. Preserve historical predictions and compare separate specifications."""
import pandas as pd
import numpy as np
from . import models as m, validation as v
from .execution import pay

def shadow_history(h,week):
    if h[["book","season"]].drop_duplicates().shape[0]>1 or h.rowid.duplicated().any():
        raise ValueError("Mixed or ambiguous history")
    if week.weekday()!=0 or week!=week.normalize():
        raise ValueError("Monday required")
    return h[h.date<week-pd.Timedelta(days=7)].sort_values(["date","rowid"]).tail(1100)

def stable(g,gap):
    """The proposed shadow version pins game date, then immutable integer ID."""
    z=pd.Series(index=g.index,dtype=float)
    for week,x in g.groupby("week"):
        h=shadow_history(g,week-pd.Timedelta(days=gap-7))
        z.loc[x.index]=v.fit(h,x)[1]
    return z

def run():
    d=m.load()
    arch=v.archive()
    assert d[m.KEY].equals(arch[m.KEY])
    rows=[]
    for policy,gap in [("stable7",7),("stable21",21)]:
        alt=d.copy()
        for key,g in arch.assign(week=d.week).groupby(["book","season"]):
            alt.loc[g.index,"team"]=stable(g,gap)
        if gap==7:
            version=alt[m.KEY+["team"]].rename(columns={"team":"stable_team"})
            version.to_parquet(m.OUT/"shadow_diagnostic.parquet",index=False)
        rr,_=m.walk(alt,gap)
        rr,_=m.tier(rr)
        for (book,season),f in rr.groupby(["book","season"]):
            for k in m.NAMES+["highest"]:
                if k=="highest":
                    s=f.tier=="highest"
                    if not s.any():continue
                    p=f.V5J
                else:
                    p=f[k]
                    s=f[k+"_take"]
                y=f.move_actual
                side=np.sign(p)
                rows.append(dict(variant=policy,book=book,season=season,model=k,mae=(abs(y-p).mean() if k!="highest" else np.nan),
                                 n=s.sum(),clv=(side[s]*y[s]).mean(),direction=((p[s & (y!=0)]*y[s & (y!=0)])>0).mean()))
    pd.DataFrame(rows).to_csv(m.OUT/"sensitivity.csv",index=False)
    # Compare equally rare prior-season cutoffs rather than using the size of the future slate.
    r=pd.read_parquet(m.OUT/"predictions.parquet")
    tiers=[]
    for (book,season),g in r.groupby(["book","season"]):
        prior=r[(r.book==book)&(r.season<season)]
        if not len(prior):continue
        for k in ["V3","V4","V5J"]:
            q=(prior.confidence if k=="V5J" else prior[k].abs()).quantile(.975)
            z=g[(g.confidence if k=="V5J" else g[k].abs())>=q]
            side=np.sign(z[k])
            sign=side*z.move_actual
            price=pay(np.where(side>0,z.open_over,z.open_under))
            for direction,mask in [("all",side!=0),("up",side>0),("down",side<0)]:
                y=sign[mask]
                ret=np.sign((z.total-z.open_total)*side)
                tiers.append(dict(book=book,season=season,model=k,cut=q,side=direction,n=len(y),
                                  overlap_j=(z.tier[mask]=="highest").sum(),wins=(y>0).sum(),flat=(y==0).sum(),
                                  rate=(y[y!=0]>0).mean(),ahead=(y>0).mean(),clv=y.mean(),
                                  listed_roi=np.where(ret>0,price,ret)[mask].mean() if len(y) else np.nan))
    pd.DataFrame(tiers).to_csv(m.OUT/"upper_tail.csv",index=False)
if __name__=="__main__":run()
