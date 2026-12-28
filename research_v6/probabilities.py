"""Exploratory probability and confidence diagnostics. No current-week grading fields."""
import pandas as pd
import numpy as np
from scipy.special import stdtr
from .model import OUT,Y,KEY
from .score import block
from research_v5.execution import bootstrap,intervals

def tails(mu,sd,integer,cut):
    # For each grid, threshold is the midpoint below the first attainable move >= cut.
    x=np.ceil(cut)-.5
    z=np.ceil(cut-.5)
    return integer*stdtr(7,(mu-x)/sd)+(1-integer)*stdtr(7,(mu-z)/sd)

def forecast(h,q):
    if list(q)!=["V6C","open_total"]:raise ValueError("Predictors only")
    mu=q.V6C.to_numpy()
    out=pd.DataFrame(index=q.index)
    err=(h[Y]-h.V6C).clip(-7,7)
    # A pooled prior of 120 observations at 2.3 points SD.
    sd=np.sqrt((np.square(err).sum()+120*2.3**2)/(len(err)+120))*np.sqrt(5/7)
    frac=np.empty(len(q))
    for f in (0,.5):
        sub=h.loc[(h.open_total%1)==f,Y]
        frac[q.open_total%1==f]=((sub%1==0).sum()+40)/(len(sub)+60)
    if not np.isin(q.open_total%1,[0,.5]).all():raise ValueError("Unrecognized opening grid")
    for cut in (.5,1,2,3,5):
        out[f"up{cut}"]=tails(mu,sd,frac,cut)
        out[f"down{cut}"]=tails(-mu,sd,frac,cut)
        out[f"abs{cut}"]=out[f"up{cut}"]+out[f"down{cut}"]
    out["flat"]=1-out["abs0.5"]
    out["called"]=np.where(mu>0,out["up0.5"],out["down0.5"])
    return out

def probability_walk(d):
    pred=[]
    for _,g in d.groupby(["book","season"]):
        g=g.sort_values(["date","rowid"])
        for mon,sub in g.groupby("week"):
            h=g[g.date<mon-pd.Timedelta(days=7)].tail(1100)
            pred.append(forecast(h,sub[["V6C","open_total"]]))
    return pd.concat(pred).reindex(d.index)

def run():
    d=pd.read_parquet(OUT/"panel.parquet")
    r=probability_walk(d)
    cal=[];summary=[]
    d[KEY].join(r).to_parquet(OUT/"probabilities.parquet",index=False)
    for (book,season),g in d.groupby(["book","season"]):
        y=g[Y];p=r.loc[g.index];boot=bootstrap(g)
        outcomes={"flat":y==0}
        for c in (.5,1,2,3,5):
            outcomes[f"up{c}"]=y>=c
            outcomes[f"down{c}"]=y<=-c
            outcomes[f"abs{c}"]=y.abs()>=c
        base={"up0.5":g.p_up,"down0.5":g.p_down,"flat":g.p_flat,"abs2":g.p_two}
        for name,obs in outcomes.items():
            prob=p[name]
            brier=(prob-obs.astype(float))**2
            comp={}
            if name in base:
                old=(base[name]-obs.astype(float))**2
                point,dist=block({"gain":old-brier},g,boot)
                comp=dict(v5j=old.mean(),**point,**intervals(dist))
            summary.append(dict(book=book,season=season,event=name,forecast=prob.mean(),
                                actual=obs.mean(),brier=brier.mean(),**comp))
        for label,lo,hi in [("<50%",0,.5),("50-60%",.5,.6),("60-70%",.6,.7),("70-80%",.7,.8),("80%+",.8,1.01)]:
            mask=(p.called>=lo)&(p.called<hi)
            if not mask.any():continue
            signed=(np.sign(g.V6C)*y)[mask]
            point,dist=block({"ahead":(signed>0)*1.,"clv":signed},g[mask],boot)
            cal.append(dict(book=book,season=season,band=label,n=len(signed),weeks=g[mask].week.nunique(),
                     predicted=p.called[mask].mean(),correct=(signed>0).sum(),flat=(signed==0).sum(),
                     wrong=(signed<0).sum(),**point,**(intervals(dist) if g[mask].week.nunique()>=5 else {})))
    pd.DataFrame(summary).to_csv(OUT/"brier.csv",index=False)
    pd.DataFrame(cal).to_csv(OUT/"confidence.csv",index=False)
if __name__=="__main__":run()
