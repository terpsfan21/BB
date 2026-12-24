"""Sequential ridge tuning and prior-season probability calibration. Models serialize as JSON."""
import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from .features import movement_design

# Parameter is alpha / training rows, so the grid scales with the fold.
GRID = (0.002, 0.01, 0.05, 0.2, 1., 5.)
FIRST_REPORT = 2019


def fit_grid(x, y):
    mu, sd = x.mean(), x.std().replace(0., 1.)
    z = np.clip(((x-mu)/sd).to_numpy(), -5., 5.)
    y = np.asarray(y, float)
    if not np.isfinite(z).all() or not np.isfinite(y).all():
        raise ValueError("Nonfinite training inputs")
    mat, vec = z.T@z, z.T@(y-y.mean())
    fits = []
    for penalty in GRID:
        beta = np.linalg.solve(mat+penalty*len(y)*np.eye(len(mu)), vec)
        fits.append(dict(features=list(x), mean=mu.to_list(), sd=sd.to_list(),
                         coef=beta.tolist(), intercept=float(y.mean()-z.mean(0)@beta),
                         train_mean=float(y.mean()), penalty=penalty, n=len(y)))
    return fits


def apply_head(model, x):
    z = (x[model["features"]].to_numpy(dtype=float)-model["mean"])/model["sd"]
    if np.isinf(z).any():
        raise ValueError("Invalid infinite feature")
    return np.clip(z, -5, 5) @ model["coef"] + model["intercept"]


def expanding(x, y, season, label):
    """At the start of each new season, select the winner using older folds only."""
    loss = np.zeros(len(GRID))
    pred = pd.Series(np.nan, index=x.index)
    rows = []
    good = np.isfinite(x).all(axis=1) & np.isfinite(y)
    for yr in range(2017, 2028):
        tr = (season < yr) & good
        te = (season == yr) & good
        candidates = fit_grid(x.loc[tr], y[tr])
        j = int(loss.argmin()) if loss.sum() else GRID.index(.2)
        model = candidates[j]
        rows.append(dict(test_year=yr, head=label, train_through=int(season[tr].max()),
                         train_rows=int(tr.sum()), penalty=GRID[j], test_rows=int(te.sum())))
        if te.any():
            # Every validation label enters the selection criterion only AFTER prediction.
            for k, m in enumerate(candidates):
                f = apply_head(m, x.loc[te])
                if k == j:
                    pred.loc[te] = f
                loss[k] += ((y.loc[te].to_numpy()-f)**2).sum()
    return pred, model, rows


def calibrate(signal, error):
    ok = np.isfinite(signal) & np.isfinite(error) & (error != 0)
    model = LogisticRegression(C=1., tol=1e-10)
    model.fit(np.asarray(signal[ok]).reshape(-1, 1), (error[ok] > 0).astype(int))
    return dict(intercept=float(model.intercept_[0]), slope=float(model.coef_[0, 0]), n=int(ok.sum()))


def probability(cal, raw):
    return expit(cal["intercept"]+cal["slope"]*raw)


def train(g, x):
    """Use only 2016-26 for fitting. No forward season labels enter either head."""
    if g.season.min() < 2016 or g.season.max() != 2026 or not g.index.equals(x.index):
        raise ValueError("Expected aligned historical seasons ending in 2026")
    error = g.total - g.close_total
    move = g.close_total - g.open_total
    f, close_model, rows = expanding(x, error, g.season, "close_error")
    m, move_model, more = expanding(movement_design(x, g.open_total), move, g.season, "movement")
    ans = g[["season","muid","date","total","open_total","close_total","espn_id"]].copy()
    ans["move"] = m
    model = dict(version="totals_research_v2", train_through=2026,
                 close=close_model, movement=move_model)
    for target, raw in [("close", f), ("open", f+m)]:
        actual = g.total-g[target+"_total"]
        ans[target+"_mean"] = raw
        ans[target+"_p"] = np.nan
        for year in range(FIRST_REPORT, 2028):
            older, cur = g.season < year, g.season == year
            cal = calibrate(raw[older], actual[older])
            ans.loc[cur, target+"_p"] = probability(cal, raw[cur])
        model[target+"_cal"] = cal
    return ans, model, pd.DataFrame(rows+more)


def score(model, x, line=None):
    """Close-only forecast when no opening number supplied. Opening head needs a true opener."""
    if model["version"] != "totals_research_v2":
        raise ValueError("Wrong model version")
    if not np.isfinite(x[model["close"]["features"]]).all().all():
        raise ValueError("Missing or non-finite factors. Do not score.")
    out = pd.DataFrame(index=x.index)
    out["close_mean"] = apply_head(model["close"], x)
    out["close_p"] = probability(model["close_cal"], out.close_mean)
    if line is not None:
        line = pd.Series(line, index=x.index, dtype=float)
        if not line.between(80, 250).all():
            raise ValueError("Invalid opening total")
        out["move"] = apply_head(model["movement"], movement_design(x, line))
        out["open_mean"] = out.close_mean+out.move
        out["open_p"] = probability(model["open_cal"], out.open_mean)
        out["predicted_close"] = line+out.move
        out["predicted_total"] = line+out.open_mean
    return out

