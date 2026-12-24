"""Follow-up tests defined after development. These do not change fitted v2."""
import numpy as np
import pandas as pd
from .features import design,movement_design,KEY
from .history import ROOT,M
from .lab import ridge,paired,bh,REMOVE
from .evaluate import boot
from frozen.v1.features import model_features


def challenge(out,root=ROOT):
    path=root/"data/processed"
    g=pd.read_parquet(path/"games.parquet")
    g=g[g.season.between(2016,2026)].reset_index(drop=True)
    g=g.merge(pd.read_parquet(path/"p2_games.parquet")[KEY+["open_total"]],on=KEY,validate="1:1")
    x,_=design(g)
    mv=movement_design(x,g.open_total)
    styles=list(x.columns[:19])
    ratings="tempo_gap tempo tempo_interaction strength_gap strength efficiency".split()
    blocks={"rating_inputs":ratings+["pace_adjusted_gap"],"opener":["opener","pace_adjusted_gap"],
            "style":styles+[k for k in x if k.startswith("match_")]+["three_gap"],
            "neutral_site":["neutral"],"calendar":["early","league_total","pace_adjusted_gap"],
            "off_efficiency_proxy":["efficiency","pace_adjusted_gap"],"tempo_family":["tempo_gap","tempo_interaction","tempo","pace_adjusted_gap"]}
    blocks["no_team_factors"]=[k for k in mv if k not in ["opener","league_total","early","neutral"]]
    # Coach continuity prior uses the previous season's first listed coach and this season's first (known after a prior
    # D1 game). The archive cannot identify midseason staff changes.
    parts=[]
    for i in [1,2]:
        parts.append(pd.DataFrame(dict(season=g.season,date=g.date,team=g[f"team{i}"],coach=g[f"t{i}_coach"])))
    z=pd.concat(parts,ignore_index=True)
    prev=z.dropna().sort_values("date").drop_duplicates(["season","team"],keep="last")
    prev=prev.assign(season=prev.season+1).drop(columns="date").rename(columns={"coach":"former"})
    daily=z.sort_values("date").drop_duplicates(["season","team","date"])
    daily["lag"]=daily.groupby(["season","team"]).coach.shift()
    z=z.merge(daily.drop(columns="coach"),how="left",validate="m:1").merge(prev,how="left",validate="m:1")
    change=(z.former.notna()&z.lag.notna()&z.lag.ne(z.former)).astype(int)
    x["coach_lag"]=change.iloc[:len(g)].to_numpy()+change.iloc[len(g):].to_numpy()
    err=g.total-g.close_total
    move=g.close_total-g.open_total
    scores=[]
    deltas=pd.DataFrame(index=g.index)
    for yr in range(2019,2027):
        tr,te=(g.season<yr)&move.notna(), (g.season==yr)&move.notna()
        if te.any():
            v=((mv-mv[tr].mean())/mv[tr].std()).clip(-5,5)
            def loss(drop):
                f=v.drop(columns=drop)
                return (ridge(f[tr],f[te],move[tr],.002)-move[te]).abs()
            ref=loss([])
            for name,columns in blocks.items():
                deltas.loc[te,"movement_"+name]=loss(columns)-ref
        tr,te=(g.season<yr)&err.notna(),(g.season==yr)&err.notna()
        v=((x-x[tr].mean())/x[tr].std()).clip(-5,5)
        def err2(f):
            return (ridge(f[tr],f[te],err[tr]) - err[te])**2
        base=err2(v.drop(columns="coach_lag"))
        deltas.loc[te,"add_lagged_coach"]=base-err2(v)
        deltas.loc[te,"retain_all_ratings"]=err2(v.drop(columns=ratings+["coach_lag"]))-base
    for k in deltas:
        ok=deltas[k].notna()
        scores.append(dict(test=k,loss="MAE" if k.startswith("movement") else "MSE",
                      seasons_better=int((deltas[k].groupby(g.season).mean()>0).sum()),**paired(deltas[k][ok],g.date[ok])))
    scores=pd.DataFrame(scores)
    scores["bh_q"]=bh(scores.p)
    scores.to_csv(out/"followup.csv",index=False)
    hist=g[g.pre_total.notna()&g.pre_poss_stored.notna()]
    f=model_features(hist,M["lgm"]).dropna()
    f=f[hist.close_total.reindex(f.index).notna()].astype(float)
    cor=f.corr().abs()
    cor.where(np.triu(np.ones(cor.shape),1).astype(bool)).stack().sort_values(ascending=False).head(30).rename("abs_corr").to_csv(out/"correlations.csv")
    m=pd.DataFrame(dict(eligible=g.close_total.notna(),open_seen=g.open_total.notna(),season=g.season,
        snapshot_ok=(g.t1_tm_asof.eq(g.date-pd.Timedelta(days=1))&g.t2_tm_asof.eq(g.date-pd.Timedelta(days=1)))))
    m.groupby("season").agg(games=("eligible","size"),closed=("eligible","sum"),opened=("open_seen","sum"),
        valid_snapshots=("snapshot_ok","sum")).to_csv(out/"coverage.csv")



def pbp(out,root=ROOT):
    """Restricted exploratory sample. Lagged late scoring is only a proxy for late fouling."""
    path=root/"data/processed"
    p=pd.read_parquet(path/"pbp_features_discovery.parquet")
    g=pd.read_parquet(path/"games.parquet")
    g=g[g.season.between(2018,2022)].merge(p.drop(columns="espn_id"),how="left",on=KEY,validate="1:1")
    x,_=design(g)
    blocks={"transition":["trans_off","trans_def","trans_match","steal_start"],
            "late_scoring":["late2","h2_share"],"stall":["stall"],
            "garbage_time":["garb_ppp","garb_pace"],"poss_length":["apl_off","apl_def"]}
    both=pd.concat([g[["date","team1"]].rename(columns={"team1":"team"}),
                    g[["date","team2"]].rename(columns={"team2":"team"})])
    dup=both[both.duplicated(keep=False)]
    ambiguous=g.date.isin(dup.date)
    ans=[]
    for name,cols in blocks.items():
        y=g.total-g.close_total
        good=g[cols].notna().all(axis=1)&y.notna()&~ambiguous
        d=pd.concat([x,g[cols]],axis=1)
        gain=pd.Series(np.nan,index=g.index)
        for yr in [2020,2021,2022]:
            tr=(g.season<yr)&good
            te=(g.season==yr)&good
            z=((d-d[tr].mean())/d[tr].std().replace(0.,1.)).clip(-5,5)
            base=ridge(z.loc[tr,x.columns],z.loc[te,x.columns],y[tr])
            full=ridge(z[tr],z[te],y[tr])
            gain.loc[te]=(base-y[te])**2-(full-y[te])**2
        ans.append(dict(feature=name,**paired(gain,g.date)))
    table=pd.DataFrame(ans)
    table["bh_q"]=bh(table.p)
    table.to_csv(out/"pbp.csv",index=False)
