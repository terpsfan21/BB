"""Recover v1 exactly and construct honest historical comparators."""
from pathlib import Path
import hashlib
import json

import pandas as pd
import numpy as np
from sklearn.linear_model import RidgeCV
from frozen.v1.features import model_features
from .features import design, unique, KEY
from .estimator import train

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "frozen/v1"
M = json.loads((V1/"model.json").read_text())


def reconstruct(g):
    unique(g)
    s = g[g.pre_total.notna() & g.pre_poss_stored.notna()].reset_index(drop=True)
    f = model_features(s, M["lgm"])[M["features"]].astype(float)
    good = s.close_total.notna() & f.notna().all(axis=1)
    pred = pd.DataFrame(s.loc[good, KEY])
    z = (f.loc[good]-pd.Series(M["mean"]))/pd.Series(M["sd"])
    pred["got"] = z @ pd.Series(M["coef"]) + M["intercept"] - M["centre"]
    ref = pd.read_parquet(V1/"train_signals.parquet")
    test = ref.merge(pred, how="outer", on=KEY, validate="one_to_one", indicator=True)
    if not test._merge.eq("both").all() or len(test) != M["n_train"]:
        raise ValueError("Incomplete or extra v1 predictions")
    diff = (test.got-test.signal_in_sample).abs()
    if not np.isfinite(diff).all() or diff.max() >= 1e-6:
        raise ValueError("v1 regression mismatch")
    # Quantify slate sensitivity with real games, holding all non-tempo inputs constant.
    solo = s.assign(date=np.arange(len(s)))
    fs = model_features(solo, M["lgm"])[M["features"]].astype(float)
    solo_sig = ((fs.loc[good]-pd.Series(M["mean"]))/pd.Series(M["sd"])) @ pd.Series(M["coef"])
    sig = pred.got
    flagged = sig.abs() >= M["threshold"]
    def action(v):
        return np.sign(v)*(v.abs() >= M["threshold"])
    rr = dict(reproduced=len(test), max_abs_diff=float(diff.max()), flags=int(flagged.sum()),
              solo_decision_changes=int((action(sig)!=action(solo_sig)).sum()),
              solo_lost_flags=int((flagged & (action(solo_sig)==0)).sum()),
              solo_new_flags=int((~flagged & (action(solo_sig)!=0)).sum()),
              solo_opposite=int(((action(sig)*action(solo_sig))<0).sum()),
              within_quarter=int((flagged & (sig.abs()<1.75)).sum()),
              slate_shift_p95=float((sig-solo_sig).abs().quantile(.95)))
    # Rolling v1 proxy retains the archived roster and all-era rate priors by design.
    s["v1"] = np.nan
    for yr in range(2019, 2027):
        tr, te = good & (s.season < yr), good & (s.season == yr)
        mu, sd = f[tr].mean(), f[tr].std().replace(0.,1.)
        y = s.err_close[tr].astype(float)
        fit = RidgeCV(alphas=np.logspace(0,4,13)).fit((f[tr]-mu)/sd, y)
        s.loc[te,"v1"] = fit.predict((f[te]-mu)/sd)-y.mean()
    return s[KEY+["v1"]], rr


def backtest(root=ROOT):
    folder = Path(root)/"data/processed"
    path = folder/"games.parquet"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != M["training_file_sha256"]:
        raise ValueError("Wrong training archive for frozen v1")
    g = pd.read_parquet(path)
    v1, audit = reconstruct(g)
    p2 = pd.read_parquet(folder/"p2_games.parquet")
    g = g[g.season.between(2016, 2026)].merge(p2[KEY+["open_total"]], on=KEY, how="left", validate="1:1")
    if not (g.total == g.t1_pts+g.t2_pts).all():
        raise ValueError("Input totals disagree")
    if not np.allclose(g.total-g.close_total, g.err_close, equal_nan=True):
        raise ValueError("Invalid market target")
    x, valid = design(g)
    ans, model, choices = train(g,x)
    model["sha256"] = digest
    audit.update(history=len(g), dropped_box_updates=int((~valid).sum()), sha256=digest,
                 target_mismatch=int(((g.total-g.close_total)!=g.err_close).where(g.close_total.notna(),False).sum()))
    return ans.merge(v1, on=KEY, how="left", validate="1:1"), model, choices, audit

