"""Historical V6.0. No provider, journal, service or deployment dependencies."""
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix,hstack,diags
from scipy.sparse.linalg import spsolve
from scipy.special import ndtri

OUT=Path("work6")
KEY=["book","season","date","rowid"]
Y="move_actual"
PRED=["G","team1","team2","open_over","open_under","standalone"]
VARIANTS=("V6A","V6B","V6C","V6D","V6P")
MODELS=("zero","V3","V4_archive","V4","V5J")+VARIANTS
FILES={
 "work4/candidates.parquet":"8d3e0aa1a856a89a7fe1db533a7b645b87aa4315d11af8bec2ed0d0c352db375",
 "work3/openers/families.parquet":"801fe77067ba9d9f672808b6af92749ea25c8d324829c9f253ea961697a249d2",
 "work5/predictions.parquet":"60e354d54fef381ff4cf6eacf7c88bc6da93c438a9c7e971585238237124efbe",
 "work5/shadow_diagnostic.parquet":"ca07b06232dc3b83859c061ee5c61f3e2b76cdbe3e5f118475144602bfb97d75"}
def load():
    def read(path,columns):
        if sha256(Path(path).read_bytes()).hexdigest()!=FILES[path]:
            raise ValueError("Expected the original historical development file")
        return pd.read_parquet(path,columns=KEY+columns)
    a=read("work4/candidates.parquet",["source","G","team1","team2","open_over","open_under",
             "espn_id","open_total","close_total",Y,"total","over_odds","under_odds"]).query("source=='explicit'")
    b=read("work3/openers/families.parquet",["source","expanded","standalone"]).query("source=='explicit'")
    c=read("work5/predictions.parquet",["V4","V5J","p_up","p_down","p_flat","p_two"]).rename(columns={"V4":"V4_archive"})
    e=read("work5/shadow_diagnostic.parquet",["stable_team"]).rename(columns={"stable_team":"V4_check"})
    for q in (b.drop(columns="source"),c,e):
        a=a.merge(q,on=KEY,validate="1:1")
    if len(a)!=20131 or a.season.max()!=2026 or a.duplicated(["book","season","espn_id"]).any():
        raise ValueError("Unexpected cohort")
    if not np.allclose(a.G,a.expanded,atol=1e-10,rtol=0) or not (a[Y]==a.close_total-a.open_total).all():
        raise ValueError("Forecast or label mismatch")
    if a[PRED].isna().any().any() or not a.team1.ne(a.team2).all():raise ValueError("Incomplete inputs")
    a["week"]=a.date.dt.to_period("W").dt.start_time
    return a.sort_values(KEY).reset_index(drop=True)

def tilt(over,under):
    """Opening price displacement in points under a local Gaussian approximation."""
    def implied(x):
        x=np.asarray(x,float)
        if not np.all(np.isfinite(x)&(abs(x)>=100)):raise ValueError("Price missing or invalid")
        return np.where(x<0,abs(x),100)/(100+abs(x))
    a,b=implied(over),implied(under)
    return np.clip(17*ndtri(a/(a+b)),-1.5,1.5)

def design(x,variant,ids):
    if list(x)!=PRED or variant not in VARIANTS:raise ValueError("Unexpected inputs")
    base=[np.ones(len(x)),x.G.values]
    prior=[0.,0.]
    penalty=[150.,100.]
    if variant in ("V6C","V6D","V6P"):
        base.append(tilt(x.open_over,x.open_under))
        prior.append(.6)
        penalty.append(80.)
    if variant=="V6D":
        base.append(np.clip(x.standalone.values,-10,10))
        prior.append(0.)
        penalty.append(400.)
    a=csr_matrix(np.column_stack(base))
    if ids:
        codes=np.array([ids.get(t,-1) for t in np.r_[x.team1.values,x.team2.values]],dtype=int)
        seen=codes>=0
        idx=np.tile(np.arange(len(x)),2)
        clubs=csr_matrix((np.ones(seen.sum()),(idx[seen],codes[seen])),shape=(len(x),len(ids)))
        a=hstack([a,clubs],format="csr")
        prior.extend([0.]*len(ids))
        penalty.extend([8.]*len(ids))
    return a,np.array(prior),np.array(penalty)

