"""Independent numeric replication of the primary forecast, and weekly exclusions."""
import numpy as np
import pandas as pd
from scipy.special import ndtri
from scipy.linalg import solve
from .model import OUT,Y

def independent(x,names):
    def prob(v):
        pay=np.where(v>0,v/100,100/abs(v))
        return 1/(1+pay)
    u=prob(x.open_over.values)
    v=prob(x.open_under.values)
    price=np.clip(ndtri(u/(u+v))*17,-1.5,1.5)
    # Reverse column order and solve on a penalty-standardized dense design.
    a=np.zeros((len(x),len(names)+3))
    a[:,0]=price/np.sqrt(80.)
    a[:,1]=x.G.values/10.
    a[:,2]=1/np.sqrt(150.)
    for j,(l,r) in enumerate(zip(x.team1,x.team2)):
        for key in [l,r]:
            if key in names:a[j,3+names[key]]+=1/np.sqrt(8.)
    return a,x.G.values+.6*price

def audit(g,monday):
    dates=g.date.to_numpy()
    end=monday-pd.Timedelta(days=7)
    h=g.loc[dates<end.to_datetime64()].sort_values("rowid",ascending=False)
    q=g[g.week==monday]
    clubs={name:k for k,name in enumerate(sorted(set(h.team1)|set(h.team2),reverse=True))}
    a,b=independent(h,clubs)
    z,c=independent(q,clubs)
    y=h[Y].values-b
    w0=2.**((h.date-end).dt.days.values/35.)
    w=w0
    for it in range(4):
        x=a*np.sqrt(w[:,None])
        theta=solve(x.T@x+np.eye(x.shape[1]),x.T@(np.sqrt(w)*y),assume_a="pos")
        resid=abs(y-a@theta)
        w=w0*3.5/np.maximum(3.5,resid)
    return pd.Series(c+z@theta,index=q.index)

def run():
    d=pd.read_parquet(OUT/"panel.parquet")
    rows=[]
    for (book,season),g in d.groupby(["book","season"]):
        rep=pd.concat([audit(g,m) for m in sorted(g.week.unique())]).reindex(g.index)
        err=(rep-g.V6C).abs()
        if not np.isfinite(err).all() or err.max()>1e-10:raise ValueError("Replication failed")
        diff=(g.V4-g[Y]).abs()-(rep-g[Y]).abs()
        by=diff.groupby(g.week).agg(["sum","size"])
        leave=(diff.sum()-by["sum"])/(len(g)-by["size"])
        team=pd.concat([pd.DataFrame({"id":g[k],"gain":diff}) for k in ("team1","team2")])
        club=team.groupby("id").gain.agg(["sum","size"])
        no_school=(diff.sum()-club["sum"])/(len(g)-club["size"])
        rows.append(dict(book=book,season=season,n=len(rep),max_difference=err.max(),
                    changed_sign=(np.sign(rep)!=np.sign(g.V6C)).sum(),
                    changed_one_point=((abs(rep)>=1)!=(abs(g.V6C)>=1)).sum(),
                    gain=diff.mean(),without_worst_week=leave.max(),without_best_week=leave.min(),
                    without_best_school=no_school.min(),without_worst_school=no_school.max()))
    pd.DataFrame(rows).to_csv(OUT/"audit.csv",index=False)
if __name__=="__main__":run()
