"""Calibrate against walk-forward predictions. Residuals and covariance use past folds only."""
import numpy as np
import pandas as pd
from .estimator import probability


def offsets(d, kind):
    line=d[kind+"_total"]
    err=d.total-line-d[kind+"_mean"]
    err=err[np.isfinite(err)]
    whole=(line%1==0)&d.index.isin(err.index)
    return dict(n=len(err), sd=float(err.std()), integer_push=float(d.total[whole].eq(line[whole]).mean()),
                **{f"q{q:02d}":float(err.quantile(q/100)) for q in (5,10,50,90,95)})


def uncertainty(d,model):
    out={}
    for kind in ["open","close"]:
        line=d[kind+"_total"]
        s=d[kind+"_mean"]
        ok=s.notna() & line.notna() & (d.total!=line)
        p=probability(model[kind+"_cal"],s[ok]).to_numpy()
        y=d.total[ok].gt(line[ok]).astype(float).to_numpy()
        x=np.column_stack([np.ones(len(p)),s[ok]])
        inv=np.linalg.inv(x.T@((p*(1-p))[:,None]*x) + np.diag([0,1.]))
        z=pd.DataFrame((y-p)[:,None]*x).groupby(d.date[ok].to_numpy()).sum().to_numpy()
        out[kind]=offsets(d,kind)
        out[kind]["calibration_cov"]=(inv@z.T@z@inv).tolist()
    return out

