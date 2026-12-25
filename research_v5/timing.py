"""December development archive. One previous poll vs the simultaneous board.

No completion timestamps, opposing strikes or suspension evidence exist.
No replacement quote if a first listing fails. No basketball inputs.
"""
import hashlib
import numpy as np
import pandas as pd
from .models import OUT
from pathlib import Path

TOTAL_SHA="6870e90a737d9786ea631c2245f3fbebb19956063c2fcbef6848a574a9e107c7"
BOOKS=["DraftKings","FanDuel","BetMGM","Pinnacle"]
T="obs_ts_utc"

def firsts(d):
    times=d[T].drop_duplicates().sort_values()
    prior=pd.Series(times.shift(1).array,index=times)
    r=d.sort_values(T).drop_duplicates(["pl_event","book"]).copy()
    r["prev"]=r[T].map(prior)
    r["gap"]=(r[T]-r.prev).dt.total_seconds()
    r["usable"]=r.valid & (r.tip==r.commence_utc) & r.status.isin(["exact","reversed"]) & (r[T]<r.tip) & (r.scheduled_seen<=r[T])
    r["bracket"]=r.usable & r.gap.between(105,135) & (r.book_ts_utc>r.prev)
    return r

def trace(q,ix,side,seconds):
    # Track contiguous observed polls. Any interruption censors all later retention.
    start=q.loc[ix]
    prev=ix
    retained=True
    move=np.nan
    for t in q.index[q.index>ix]:
        if (t-prev).total_seconds()>135 or not q.loc[t,"valid"] or t>=start.tip or q.loc[t,"commence_utc"]!=start.tip or q.loc[t,"slot"]!=q.loc[prev,"slot"]+1:
            break
        p=q.loc[t]
        field="price1" if side>0 else "price2"
        if p.point!=start.point or p[field]!=start[field]:retained=False
        if not np.isfinite(move) and p.point!=start.point:move=side*(p.point-start.point)
        if (t-ix).total_seconds()>=seconds:
            return ("held" if retained else "lost"),move,True
        prev=t
    return ("unknown" if retained else "lost"),move,False

def run():
    f=Path("work3/totals.parquet")
    if hashlib.sha256(f.read_bytes()).hexdigest()!=TOTAL_SHA:raise ValueError("Unknown archive")
    d=pd.read_parquet(f,columns=[T,"book","pl_event","point","valid","tip","scheduled_seen","status",
                                 "price1","price2","book_ts_utc","commence_utc"])
    d["scheduled_seen"]=pd.to_datetime(d.scheduled_seen,utc=True)
    assert d[T].nunique()==5060 and not d.duplicated(["book","pl_event",T]).any()
    d["slot"]=d[T].rank(method="dense")
    r=firsts(d)
    good=d[d.valid & (d[T]<d.tip) & (d.tip==d.commence_utc) & d.status.isin(["exact","reversed"])]
    last=good[(good.tip-good[T]).dt.total_seconds()<=300].sort_values(T).drop_duplicates(["book","pl_event"],keep="last")
    r=r.merge(last[["book","pl_event",T,"point","tip"]].rename(columns={T:"close_time","point":"close","tip":"close_tip"}),
              on=["book","pl_event"],how="left",validate="1:1")
    r["paired"]=r.bracket & (r.close_time>r[T]) & (r.tip==r.close_tip)
    r["move"]=(r.close-r.point).where(r.paired)
    r.to_parquet(OUT/"december_firsts.parquet",index=False)
    r.groupby("book").agg(first=("pl_event","size"),eligible=("usable","sum"),bracketed=("bracket","sum"),
                          paired=("paired","sum"),mean_move=("move","mean")).to_csv(OUT/"december_coverage.csv")
    dk=r[(r.book=="DraftKings") & r.bracket]
    # previous uses only prices collected before the first DK reading.
    # Cap previous source age at 180s at the DK reading, not at peer receipt.
    peers=good[good.book!="DraftKings"][["pl_event",T,"book","book_ts_utc","point"]]
    item=[]
    groups={k:v.set_index(T).sort_index() for k,v in d[d.book=="DraftKings"].groupby("pl_event")}
    for method,key in [("previous","prev"),("concurrent",T)]:
        p=peers.merge(dk[["pl_event",key]].rename(columns={key:T}),on=["pl_event",T],validate="m:1")
        p=p.join(dk.set_index("pl_event")[T].rename("decision"),on="pl_event")
        p=p[(p.decision-p.book_ts_utc).dt.total_seconds().between(0,180)]
        board=p.groupby("pl_event").point.agg(["median","size"])
        for row in dk.itertuples():
            if row.pl_event not in board.index:continue
            b=board.loc[row.pl_event]
            gap=b["median"]-row.point
            if abs(gap)<1:continue
            s=np.sign(gap)
            q=groups[row.pl_event]
            for minutes in (2,5,10,15,30):
                status,first,covered=trace(q,row.obs_ts_utc,s,minutes*60)
                item.append(dict(method=method,pl_event=row.pl_event,day=row.obs_ts_utc.date(),gap=gap,peers=b["size"],
                                 minutes=minutes,retention=status,first=first,covered=covered,signed=row.move*s))
    detail=pd.DataFrame(item)
    detail.to_csv(OUT/"timing_detail.csv",index=False)
    rows=[]
    for (method,minutes),x in detail.groupby(["method","minutes"]):
        for minimum in (1,2):
            a=x[x.peers>=minimum]
            if a.empty:continue
            z=a.signed.dropna()
            cnt=a.retention.value_counts()
            lim=[np.nan,np.nan]
            if a[a.signed.notna()].day.nunique()>=5:
                g=a.groupby("day").signed.agg(["sum","count"]).to_numpy()
                n=len(g)
                draw=np.random.default_rng(12026).multinomial(n,[1/n]*n,10000)@g
                lim=np.quantile(draw[:,0]/np.maximum(1,draw[:,1]),[.025,.975])
            rows.append(dict(lo=lim[0],hi=lim[1],method=method,minutes=minutes,minimum=minimum,universe=len(dk),calls=len(a),
                             days=a.day.nunique(),held=cnt.get("held",0),lost=cnt.get("lost",0),unknown=cnt.get("unknown",0),
                             paired=len(z),held_paired=a.loc[a.retention=="held","signed"].count(),clv=z.mean(),
                             ahead=(z>0).sum(),flat=(z==0).sum(),behind=(z<0).sum(),
                             first_right=(a["first"]>0).sum(),first_wrong=(a["first"]<0).sum(),
                             no_change=(a.covered & a["first"].isna()).sum(),
                             followup_missing=(~a.covered & a["first"].isna()).sum()))
    pd.DataFrame(rows).to_csv(OUT/"timing.csv",index=False)
if __name__=="__main__":run()
