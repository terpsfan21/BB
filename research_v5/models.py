"""Historical only. Inputs are V4 walk-forward estimates, never a live ledger."""
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtr
from scipy.sparse import csr_matrix

OUT = Path("work5")
KEY = ["book","season","date","rowid"]
HASHES = {"candidates":"8d3e0aa1a856a89a7fe1db533a7b645b87aa4315d11af8bec2ed0d0c352db375",
          "regime":"2a5417633a0db2529e1e870972331371b7c28e54bb4bcedd6b9cc36dd798e464"}
GRID = np.arange(-40,40.01,.5)  # end cells include tails
NAMES = ["V3","V4"]+["V5"+k for k in "ABCDEFGHIJ"]
TIERS = ["pass","weak","moderate","strong","highest"]
PREDICTORS = ["G","team","open_total"]
LABEL = "move_actual"

def load():
    cols = KEY+["source","G","open_total","close_total","total","open_over","open_under",
                "over_odds","under_odds","is_close_field",LABEL]
    for f,h in HASHES.items():
        if hashlib.sha256(Path(f"work4/{f}.parquet").read_bytes()).hexdigest()!=h:
            raise ValueError("Unrecognized historical archive")
    a=pd.read_parquet("work4/candidates.parquet",columns=cols).query("source=='explicit'")
    b=pd.read_parquet("work4/regime.parquet",columns=KEY+["team","weekly"])
    d=a.merge(b,how="outer",on=KEY,validate="1:1",indicator=True)
    if not d._merge.eq("both").all() or len(d)!=20131 or d.season.max()!=2026:
        raise ValueError("Incomplete pairing or unapproved season")
    if not np.allclose(d[LABEL],d.close_total-d.open_total) or not np.isfinite(d[PREDICTORS]).all().all():
        raise ValueError("Inconsistent inputs")
    d["week"]=d.date.dt.to_period("W").dt.start_time
    return d.drop(columns="_merge").sort_values(KEY).reset_index(drop=True)

def weight(hist,penalty):
    # Minimize prior sum squared error with a quadratic penalty toward 50/50.
    gap=(hist.team-hist.G).to_numpy()
    return np.clip((gap@(hist[LABEL]-hist.G).to_numpy()+.5*penalty)/(gap@gap+penalty),0,1)

def confidence(hist,values,col):
    # Probability of correct direction conditional on movement, smoothed by forecast size.
    cut=[.25,.5,.75,1,1.5,2,3]
    moved=hist[LABEL].to_numpy()!=0
    k=np.digitize(abs(hist[col].to_numpy()[moved]),cut)
    n=np.bincount(k,minlength=8)
    hit=np.bincount(k,(hist[col].to_numpy()[moved]*hist[LABEL].to_numpy()[moved]>0)*1.,minlength=8)
    return ((hit+30)/(n+60))[np.digitize(abs(values),cut)]

def hinge(x):
    return np.column_stack([np.ones(len(x)),np.maximum(x.G,0),np.minimum(x.G,0),
                            np.maximum(x.team,0),np.minimum(x.team,0)])
def sides(hist,x):
    # Estimate E[positive part] and E[negative part] separately on ALL eligible rows.
    a=hinge(hist)
    y=hist[LABEL].to_numpy()
    target=np.stack([y.clip(min=0),(-y).clip(min=0)],axis=1)
    prior=np.array([[.8,.8],[.35,-.15],[.15,-.35],[.35,-.15],[.15,-.35]])
    coefs=np.linalg.solve(a.T@a+150*np.eye(5),a.T@target+150*prior)
    return (hinge(x)@coefs).clip(min=0).T

def distribution(hist,x):
    # Locally weighted probability mass for each half-point outcome, smoothed
    # toward a discretized normal. No conditioning on the closing strike.
    m=x.team.to_numpy()
    cut=ndtr((GRID[None,:-1]+.25-m[:,None])/2.3)
    base=np.diff(cut,axis=1,prepend=0.,append=1.)
    if hist.empty:return base
    w=np.exp(-.5*((m[:,None]-hist.team.to_numpy()[None,:])/.38)**2)
    w*=np.where(x.open_total.to_numpy()[:,None]%1==hist.open_total.to_numpy()[None,:]%1,1.,.25)
    k=np.rint(2*(hist[LABEL].to_numpy()-GRID[0])).astype(int).clip(0,len(GRID)-1)
    mat=csr_matrix((np.ones(len(k)),(np.arange(len(k)),k)),shape=(len(k),len(GRID)))
    return (mat.T.dot(w.T).T+60*base)/(w.sum(axis=1,keepdims=True)+60)

