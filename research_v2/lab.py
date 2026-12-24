"""Architecture bake-off and marginal feature tests. All scores are research, never holdout."""
import os
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import sparse, stats
from sklearn.preprocessing import SplineTransformer, OneHotEncoder
from sklearn.linear_model import Ridge, ElasticNet, Lasso, LogisticRegression
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from .features import design, KEY
from .context import extra
from .history import ROOT

# A positive ablation contribution means including the block lowered squared error.
REMOVE = dict(tempo="tempo_gap tempo tempo_interaction", adjusted="strength_gap strength efficiency",
              neutral="neutral", shooting="off3 off2 defense3 ft", turnover="turnovers forced steals match_turnovers",
              glass="allow_reb offensive_reb match_offensive_reb", foul="allow_ft ftr foul match_ftr",
              three_rate="threes allow3 three_gap match_threes", matchups="match_offensive_reb match_ftr match_turnovers match_threes",
              early="early", defense="defense3 steals blocks allow_ft forced allow3 allow_reb foul",
              raw_pace="pace", scoring="points allowed", environment="league_total")
ADD = dict(schedule="rest rest_gap busy", recent_ewm="form", sos="sos", margin="momentum",
           prior_ot="overtime", efg="efg", shooting_variance="variance", close_fta_proxy="ft_close",
           home_strength="home_strength", conference="conf tourney", elo="elo_sum elo_gap",
           distance="campus_km known_trip", zone="tz known_trip", trip="campus_km tz known_trip")


def load_design(root=ROOT):
    src = Path(root)/"data/processed"
    g=pd.read_parquet(src/"games.parquet")
    p=pd.read_parquet(src/"p2_games.parquet")
    g=g.merge(p[KEY+["venue_city","venue_state","t1_conf","t2_conf","majors","open_total"]],
              how="left",on=KEY,validate="1:1")
    x,_=design(g)
    ex=extra(g)
    ok=(g.season>=2016) & g.close_total.notna()
    return [d[ok].reset_index(drop=True) for d in (g,x,ex)]


def ridge(a,b,y,pen=.2):
    return Ridge(alpha=pen*len(a)).fit(a,y).predict(b)


def bh(p):
    p=np.asarray(p)
    order=np.argsort(p)
    q=np.empty_like(p)
    q[order]=np.minimum(1,np.minimum.accumulate((p[order]*len(p)/np.arange(1,len(p)+1))[::-1])[::-1])
    return q


def paired(values,dates):
    dat=pd.DataFrame({"v":np.asarray(values),"day":np.asarray(dates)})
    dat=dat.dropna()
    s=dat.groupby("day").v.agg(["sum","size"])
    point=dat.v.mean()
    se=np.sqrt(np.square(s["sum"]-point*s["size"]).sum()*len(s)/max(1,len(s)-1))/len(dat)
    p=2*stats.t.sf(abs(point)/se,len(s)-1) if se>0 else 1.
    return dict(n=len(dat),gain=point,lo=point-1.96*se,hi=point+1.96*se,p=p)