@dataclass
class Fit:
    version:str
    ids:dict
    beta:np.ndarray
    def components(self,x):
        a,_,_=design(x,self.version,self.ids)
        k=len(self.beta)-len(self.ids)
        parts=np.asarray(a[:,:k].toarray()*self.beta[:k])
        return dict(base=x.G.to_numpy(),shift=parts[:,0],slope=parts[:,1],
                    price=parts[:,2] if k>2 else np.zeros(len(x)),
                    pregame=parts[:,3] if k>3 else np.zeros(len(x)),
                    school=a[:,k:]@self.beta[k:])
    def predict(self,x):
        return np.sum(list(self.components(x).values()),axis=0)

def fit(h,cutoff,variant):
    if not (h.date<cutoff).all() or h[["book","season"]].drop_duplicates().shape[0]>1:
        raise ValueError("Label not available or mixed book/season")
    ids={} if variant=="V6P" else {t:i for i,t in enumerate(sorted(set(h.team1)|set(h.team2)))}
    x,prior,pen=design(h[PRED],variant,ids)
    if len(h)==0:return Fit(variant,ids,prior)
    y=(h[Y]-h.G).to_numpy()
    weight=np.ones(len(h))
    if variant!="V6A":
        weight=np.exp2(-(cutoff-h.date).dt.days.to_numpy()/35)
    w=weight.copy()
    for _ in range(1 if variant=="V6A" else 4):
        tx=x.T.multiply(w).tocsr()
        beta=spsolve((tx@x+diags(pen)).tocsc(),tx@y+pen*prior)
        w=weight*np.minimum(1.,3.5/np.maximum(abs(y-x@beta),1e-12))
    return Fit(variant,ids,beta)

def v4(h,x):
    """Deterministic V4 using the final 1,100 earlier rows, ordered by date and row ID."""
    h=h.sort_values(["date","rowid"]).tail(1100)
    a=np.column_stack([np.ones(len(h)),h.G])
    b=np.column_stack([np.ones(len(x)),x.G])
    y=h[Y].values-h.G.values
    coef=np.linalg.solve(a.T@a+np.eye(2)*300,a.T@y)
    by=pd.Series(np.tile(y-a@coef,2),index=np.r_[h.team1,h.team2]).groupby(level=0)
    lookup=(by.sum()/(25+by.size())).to_dict()
    adj=np.array([lookup.get(t,0)+lookup.get(u,0) for t,u in zip(x.team1,x.team2)])
    return x.G.values+b@coef+adj

def walk(d,lag=7,variants=VARIANTS):
    if lag not in (7,14,21):raise ValueError("Unsupported lag")
    rows=[];audit=[]
    for (book,season),g in d.groupby(["book","season"]):
        g=g.sort_values(["date","rowid"])
        for monday,w in g.groupby("week"):
            cut=monday-pd.Timedelta(days=lag)
            h=g.loc[g.date<cut,KEY+PRED+[Y]]
            x=w[PRED]
            a=dict(zero=0.,V3=x.G,V4=v4(h,x))
            for name in variants:
                model=fit(h,cut,name)
                a[name]=model.predict(x)
                if name=="V6C":
                    a.update({"part_"+k:v for k,v in model.components(x).items()})
                    audit.append(dict(book=book,season=season,week=monday,lag=lag,cutoff=cut,
                              latest=h.date.max(),n=len(h),schools=len(model.ids),
                              shift=model.beta[0],slope=1+model.beta[1],price=model.beta[2]))
            rows.append(pd.DataFrame(a,index=x.index))
    p=d.join(pd.concat(rows).sort_index(),validate="1:1")
    if lag==7 and "V4_check" in d and not np.allclose(p.V4,p.V4_check,rtol=0,atol=1e-11):
        raise ValueError("Stable V4 failed reference check")
    return p,pd.DataFrame(audit)

def run():
    OUT.mkdir(exist_ok=True,mode=0o700)
    data=load()
    fits=[]
    for lag in [7,14,21]:
        p,log=walk(data,lag,VARIANTS if lag==7 else ("V6C",))
        fits.append(log)
        if lag==7:
            p.to_parquet(OUT/"panel.parquet",index=False)
            print(p.groupby(["book","season"])[list(MODELS)+[Y]].apply(
                  lambda a:a[list(MODELS)].sub(a[Y],axis=0).abs().mean()).round(4).to_string())
        else:
            p[KEY+["V4","V6C"]].to_parquet(OUT/f"delay{lag}.parquet",index=False)
    pd.concat(fits).to_csv(OUT/"fits.csv",index=False)
if __name__=="__main__":run()