def predict_week(x,past,prior):
    # x deliberately excludes labels, score, and closing fields.
    if list(x.columns)!=PREDICTORS:raise ValueError("Unexpected predictor")
    g=x.G.to_numpy()
    v=x.team.to_numpy()
    a=(g+v)/2
    recent=past.tail(1400)
    b=weight(prior,100)
    h=weight(recent,80)
    c3=confidence(past,g,"G")
    c4=confidence(past,v,"team")
    f3=np.maximum(.025,c3-.5)
    f4=np.maximum(.025,c4-.5)
    up,dn=sides(recent,x)
    pmf=distribution(recent,x)
    j=pmf@GRID
    tolerance=float(np.quantile(abs(past.G-past.team),.75)) if len(past)>=200 else .5
    same=g*v>0
    preds=[g,v,a,g+b*(v-g),a,g,v,(g*f3+v*f4)/(f3+f4),up-dn,g+h*(v-g),a,j]
    signals=[abs(p)>=1 for p in preds]
    signals[4]=same & signals[0] & signals[1]
    signals[5]=same & signals[0]
    signals[6]=same & signals[1]
    signals[10]=signals[2] & same & (abs(g-v)<=tolerance)
    info=dict(wB=b,wH=h,gap75=tolerance,conf3=c3,conf4=c4,up_part=up,down_part=dn,
              p_up=pmf[:,GRID>0].sum(1),p_down=pmf[:,GRID<0].sum(1),p_flat=pmf[:,GRID==0].ravel(),
              p_two=pmf[:,abs(GRID)>=2].sum(1),p_abs1=pmf[:,abs(GRID)>=1].sum(1))
    for name,pick,call in zip(NAMES,preds,signals):
        info[name]=pick
        info[name+"_take"]=call
    return pd.DataFrame(info,index=x.index),pmf

def walk(d,gap=7):
    out=[]
    pmfs=[]
    # Each book is its own experiment. V4 upstream already uses a seven-day embargo.
    for book,b in d.groupby("book"):
        for (season,week),x in b.groupby(["season","week"]):
            past=b.loc[b.date<week-pd.Timedelta(days=gap),PREDICTORS+[LABEL,"date","season"]]
            prior=past[past.season<season]
            p,pmf=predict_week(x[PREDICTORS],past,prior)
            p["history_end"]=pd.Series(past.date.max(),index=p.index,dtype="datetime64[ns]")
            p["n_train"]=len(past)
            p["n_previous_seasons"]=len(prior)
            out.append(p)
            pmfs.append(pmf)
    z=pd.concat(out)
    if not z.index.equals(d.index):raise ValueError("Panel must be in book/season/date/row order")
    r=d.join(z)
    return r,np.vstack(pmfs)

def tier(r):
    r=r.copy()
    r["tier"]="unrated"
    r["confidence"]=np.where(r.V5J>0,r.p_up,r.p_down)
    boundaries=[]
    for (book,season),x in r.groupby(["book","season"]):
        past=r.loc[(r.book==book)&(r.season<season),"confidence"]
        if len(past)<500:continue
        bins=np.quantile(past,[.50,.75,.90,.975])
        r.loc[x.index,"tier"]=np.array(TIERS)[np.digitize(x.confidence,bins)]
        boundaries.append([book,season,len(past),*bins])
    return r,pd.DataFrame(boundaries,columns=["book","season","prior","weak","moderate","strong","highest"])

def run():
    OUT.mkdir(exist_ok=True)
    r,pmf=walk(load())
    r,cuts=tier(r)
    cuts.to_csv(OUT/"thresholds.csv",index=False)
    r.to_parquet(OUT/"predictions.parquet",index=False)
    np.savez_compressed(OUT/"movement.npz",grid=GRID,pmf=pmf,rowid=r.rowid.to_numpy(),
                        book=r.book.to_numpy(dtype="U16"),season=r.season.to_numpy())
    r[["book","season","week","history_end","n_train","n_previous_seasons","wB","wH","gap75"]].drop_duplicates().to_csv(OUT/"training.csv",index=False)
if __name__=="__main__":run()
