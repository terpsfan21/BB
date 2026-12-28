"""Paired chronological evaluations of frozen historical forecasts."""
from pathlib import Path
import numpy as np
import pandas as pd
from research_v5 import execution as ex
from .model import OUT,KEY,Y,MODELS,VARIANTS

def block(measures,d,boot):
    weeks,draws=boot
    x=pd.DataFrame(measures,index=d.index)
    x["n"]=1.
    b=x.groupby(d.week).sum().reindex(weeks,fill_value=0)
    v=draws@b.to_numpy()
    means=np.divide(v[:,:-1],v[:,[-1]],out=np.full_like(v[:,:-1],np.nan),where=v[:,[-1]]>0)
    return x.iloc[:,:-1].mean().to_dict(),dict(zip(measures,means.T))

def details(d,k):
    p=d[k]
    y=d[Y]
    a=y>0
    b=y<0
    return dict(n=len(d),weeks=d.week.nunique(),mae=(p-y).abs().mean(),bias=(p-y).mean(),
          rmse=np.sqrt(((p-y)**2).mean()),correct=(p*y>0).sum(),moving=(y!=0).sum(),
          sign=(p[y!=0]*y[y!=0]>0).mean(),ahead=(p*y>0).mean(),
          bal=((p[a]>0).mean()+(p[b]<0).mean())*.5)

def comparison(d,k,ref,boot):
    y=d[Y]
    base=(d[ref]-y).abs()-(d[k]-y).abs()
    x,b=block({"gain":base,"favorable_gain":(d[k]*y>0)*1.-(d[ref]*y>0)*1.},d,boot)
    ok=y.ne(0)
    s,z=block({"sign_gain":(d.loc[ok,k]*y[ok]>0)*1.-(d.loc[ok,ref]*y[ok]>0)*1.},d.loc[ok],boot)
    return {**x,**s},{**b,**z}

def select(d,k,rule):
    p=d[k].abs()
    if rule=="one":return p.ge(1)
    if rule=="trailing80":
        # Only previously issued forecasts. No evaluation-week rankings.
        return p.ge(d["lag80_"+k])
    if rule!="top20":raise ValueError(rule)
    # Ex-post diagnostic. Same count each week, deterministic ties by rowid.
    order=d.assign(mag=p).sort_values(["week","mag","rowid"],ascending=[True,False,True])
    r=order.groupby("week").cumcount()
    return (r<np.ceil(order.groupby("week").rowid.transform("size")/5)).reindex(d.index)

def trailing(g):
    g=g.sort_values(["date","rowid"]).copy()
    columns=list(MODELS[1:])
    for monday,w in g.groupby("week"):
        hist=g.loc[g.date<monday-pd.Timedelta(days=7),columns].tail(1100).abs()
        for name in columns:
            g.loc[w.index,"lag80_"+name]=float(hist[name].quantile(.8)) if len(hist)>=200 else 1.
    return g

