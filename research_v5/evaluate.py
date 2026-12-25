"""Evaluate the historical panel. All effects are development estimates."""
import numpy as np
import pandas as pd
from .models import NAMES,TIERS,OUT
from . import execution as ex

def holm(p):
    p=np.array(p)
    order=np.argsort(p)
    result=np.empty(len(p))
    result[order]=np.minimum(1,np.maximum.accumulate(p[order]*np.arange(len(p),0,-1)))
    return result

def paired(d,delta,boot):
    wk,draws=boot
    sums=pd.DataFrame({"week":d.week,"value":delta}).groupby("week").value.agg(["sum","size"]).reindex(wk,fill_value=0)
    mu=delta.mean()
    sample=(draws@sums["sum"].to_numpy())/(draws@sums["size"].to_numpy())
    lo,hi=np.quantile(sample,[.025,.975])
    p=(1+np.sum(abs(sample-mu)>=abs(mu)))/(len(draws)+1)
    return dict(gain=mu,lo=lo,hi=hi,p=p)

def bin_calibration(prob,y):
    b=np.minimum(9,(prob*10).astype(int))
    bins=pd.DataFrame(dict(bin=b,p=prob,y=y)).groupby("bin").agg(n=("p","size"),forecast=("p","mean"),actual=("y","mean"))
    return bins.reset_index(),np.average(abs(bins.actual-bins.forecast),weights=bins.n)

def evaluate():
    d=pd.read_parquet(OUT/"predictions.parquet")
    mass=np.load(OUT/"movement.npz")
    grid=mass["grid"]
    if not all(np.array_equal(mass[k],d[k]) for k in ("rowid","book","season")):raise ValueError("PMF misalignment")
    pmf=mass["pmf"]
    for sd in (15,17,19):
        d[f"mu{sd}"]=ex.fair_mean(d.close_total,d.over_odds,d.under_odds,sd)
    full=[];signals=[];tiers=[];cal=[];details=[];locks=[];paired_rows=[];stress=[]
    for (book,season),x in d.groupby(["book","season"]):
        meta=dict(book=book,season=season)
        boot=ex.bootstrap(x)
        y=x.move_actual.to_numpy()
        prev=d[(d.book==book)&(d.season<season)]
        # Outer test season, selection by earlier-season out-of-sample MAE only.
        if len(prev):
            scores={k:(prev[k]-prev.move_actual).abs().mean() for k in NAMES}
            pick=min(scores,key=scores.get)
            locks.append(dict(**meta,prior=len(prev),selected=pick,prior_mae=scores[pick],
                              test_mae=abs(x[pick]-y).mean(),test_gain_v4=abs(x.V4-y).mean()-abs(x[pick]-y).mean()))
        signal_stats={}
        for k in NAMES:
            pred=x[k].to_numpy()
            loss=abs(y-pred)
            gain=paired(x,abs(y-x.V4)-loss,boot)
            moved=y!=0
            full.append(dict(**meta,model=k,games=len(x),mae=loss.mean(),zero=abs(y).mean(),rmse=np.sqrt(np.mean(loss**2)),
                       sign=np.mean((pred*y)[moved]>0),balanced=.5*((pred[y>0]>0).mean()+(pred[y<0]<0).mean()),
                       bias=np.mean(pred-y),**gain))
            m=x[k+"_take"]
            z=ex.grade(x[m],x.loc[m,k])
            s,b=ex.summarize(x,z,boot)
            signals.append(dict(**meta,model=k,**s))
            signal_stats[k]=(s,b)
            for drift in (0,.5,1,1.5,2):
                entry=x.loc[m,"open_total"].to_numpy()+drift*z.side.to_numpy()
                result=np.sign((x.loc[m,"total"].to_numpy()-entry)*z.side.to_numpy())
                for price in ("listed",-110,-115,-120):
                    pay=ex.pay(np.where(z.side>0,x.loc[m,"open_over"],x.loc[m,"open_under"]) if price=="listed" else price)
                    ret=np.where(result>0,pay,result)
                    stress.append(dict(**meta,model=k,drift=drift,price=price,n=len(z),clv=z.clv.mean()-drift,
                                       roi=ret.mean(),net=ret.sum(),pushes=(ret==0).sum()))
        for model in NAMES[2:]:
            obs,bs=signal_stats[model]
            for base in ("V3","V4"):
                o,b=signal_stats[base]
                keys=("clv","roi","accuracy","price_clv","balanced","units")
                diff={k:obs[k]-o[k] for k in keys}
                diffs={k:bs[k]-b[k] for k in keys}
                paired_rows.append(dict(**meta,model=model,base=base,**diff,**ex.intervals(diffs)))
        for label in TIERS:
            sub=x[x.tier==label]
            if sub.empty:continue
            z=ex.grade(sub,sub.V5J)
            s,_=ex.summarize(x,z,boot)
            tiers.append(dict(**meta,tier=label,predicted=sub.confidence.mean(),**s))
        mass_x=pmf[x.index]
        idx=np.searchsorted(grid,y)
        if not np.array_equal(grid[idx],y):raise ValueError("Unknown movement")
        all_loss=-np.log(np.maximum(1e-100,mass_x[np.arange(len(x)),idx]))
        crps=.5*((mass_x.cumsum(1)-(grid[None,:]>=y[:,None]))**2).sum(axis=1)
        for key,prob,outcome in [("up",x.p_up,y>0),("down",x.p_down,y<0),("flat",x.p_flat,y==0),
                                ("two",x.p_two,abs(y)>=2),("one",x.p_abs1,abs(y)>=1),
                                ("called_direction",x.confidence,(x.V5J*y)>0)]:
            p=prob.to_numpy()
            bins,ece=bin_calibration(p,outcome)
            details.append(bins.assign(book=book,season=season,target=key))
            cal.append(dict(**meta,target=key,n=len(x),forecast=p.mean(),actual=outcome.mean(),brier=((p-outcome)**2).mean(),
                        ece10=ece,pmf_log_loss=all_loss.mean(),crps=crps.mean()))
    scores=pd.DataFrame(full)
    # Joint family of 50 model/book-season comparisons vs V4, including duplicates.
    m=scores.model.str.startswith("V5")
    scores.loc[m,"holm"]=holm(scores.loc[m,"p"])
    scores.to_csv(OUT/"forecasts.csv",index=False)
    for name,rows in [("signals",signals),("pairs",paired_rows),("calibration",cal),("tiers",tiers),
                      ("selection",locks),("stress",stress)]:
        pd.DataFrame(rows).to_csv(OUT/(name+".csv"),index=False)
    pd.concat(details).to_csv(OUT/"calibration_bins.csv",index=False)

if __name__=="__main__":evaluate()