def fit(g,x,ex):
    from catboost import CatBoostRegressor
    from xgboost import XGBRegressor
    from lightgbm import LGBMRegressor
    y=g.total.astype(float)-g.close_total
    ans=g[KEY+["date","total","close_total"]].copy()
    delta=pd.DataFrame(index=g.index)
    for year in range(2018,2027):
        print("Lab",year,flush=True)
        tr, te = g.season<year,g.season==year
        z=pd.concat([x,ex],axis=1)
        z=((z-z[tr].mean())/z[tr].std().replace(0,1)).clip(-5,5)
        a,b=z.loc[tr,x.columns],z.loc[te,x.columns]
        yt=y[tr]; out={}
        out["core"]=ridge(a,b,yt)
        out["zero"]=np.zeros(te.sum())
        out["mean"]=np.repeat(yt.mean(),te.sum())
        recent=tr & (g.season>=year-3)
        zr=((x-x[recent].mean())/x[recent].std().replace(0,1)).clip(-5,5)
        out["rolling3"]=ridge(zr[recent],zr[te],y[recent])
        out["expanded"]=ridge(z[tr],z[te],yt)
        for key,fields in REMOVE.items():
            use=x.columns.difference(fields.split())
            r=ridge(a[use],b[use],yt)
            delta.loc[te,"retain_"+key]=(y[te]-r)**2-(y[te]-out["core"])**2
        for key,fields in ADD.items():
            use=list(x)+fields.split()
            r=ridge(z.loc[tr,use],z.loc[te,use],yt)
            delta.loc[te,"add_"+key]=(y[te]-out["core"])**2-(y[te]-r)**2
        for name,reg in [
            ("lasso",Lasso(alpha=.1)),("elastic",ElasticNet(alpha=.15,l1_ratio=.5)),
            ("xgb",XGBRegressor(n_estimators=90,max_depth=3,learning_rate=.04,reg_lambda=20,
                               min_child_weight=100,subsample=.85,n_jobs=2,random_state=17)),
            ("lgb",LGBMRegressor(n_estimators=90,num_leaves=7,min_child_samples=150,learning_rate=.04,
                                reg_lambda=20,verbose=-1,random_state=17,n_jobs=2)),
            ("cat",CatBoostRegressor(iterations=110,depth=4,learning_rate=.04,l2_leaf_reg=20,thread_count=2,
                                     verbose=False,allow_writing_files=False,random_seed=17))]:
            out[name]=reg.fit(a,yt).predict(b)
        spl=SplineTransformer(n_knots=4,degree=2,include_bias=False)
        out["additive"]=ridge(spl.fit_transform(a),spl.transform(b),yt,.015)
        # Gaussian team intercepts + Gaussian fixed-effect priors. Posterior mean via penalized LS.
        enc=OneHotEncoder(handle_unknown="ignore").fit(pd.concat([g.team1[tr],g.team2[tr]]).to_numpy()[:,None])
        def mix(f,mask):
            t=sum(enc.transform(g.loc[mask,c].to_numpy()[:,None]) for c in ["team1","team2"])
            return sparse.hstack([sparse.csr_matrix(f.to_numpy())/np.sqrt(.2*len(a)),t/np.sqrt(100)],format="csr")
        out["hierarchical"]=Ridge(alpha=1,solver="lsqr",tol=1e-7).fit(mix(a,tr),yt).predict(mix(b,te))
        for q in [.1,.5,.9]:
            reg=HistGradientBoostingRegressor(loss="quantile",quantile=q,max_iter=65,learning_rate=.05,
                           max_leaf_nodes=7,min_samples_leaf=140,early_stopping=False,random_state=17)
            out[f"q{int(q*100)}"]=reg.fit(a,yt).predict(b)
        # Separately model full-game possessions (OT-inclusive) and combined points/possession.
        pp=ridge(a,b,g.poss[tr],.01)
        eff=ridge(a,b,g.total[tr]/g.poss[tr],.01)
        ans.loc[te,"poss_hat"]=pp
        ans.loc[te,"eff_hat"]=eff
        out["possessions"]=pp*eff-g.close_total[te].to_numpy()
        out["standalone"]=ridge(a,b,g.total[tr],.01)-g.close_total[te].to_numpy()
        out["blend"]=(out["core"]+out["elastic"]+out["cat"])/3
        for k,v in out.items():
            ans.loc[te,k]=np.asarray(v)
        cols=["core","elastic","cat","lgb","xgb","standalone"]
        old=tr & ans.core.notna()
        if old.sum()>0:
            ans.loc[te,"stack"]=ridge(ans.loc[old,cols],ans.loc[te,cols],y[old],.1)
        # Conditional OT risk is a separate outcome, never an observed covariate.
        ot=LogisticRegression(C=.02,max_iter=300).fit(a,g.overtimes[tr].gt(0))
        ans.loc[te,"ot_p"]=ot.predict_proba(b)[:,1]
        ans.loc[te,"ot_base"]=g.overtimes[tr].gt(0).mean()
    return ans,delta


def run_lab(folder,root=ROOT):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    with threadpool_limits(limits=1):
        g,x,ex=load_design(root)
        ans,delta=fit(g,x,ex)
    use=g.season>=2019
    d=ans[use].copy()
    y=d.total-d.close_total
    metrics=[]
    cols=[k for k in d if k not in KEY+["date","total","close_total","poss_hat","eff_hat","ot_p","ot_base","q10","q90"]]
    for k in cols:
        err=d[k]-y
        diff=y**2-err**2
        metrics.append(dict(model=k,mae=err.abs().mean(),rmse=np.sqrt((err**2).mean()),bias=err.mean(),
                            better_seasons=int((diff.groupby(d.season).mean()>0).sum()),**paired(diff,d.date)))
    def table(rows,name):
        t=pd.DataFrame(rows)
        t["bh_q"]=bh(t.p)
        t.sort_values("gain",ascending=False).to_csv(folder/name,index=False)
    table(metrics,"architectures.csv")
    ab=[]
    for col in delta:
        v=delta.loc[use,col]
        ab.append(dict(block=col,better_seasons=int((v.groupby(d.season).mean()>0).sum()),**paired(v,d.date)))
    table(ab,"ablation.csv")
    d.to_parquet(folder/"architecture_oos.parquet",index=False)
    byyear=[]
    for yr,sub in d.groupby("season"):
        yy=sub.total-sub.close_total
        for name in cols:
            err=sub[name]-yy
            byyear.append(dict(year=yr,method=name,n=len(err),mae=err.abs().mean(),rmse=np.sqrt((err**2).mean()),bias=err.mean()))
    pd.DataFrame(byyear).to_csv(folder/"architectures_by_season.csv",index=False)
    diagnosed=dict(n=len(d),interval80=y.between(d.q10,d.q90).mean(),width=(d.q90-d.q10).mean(),
        crossed=(d.q10>d.q90).sum(),ot_brier=((d.ot_p-g.overtimes[use].gt(0))**2).mean(),
        ot_naive=((d.ot_base-g.overtimes[use].gt(0))**2).mean(),poss_mae=(g.poss[use]-d.poss_hat).abs().mean(),
        ppp_mae=(g.total[use]/g.poss[use]-d.eff_hat).abs().mean(),trip_coverage=ex.known_trip[use].mean())
    pd.DataFrame([diagnosed]).to_csv(folder/"secondary.csv",index=False)


if __name__=="__main__":
    run_lab("work/lab")

