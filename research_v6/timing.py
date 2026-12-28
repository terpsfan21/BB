"""Separate market-only development study of direction at two horizons."""
from hashlib import sha256
from pathlib import Path
import numpy as np
import pandas as pd
from .model import OUT,tilt
from research_v5.timing import T,TOTAL_SHA

def path(q,side,m):
    """Censor at first break in contiguous monitoring. Return first actual line change."""
    t=q[T].iloc[0]
    seconds=(q[T]-t).dt.total_seconds().to_numpy()
    ok=(q.valid & (q.commence_utc==q.tip.iloc[0]) & (q[T]<q.tip.iloc[0])).to_numpy()
    ok &= (np.diff(seconds,prepend=0)<=135)&(np.diff(q.slot,prepend=q.slot.iloc[0]-1)==1)
    n=np.logical_and.accumulate(ok).sum()
    seconds=seconds[:n]
    point=q.point.to_numpy()[:n]
    if n==0:raise ValueError("Invalid first observation")
    shifted=np.flatnonzero(point!=point[0])
    move=shifted[0] if len(shifted) else None
    if move is not None and seconds[move]<=m*60:
        first="toward" if (point[move]-point[0])*side>0 else "away"
    else:
        first="unchanged" if seconds[-1]>=m*60 else "unknown"
    prices=q["price1" if side>0 else "price2"].to_numpy()[:n]
    j=int(np.searchsorted(seconds,120))
    same=(prices==prices[0])&(point==point[0])
    retention=("changed" if not same[:j+1].all() else ("held" if j<n else "unknown"))
    return first,retention

def run():
    a=Path("work5/december_firsts.parquet")
    b=Path("work3/totals.parquet")
    if sha256(a.read_bytes()).hexdigest()!="8ab2b41adb7554635eeb7d203ca5bc8e5b9514c7605dfb3c276fc7bf8e74d888" or sha256(b.read_bytes()).hexdigest()!=TOTAL_SHA:
        raise ValueError("Unrecognized development inputs")
    first=pd.read_parquet(a).query("bracket")
    raw=pd.read_parquet(b,columns=[T,"book","pl_event","tip","commence_utc","point","valid","price1","price2","status","book_ts_utc"])
    if raw[T].max()>=pd.Timestamp("2026-12-22",tz="UTC"):raise ValueError("Outside development window")
    raw["slot"]=raw[T].rank(method="dense")
    raw=raw.sort_values(T)
    eligible=raw[raw.valid & raw.status.isin(["exact","reversed"]) & (raw.tip==raw.commence_utc) & (raw[T]<raw.tip)]
    board=eligible.pivot(index=["pl_event",T],columns="book",values="point")
    by={(b,k):x for (b,k),x in raw.groupby(["book","pl_event"])}
    item=[]
    for r in first.itertuples():
        peer=board.loc[(r.pl_event,r.obs_ts_utc)].drop(r.book).dropna()
        if len(peer)==0:continue
        gap=peer.median()-r.point
        if abs(gap)<1:continue
        side=np.sign(gap)
        skew=side*float(tilt(r.price1,r.price2))
        key="aligned" if skew>1e-8 else "opposed" if skew< -1e-8 else "even"
        q=by[r.book,r.pl_event]
        if q[T].iloc[0]!=r.obs_ts_utc:raise ValueError("First sighting mismatch")
        for horizon in [5,15,30,60]:
            one,held=path(q,side,horizon)
            item.append(dict(book=r.book,day=r.obs_ts_utc.date(),pl_event=r.pl_event,
                       peers=len(peer),side=side,gap=gap,price=key,first=one,minutes=horizon,
                       held2=held,signed=r.move*side))
    d=pd.DataFrame(item)
    d.to_csv(OUT/"timing_events.csv",index=False)
    rows=[]
    for (book,minutes),x in d.groupby(["book","minutes"]):
        for key,y in [("all",x),*x.groupby("price")]:
            paired=y.signed.dropna()
            changed=y["first"].isin(["toward","away"])
            both=y[changed & y.signed.notna()]
            rows.append(dict(book=book,minutes=minutes,price=key,calls=len(y),days=y.day.nunique(),
                  multiple_peers=(y.peers>1).sum(),held2=(y.held2=="held").sum(),changed2=(y.held2=="changed").sum(),
                  unknown2=(y.held2=="unknown").sum(),toward=(y["first"]=="toward").sum(),
                  away=(y["first"]=="away").sum(),unchanged=(y["first"]=="unchanged").sum(),
                  unknown=(y["first"]=="unknown").sum(),paired=len(paired),ahead=(paired>0).sum(),
                  flat=(paired==0).sum(),behind=(paired<0).sum(),signed_close=paired.mean(),changed_and_paired=len(both),
                  toward_and_paired=(both["first"]=="toward").sum(),
                  toward_then_ahead=((both["first"]=="toward")&(both.signed>0)).sum()))
    pd.DataFrame(rows).to_csv(OUT/"timing.csv",index=False)
if __name__=="__main__":run()