def evaluate():
    d=pd.read_parquet(OUT/"panel.parquet")
    d["team"]=d.V4
    for sd in (15,17,19):d[f"mu{sd}"]=ex.fair_mean(d.close_total,d.over_odds,d.under_odds,sd)
    for lag in (14,21):
        q=pd.read_parquet(OUT/f"delay{lag}.parquet")
        d=d.merge(q.rename(columns={"V4":"V4_"+str(lag),"V6C":"V6C_"+str(lag)}),on=KEY,validate="1:1",how="left")
    scores=[];signals=[];contrasts=[];stress=[];splits=[];weekly=[];economics=[]
    all_diff={};all_econ={};thresholds=[]
    for (book,season),g in d.groupby(["book","season"]):
        meta=dict(book=book,season=season)
        g=trailing(g)
        thresholds.append(g[["week","season","book"]+[c for c in g if c.startswith("lag80_")]].drop_duplicates())
        boot=ex.bootstrap(g)
        y=g[Y]
        for name in MODELS:
            scores.append(dict(**meta,model=name,**details(g,name)))
        for k,ref in ([(k,"V4") for k in MODELS if k!="V4"]+
                      [("V6C",j) for j in ("V3","V4_archive","V5J","V6B","V6P")]+
                      [("V6C_14","V4_14"),("V6C_21","V4_21"),("V6C_14","V4"),("V6C_21","V4")]):
            obs,samps=comparison(g,k,ref,boot)
            all_diff[book,season,k,ref]=obs,samps
            contrasts.append(dict(**meta,model=k,reference=ref,**obs,**ex.intervals(samps)))
        for rule in ("one","top20","trailing80"):
            grades={}
            for k in MODELS[1:]:
                sub=g.loc[select(g,k,rule)]
                z=ex.grade(sub,sub[k])
                stats,b=ex.summarize(g,z,boot)
                grades[k]=stats,b
                signals.append(dict(**meta,rule=rule,model=k,**stats))
                if k not in ("V3","V4","V5J","V6C"):continue
                for drift in (0,.5,1,1.5,2):
                    for price in (None,-115):
                        trial=ex.grade(sub,sub[k],drift,price)
                        est,sim=ex.metrics(trial,boot)
                        stress.append(dict(**meta,rule=rule,model=k,drift=drift,price=price or "listed",n=len(sub),
                                         **est,**ex.intervals({f:sim[f] for f in ("roi","clv","price_clv")})))
            for ref in ("V4","V3","V5J"):
                obs,samp=grades["V6C"]
                bench,bs=grades[ref]
                vals={f:obs[f]-bench[f] for f in ("accuracy","clv","roi","price_clv","units")}
                draws={f:samp[f]-bs[f] for f in vals}
                all_econ[book,season,rule,ref]=vals,draws
                economics.append(dict(**meta,rule=rule,reference=ref,**vals,**ex.intervals(draws)))
        for wk,sub in g.groupby("week"):
            game_loss=(sub.V4-sub[Y]).abs()-(sub.V6C-sub[Y]).abs()
            r=(g.V4-y).abs()-(g.V6C-y).abs()
            weekly.append(dict(**meta,week=wk,n=len(sub),mae_gain=game_loss.mean(),
                           omit_week_gain=r[g.week!=wk].mean(),v4=abs(sub.V4-sub[Y]).mean(),v6=abs(sub.V6C-sub[Y]).mean()))
        groups={"november":g.date.dt.month.eq(11),"later":g.date.dt.month.ne(11),
                "equal_price":g.open_over.eq(g.open_under),"asymmetric":g.open_over.ne(g.open_under),
                "consensus_up":(g.V4>0)&(g.V6C>0),"consensus_down":(g.V4<0)&(g.V6C<0),
                "switched":g.V4*g.V6C<0,"both_qualify":(g.V4.abs()>=1)&(g.V6C.abs()>=1),
                "only_v6":(g.V4.abs()<1)&(g.V6C.abs()>=1),"only_v4":(g.V4.abs()>=1)&(g.V6C.abs()<1),
                "no_extreme":y.abs().lt(10),"over_call":g.V6C>0,"under_call":g.V6C<0}
        for label,mask in groups.items():
            if mask.sum()==0:continue
            sub=g[mask]
            for k in ("V4","V6C"):
                z=ex.grade(sub,sub[k])
                splits.append(dict(**meta,subset=label,model=k,**details(sub,k),clv=z.clv.mean(),roi=z.roi.mean()))
    # ex.bootstrap is deterministic. Use independent random permutations before pairing seasons.
    def equal(mapping,target,field):
        for a,b in sorted(set(k[2:] for k in mapping)):
            o1,s1=mapping["DraftKings",2024,a,b]
            o2,s2=mapping["DraftKings",2026,a,b]
            perm=np.random.default_rng(607).permutation(len(next(iter(s1.values()))))
            s={k:(s1[k]+s2[k][perm])/2 for k in s1}
            target.append(dict(book="DraftKings",season="equal",reference=b,**{field:a},
                   **{k:(o1[k]+o2[k])/2 for k in o1},**ex.intervals(s)))
    pd.concat(thresholds).to_csv(OUT/"thresholds.csv",index=False)
    equal(all_diff,contrasts,"model")
    equal(all_econ,economics,"rule")
    for name,rows in [("scores",scores),("signals",signals),("contrasts",contrasts),("economics",economics),
                     ("stress",stress),("splits",splits),("weeks",weekly)]:
        pd.DataFrame(rows).to_csv(OUT/f"{name}.csv",index=False)
if __name__=="__main__":evaluate()
