"""Independent replication. Outputs only aggregates. Does not write to data or frozen/.

Run at repository root: python -m research_v2.independent.verify
Add --lines PATH for the optional private CBBD event matching sensitivity.
"""
from pathlib import Path
import argparse
import json
import hashlib
import ast
import numpy as np
import pandas as pd
from scipy.linalg import svd
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from frozen.v1.features import model_features
from research_v2.features import design

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
KEYS = ["season","muid"]
FWD = ROOT/"data/forward"
RAW = ROOT/"data/processed"
ET = "America/New_York"
END = pd.Timestamp("2026-12-24T12:00:00Z")
PEN = np.array([.002,.01,.05,.2,1.,5.])
M = json.loads((ROOT/"frozen/v1/model.json").read_text())


def csv(name, rows):
    pd.DataFrame(rows).to_csv(OUT/(name+".csv"), index=False, float_format="%.10g")


def inventory(src):
    rec=[]
    for folder in [src/"src",src/"tests",src/"audit",src/"frozen/spread_v1",ROOT/"frozen/v1",
                   src/"scripts",src/".github"]:
        for path in sorted(folder.rglob("*")):
            if path.suffix not in [".py",".sh",".yml"]:
                continue
            txt = path.read_text()
            node = ast.parse(txt) if path.suffix==".py" else None
            rec.append(dict(path=str(path.relative_to(ROOT if path.parent==ROOT/"frozen/v1" else src)),
                            lines=len(txt.splitlines()), functions=sum(isinstance(k, ast.FunctionDef) for k in ast.walk(node)) if node else 0,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    csv("inventory", rec)


def data():
    g = pd.read_parquet(RAW/"games.parquet")
    p = pd.read_parquet(RAW/"p2_games.parquet")[KEYS+["open_total","tip_utc"]]
    g = g.loc[g.season.between(2016,2026)].merge(p, on=KEYS, how="left",validate="1:1")
    pair = g[["t1_pts","t2_pts"]]
    g["collision"] = g.assign(lo=pair.min(axis=1),hi=pair.max(axis=1)).duplicated(["date","lo","hi"], keep=False)
    g["abs_margin"] = (g.t1_pts-g.t2_pts).abs()
    g["archived_error"] = (g.total-g.pre_total).abs()
    date = pd.to_datetime(g.tip_utc, utc=True,format="mixed").dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    g["date_diff"] = date.notna() & date.ne(g.date)
    agg = (g.groupby(["season","collision"]).agg(
        games=("muid","size"), lined=("close_total","count"), with_id=("espn_id","count"),
        date_offset=("date_diff","sum"), OT=("overtimes",lambda s:(s>0).mean()), mean_abs_margin=("abs_margin","mean"),
        torvik_mae=("archived_error","mean")).reset_index())
    csv("coverage", agg)
    return g


def v1(g):
    # Reuse the immutable feature definitions; refit with an analytic LOO smoother
    # rather than importing the original fit, scorer or the lead's baseline.
    d = g[g.pre_total.notna() & g.pre_poss_stored.notna()].copy()
    f = model_features(d,M["lgm"])[M["features"]].astype(float)
    ok = f.notna().all(axis=1) & d.close_total.notna()
    z = (f.loc[ok]-pd.Series(M["mean"]))/pd.Series(M["sd"])
    tab = d.loc[ok, KEYS].assign(recomputed=z @ pd.Series(M["coef"])+M["intercept"]-M["centre"])
    chk = tab.merge(pd.read_parquet(ROOT/"frozen/v1/train_signals.parquet"), on=KEYS,how="outer",validate="1:1")
    assert not chk.isna().any().any() and len(chk)==50297
    discrepancy = np.abs(chk.recomputed-chk.signal_in_sample).max()
    assert discrepancy < 1e-6
    print("Frozen",len(chk),discrepancy,"rank",np.linalg.matrix_rank(z.to_numpy(),tol=.001))
    print("Roster partial",((g.t1_ret_min.isna()^g.t2_ret_min.isna()) & g.close_total.notna()).sum())
    grid = np.logspace(0,4,13)
    rows=[]
    pred = pd.Series(np.nan,index=g.index)
    for s in range(2019,2027):
        train = f[ok & d.season.lt(s)]
        te = f[f.notna().all(axis=1) & d.season.eq(s)]  # include games missing legacy lines
        mu, sd = train.mean(),train.std().replace(0.,1.)
        y = (g.total-g.close_total).loc[train.index].to_numpy(dtype=float)
        n = len(y)
        u,a,vt = svd(((train-mu)/sd).to_numpy(), full_matrices=False)
        uy = u.T@(y-y.mean())
        w = a[:,None]**2/(a[:,None]**2+grid)
        loo = ((y-y.mean())[:,None] - u@(w*uy[:,None]))/(1-1/n-(u*u)@w)
        lam = grid[(loo**2).sum(0).argmin()]
        pred.loc[te.index] = ((te-mu)/sd).to_numpy() @ (vt.T@(a*uy/(a*a+lam)))
        test = g.loc[te.index].assign(signal=pred).dropna(subset=["close_total"])
        for target in ("close","open","published_open"):
            data = test.dropna(subset=["open_total"]) if target!="close" else test
            if target == "published_open":
                data = data[(data.close_total-data.open_total).abs()<=15]
            line = data.close_total if target=="close" else data.open_total
            yhat = line+data.signal
            profit = result(data.total, line, data.signal)
            rows.append(dict(season=s,market=target,alpha=lam,games=len(data),
                             mae=(yhat-data.total).abs().mean(),**stats(profit)))
    csv("legacy_loo",rows)
    return pred


def result(actual, line, signal, over=-110., under=-110.):
    # Zero is a push. PASS and missing tickets are NaN.
    signed = np.sign(signal)
    price = np.where(signal>0,over,under).astype(float)
    payout = np.where(price>0,price/100,100/np.abs(price))
    d = signed*(actual-line)
    return pd.Series(np.where(d>0,payout,np.sign(d)),index=signal.index).where(signal.abs().ge(1.5)&(np.abs(price)>=100))


def stats(p):
    p=p.dropna()
    return dict(w=(p>0).sum(),l=(p<0).sum(),push=(p==0).sum(),net=p.sum(),roi=p.mean())


def predictions(g):
    # Independent tuning and solver for both v2 targets. Reuse only base covariates.
    x,_ = design(g)
    for date in ["2018-12-01","2023-01-06","2025-12-17"]:
        before=g[g.date<=date].copy()
        before.loc[before.date.eq(date),["t1_pts","t2_pts","overtimes","t1_fga","t2_fga","total","close_total"]]=np.nan
        new,_ = design(before)
        assert np.allclose(new.to_numpy(),x.loc[before.index].to_numpy(), atol=1e-10)
    def aug(x, line):
        return x.assign(opener=line,pace_adjusted_gap=line-x.league_total-2.05*x.tempo-.69*x.efficiency)
    targets={"residual":(x,g.total-g.close_total),"drift":(aug(x,g.open_total),g.close_total-g.open_total)}
    info={}
    models={}
    for head,(f,y) in targets.items():
        loss = np.zeros(len(PEN))
        preds=pd.Series(np.nan,index=g.index)
        for s in range(2017,2027):
            keep = y.notna() & g.season.lt(s)
            raw=f[keep]
            mu,sd=raw.mean(), raw.std().replace(0.,1.)
            z = ((raw-mu)/sd).clip(-5,5).to_numpy()
            ytrain=y[keep].to_numpy(float)
            U,A,Vt=svd(z,full_matrices=False)
            coefs=Vt.T@((U.T@(ytrain-ytrain.mean())*A)[:,None]/(A[:,None]**2+len(z)*PEN))
            idx = loss.argmin() if s>2017 else 3
            te = g.season==s
            batch = (((f.loc[te]-mu)/sd).clip(-5.,5.).to_numpy()-z.mean(0))@coefs+ytrain.mean()
            preds.loc[te]=batch[:,idx]
            loss+=np.nansum((batch-y[te].to_numpy()[:,None])**2,axis=0)
            models[head,s]=(mu,sd,z.mean(0),coefs[:,idx],ytrain.mean())
        info[head]=preds
    def reprice(d):
        # Rerun the movement head at a different book's open. No re-estimation.
        y=pd.Series(np.nan,index=d.index)
        for s,dd in d.groupby("season"):
            mu,sd,center,coef,c=models["drift",s]
            ds=aug(x.loc[dd.index],dd.alt_open)
            y.loc[dd.index]=c+(((ds-mu)/sd).clip(-5.,5.).to_numpy()-center)@coef
        return y
    return info, reprice


def normalize(name):
    import re
    return re.sub(r"[^a-z0-9]","",str(name).lower().replace("state","st").replace("saint ","st "))


def event_data(folder):
    rows=[]
    for y in (2024,2025,2026):
        seen=set()
        for path in sorted(folder.glob(str(y)+"*.json")):
            for g in json.loads(path.read_text()):
                if g["gameId"] in seen:
                    continue
                seen.add(g["gameId"])
                event=dict(season=y,id=g["gameId"],tip=g["startDate"],one=g["homeTeam"],two=g["awayTeam"],
                           final=g.get("homeScore")+g.get("awayScore") if g.get("homeScore") is not None and g.get("awayScore") is not None else np.nan)
                for l in g.get("lines") or []:
                    name=l["provider"].replace(" ","").lower()
                    event[name+"_close"]=l.get("overUnder")
                    event[name+"_open"]=l.get("overUnderOpen")
                rows.append(event)
    d=pd.DataFrame(rows)
    d["date"]=pd.to_datetime(d.tip,utc=True,format="mixed").dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    return d


def calendar(d,a,b):
    tab=[]
    for x,y in [(a,b),(b,a)]:
        tab.append(pd.DataFrame({"date":d.date,"team":d[x],"opponent":d[y].map(normalize)}))
    return pd.concat(tab,ignore_index=True)


def match(g, events, season):
    """Learn aliases from LAST year's schedule using game date and opponent only."""
    gg=calendar(g[g.season==season-1],"team1","team2")
    ee=calendar(events[events.season==season-1],"one","two")
    keys=["date","opponent"]
    votes=gg[~gg.duplicated(keys,keep=False)].merge(ee[~ee.duplicated(keys,keep=False)],on=keys,validate="1:1")
    cnt=votes.groupby(["team_x","team_y"]).size().rename("votes").reset_index()
    cnt=cnt[cnt.votes>=4]
    names=cnt[~(cnt.team_x.duplicated(keep=False)|cnt.team_y.duplicated(keep=False))]
    mapping=dict(zip(names.team_y,names.team_x))
    e=events[events.season==season].copy()
    e["a"],e["b"]=e.one.map(mapping),e.two.map(mapping)
    e=e.dropna(subset=["a","b"])
    current=g[g.season==season].copy()
    def pair(a,b):
        return ["|".join(sorted(x)) for x in zip(a,b)]
    e["pair"]=pair(e.a,e.b)
    current["pair"]=pair(current.team1,current.team2)
    idx=["date","pair"]
    current["index0"]=current.index
    return current[~current.duplicated(idx,keep=False)].merge(e[~e.duplicated(idx,keep=False)].drop(columns="season"),
                                                            on=idx,validate="1:1").set_index("index0")


def challenge(g, info, reprice, folder):
    """Secondary masked-line test. Outcome and collision flag are never matching inputs."""
    ev=event_data(folder)
    res=[]
    for yr,book in [(2026,"draftkings"),(2026,"bovada"),(2025,"espnbet")]:
        d=match(g,ev,yr)
        d["alt_open"],d["alt_close"]=d[book+"_open"],d[book+"_close"]
        d=d[d.alt_open.between(80,250)&d.alt_close.between(80,250)].copy()
        d["new_move"]=reprice(d)
        d["raw"]=d.new_move+info["residual"].loc[d.index]
        y=g.total-g.open_total
        prior=info["drift"]+info["residual"]
        sample=(g.season<yr)&y.notna()&prior.notna()&y.ne(0)
        logit=LogisticRegression(tol=1e-10).fit(prior[sample].to_numpy()[:,None],y[sample].gt(0))
        prob=logit.predict_proba(d.raw.to_numpy()[:,None])[:,1]
        d["p"]=prob
        # Same rule as lead. Prices unavailable; -110 is an explicit scenario.
        d["call"]=np.where(abs(prob-.5)>(110/210-.5+.01),np.sign(prob-.5)*2.,0.)
        for group,part in [("omitted",d[d.collision]),("legacy",d[~d.collision & d.close_total.notna()])]:
            change=part.alt_close-part.alt_open
            for model,signal in [("v1",part.signal),("v2",part.call)]:
                subset=part[signal.notna()]
                if not len(subset): continue
                profit=result(subset.total,subset.alt_open,signal.loc[subset.index])
                err=subset.total-subset.alt_open
                delta=change.loc[subset.index]
                f=subset.new_move if model=="v2" else subset.signal
                row = dict(season=yr,book=book,group=group,model=model,games=len(subset),
                    score_disagreements=subset.final.ne(subset.total).sum(),
                    move_corr=delta.corr(f),zero_move_mae=delta.abs().mean(),
                    movement_mae=(delta-subset.new_move).abs().mean() if model=="v2" else np.nan,
                    open_mae=err.abs().mean(),model_mae=(err-(subset.raw if model=="v2" else subset.signal)).abs().mean(),
                    clv_points=(delta*np.sign(signal.loc[subset.index])).where(profit.notna()).mean(),**stats(profit))
                daily=profit.groupby(subset.date).agg(["sum","count"]).to_numpy()
                rng=np.random.default_rng(210736)
                boots=daily[rng.integers(len(daily),size=(5000,len(daily)))].sum(1)
                keep=boots[:,1]>0
                if keep.any():
                    row["roi_low"],row["roi_high"]=np.quantile(boots[keep,0]/boots[keep,1],[.025,.975])
                res.append(row)
    csv("challenge",res)
    print(pd.DataFrame(res).round(4).to_string(index=False))


def read(name,stamp):
    d=pd.read_csv(FWD/(name+".csv"),dtype={"espn_id":str})
    d[stamp]=pd.to_datetime(d[stamp],utc=True)
    return d[d[stamp]<END].sort_values(stamp,kind="stable")


def logged():
    p=read("predictions","run_ts_utc")
    p["tip"]=pd.to_datetime(p.tip_utc,utc=True)
    p=p[p.kind.eq("prospective") & p.model.eq("frozen_v1") & p.run_ts_utc.lt(p.tip) & p.espn_id.notna()]
    p=p[p.tip<END]
    scores=read("finals_espn","obs_ts_utc").drop_duplicates("espn_id",keep="last")
    scores=scores[scores.status=="STATUS_FINAL"]
    first=p.drop_duplicates("espn_id").set_index("espn_id")
    first=first.join(scores.set_index("espn_id")[["away_pts","home_pts"]],how="inner",validate="1:1")
    first["actual"]=first.away_pts+first.home_pts
    last=p.drop_duplicates("espn_id",keep="last").set_index("espn_id")
    last=last.loc[first.index]
    last_directional=p[p.direction.notna()].drop_duplicates("espn_id",keep="last").set_index("espn_id")
    stale=last.index.isin(last_directional.index) & last.direction.isna()
    age=pd.to_datetime(first.game_date)-pd.to_datetime(first.ratings_snapshot)
    print("Days game minus snapshot",age.dt.days.describe().to_dict())
    print("Stale last-directional games",stale.sum(),"misrounded",sum(p.direction.notna()!=p.signal.abs().ge(1.5)))
    lines=read("lines","obs_ts_utc")
    lines=lines[lines.provider.isin(["Draft Kings","DraftKings"])]
    post=lines[lines.observed=="post_game"].drop_duplicates("espn_id",keep="last").set_index("espn_id")
    first=first.join(post[["open_total","open_over","open_under","close_total","close_over","close_under"]],validate="1:1")
    quotes=lines[lines.observed.eq("pre_tip")].dropna(subset=["total","over_odds","under_odds"])
    quotes=quotes[(quotes.total.between(80,250)) & quotes.over_odds.abs().between(100,500) & quotes.under_odds.abs().between(100,500)]
    quotes=quotes.merge(first[["tip","run_ts_utc"]],left_on="espn_id",right_index=True,validate="m:1")
    quotes=quotes[quotes.obs_ts_utc.lt(quotes.tip) & quotes.obs_ts_utc.ge(quotes.run_ts_utc)]
    out=[]
    def row(name,price,over,under):
        prof=result(first.actual,price,first.signal,over,under)
        signed=np.sign(first.signal)*(first.close_total-price)
        return dict(rule=name,games=len(first),priced=price.count(),**stats(prof),
                    pts_clv=signed.where(prof.notna()).mean(),
                    all_corr_final_error=first.signal.corr(first.actual-price),
                    all_corr_move=first.signal.corr(first.close_total-price) if name!="close" else np.nan)
    for name in ["open","close"]:
        out.append(row(name,first[name+"_total"],first[name+"_over"],first[name+"_under"]))
    for name,subset in [
        ("first",quotes),
        ("strict_after",quotes[quotes.obs_ts_utc>quotes.run_ts_utc]),
        ("first_min_30_before_tip",quotes[quotes.obs_ts_utc+pd.Timedelta(minutes=30)<=quotes.tip]),
        ("first_ratings_day_minus_one_or_newer",quotes[quotes.espn_id.isin(first.index[age.dt.days<=1])])]:
        q=subset.drop_duplicates("espn_id").set_index("espn_id").reindex(first.index)
        out.append(row(name,q.total,q.over_odds,q.under_odds))
    csv("forward",out)
    print(pd.DataFrame(out).round(4).to_string(index=False))
    return quotes


def test_replay(path, quotes):
    d=pd.read_parquet(path)
    if d.tip.ge(END).any() or d.espn_id.duplicated().any():
        raise ValueError("Replay contains ineligible dates or duplicates")
    earliest=quotes.drop_duplicates("espn_id").set_index("espn_id")
    d=d.join(earliest[["obs_ts_utc","total"]].rename(columns={"total":"earliest_line"}),on="espn_id",validate="1:1")
    d["lagged"]=d.obs_ts_utc.dt.tz_convert(ET).dt.tz_localize(None).dt.normalize().lt(d.date)
    first_box=read("box_scores","obs_ts_utc").obs_ts_utc.min()
    out=[]
    for group,t in [("all",d),("entry_unmoved",d[d.entry==d.seen_open]),
                    ("entry_moved",d[d.entry!=d.seen_open]),("before_box_log",d[d.observed_at<first_box])]:
        forecast=t.predicted_close
        err=(forecast-t.close_total).abs()
        entry_err=(t.entry-t.close_total).abs()
        open_err=(t.seen_open-t.close_total).abs()
        # Cluster game dates, preserving all intra-day correlations.
        daily=pd.DataFrame({"date":t.date,"gap":err-entry_err,"open_gap":err-open_err,"n":1}).groupby("date").sum().to_numpy()
        rng=np.random.default_rng(412)
        boot=daily[rng.integers(len(daily),size=(5000,len(daily)))].sum(1)
        q=np.quantile(boot[:,:2]/boot[:,2:], [.025,.975],axis=0)
        out.append(dict(group=group,n=len(t),days=len(daily),already_quoted_prev_day=t.lagged.sum(),
            archive_until_quote_late=(t.observed_at<first_box).sum(),
            movement_correlation=t.move.corr(t.close_total-t.seen_open),
            remaining_correlation=(forecast-t.entry).corr(t.close_total-t.entry),
            opening_mae=open_err.mean(),entry_mae=entry_err.mean(),model_mae=err.mean(),
            model_minus_entry=(err-entry_err).mean(),entry_low=q[0,0],entry_high=q[1,0],
            model_minus_open=(err-open_err).mean(),open_low=q[0,1],open_high=q[1,1]))
    csv("timing",out)
    print(pd.DataFrame(out).round(4).to_string(index=False))


def run():
    cli=argparse.ArgumentParser()
    cli.add_argument("--source",type=Path,default=ROOT,help="Location of original source to inventory")
    cli.add_argument("--lines",type=Path,help="Optional path to CBBD yearly JSON files")
    cli.add_argument("--compare",type=Path,help="Lead historical predictions parquet")
    cli.add_argument("--replay",type=Path,help="Lead replay parquet")
    args=cli.parse_args()
    if (args.source/"src").is_dir():
        inventory(args.source)
    g=data()
    g["signal"]=v1(g)
    info,reprice=predictions(g)
    if args.compare:
        old=pd.read_parquet(args.compare)
        assert old[KEYS].equals(g[KEYS])
        rows=[]
        for name,ours in [("v1",g.signal.where(g.close_total.notna())),("move",info["drift"]),("close_mean",info["residual"])]:
            their=old[name]
            assert ours[their.notna()].notna().all()
            diff=(ours-their).abs().max()
            assert diff<1e-6, (name, diff)
            rows.append(dict(field=name,shared=their.count(),max_abs_diff=diff))
        csv("replication",rows)
    quotes=logged()
    if args.replay:
        test_replay(args.replay,quotes)
    if args.lines:
        challenge(g, info, reprice, args.lines)


if __name__=="__main__":
    run()
