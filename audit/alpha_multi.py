"""(1) Alpha audit: walk-forward results across an alpha grid, a nested alpha chosen from earlier seasons
only, and the inherited value.  (2) Uncertainty after the nine rule/threshold combinations: date-block
bootstrap of the best-of-nine statistic, selection-adjusted p-values.
Run: python3 audit/alpha_multi.py
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "audit"); sys.path.insert(0, "src")
from common import PRIV
import core

GRID = [10, 46.4, 215.4, 1000, core.ALPHA, 4641.6, 10000, 21544, 46416, 100000]
CUTS = (0.5, 1.0, 1.5)


def loo_mse(train, features, target, alpha):
    """Leave-one-season-out error on training seasons only (no test-season information)."""
    err = []
    for s in sorted(train.season.unique()):
        tr, va = train[train.season != s], train[train.season == s]
        mean, sd, beta = core.fit(tr, features, target, alpha)
        pred = ((va[features] - mean) / sd).to_numpy() @ beta
        err.append(((va[target] - va[target].mean() - pred) ** 2).to_numpy())
    return float(np.concatenate(err).mean())


def alpha_audit(path, tag):
    a, fa, c, fc = core.frames(path)
    out = {"grid": {}}
    for al in GRID:
        g = core.graded(core.walk(c, fc, alpha=al), "C")
        row = {"sd": float(g.signal.std()), "corr": float(np.corrcoef(g.signal, g.home_err)[0, 1])}
        for cut in CUTS:
            row[str(cut)] = core.rec(g[g.signal.abs() >= cut], n_boot=500)
        # scale-free view: top 16% of |signal| regardless of alpha (same share the 1.0 cut takes at the inherited alpha)
        share = float((core.graded(core.walk(c, fc), "C").signal.abs() >= 1.0).mean())
        row["top_share"] = core.rec(g[g.signal.abs() >= g.signal.abs().quantile(1 - share)], n_boot=500)
        row["all_sign"] = core.rec(g, n_boot=200)
        out["grid"][f"{al:g}"] = row
        print(tag, f"alpha {al:g}", "sd", round(row["sd"], 3), "1.0+:", row["1.0"]["wins"], row["1.0"]["losses"], round(row["1.0"]["pct"], 2),
              "| top share:", row["top_share"]["wins"], row["top_share"]["losses"], round(row["top_share"]["pct"], 2))
    # nested: for each test season choose alpha minimising leave-one-season-out error on earlier seasons
    parts, chosen = [], {}
    for season in sorted(s for s in c.season.unique() if s >= core.FIRST_TEST):
        train, test = c[c.season < season], c[c.season == season].copy()
        errs = {al: loo_mse(train, fc, "home_err", al) for al in GRID}
        best = min(errs, key=errs.get)
        chosen[int(season)] = best
        mean, sd, beta = core.fit(train, fc, "home_err", best)
        test["signal"] = ((test[fc] - mean) / sd).to_numpy() @ beta
        parts.append(test)
    g = core.graded(pd.concat(parts), "C")
    out["nested"] = {"chosen": chosen, **{str(cut): core.rec(g[g.signal.abs() >= cut]) for cut in CUTS}}
    print(tag, "nested alpha", chosen, out["nested"]["1.0"]["wins"], out["nested"]["1.0"]["losses"], round(out["nested"]["1.0"]["pct"], 2))
    return out


def multiplicity(tag, n_boot=5000, seed=11):
    """Best-of-nine under the null of no edge: recentre each combination's daily profit to zero mean,
    resample dates jointly (keeps the dependence between the nine), record the maximum t-statistic."""
    daily = {}
    for v in "ABC":
        s = pd.read_parquet(PRIV / f"scored_{tag}_{v}.parquet")
        g = core.graded(s, v)
        for cut in CUTS:
            q = g[g.signal.abs() >= cut]
            profit = np.where(q.result > 0, 100 / 110, np.where(q.result < 0, -1.0, 0.0))
            d = pd.DataFrame({"date": q.date.values, "profit": profit, "n": 1.0}).groupby("date").sum()
            daily[f"{v}{cut}"] = d
    dates = sorted(set().union(*[set(d.index) for d in daily.values()]))
    P = np.column_stack([daily[k].profit.reindex(dates).fillna(0).to_numpy() for k in daily])
    N = np.column_stack([daily[k].n.reindex(dates).fillna(0).to_numpy() for k in daily])
    roi = P.sum(0) / N.sum(0)
    rng = np.random.default_rng(seed)
    D = len(dates)
    idx = rng.integers(0, D, size=(n_boot, D))
    # bootstrap distribution of each ROI
    bp = np.stack([P[i].sum(0) for i in idx]); bn = np.stack([N[i].sum(0) for i in idx])
    broi = bp / np.maximum(bn, 1)
    se = broi.std(0)
    t = roi / se
    # null: break-even at -110 means ROI 0; centre
    tnull = (broi - roi) / se
    maxnull = tnull.max(1)
    out = {"combos": {}, "n_dates": D}
    for j, k in enumerate(daily):
        out["combos"][k] = {"bets": int(N[:, j].sum()), "roi": float(roi[j] * 100), "se": float(se[j] * 100), "t": float(t[j]),
                            "p_single": float((tnull[:, j] >= t[j]).mean()), "p_family": float((maxnull >= t[j]).mean())}
    j = list(daily).index("C1.0")
    crit = float(np.quantile(maxnull, 0.95))
    out["crit_t_family_95"] = crit
    out["C1.0_family_lower_roi"] = float((roi[j] - crit * se[j]) * 100)
    out["C1.0_single_lower_roi"] = float((roi[j] - 1.645 * se[j]) * 100)
    # winner's curse: in resamples, how much does the best-of-nine ROI exceed that combination's full-sample ROI?
    best = broi.argmax(1)
    out["best_is"] = {k: float((best == i).mean()) for i, k in enumerate(daily)}
    out["winners_curse_pts"] = float((broi.max(1) - roi[best]).mean() * 100)
    # season-level sign test for C1.0
    return out


if __name__ == "__main__":
    res = {}
    for tag, path in (("orig", core.ORIG_SPREADS), ("corr", core.CORR_SPREADS)):
        res[f"alpha_{tag}"] = alpha_audit(path, tag)
        res[f"multi_{tag}"] = multiplicity(tag)
        m = res[f"multi_{tag}"]
        print(tag, json.dumps({k: (round(v["roi"], 2), round(v["t"], 2), round(v["p_single"], 4), round(v["p_family"], 4)) for k, v in m["combos"].items()}))
        print(tag, "crit", m["crit_t_family_95"], "C1.0 lower family", m["C1.0_family_lower_roi"], "single", m["C1.0_single_lower_roi"], "curse", m["winners_curse_pts"], m["best_is"])
    json.dump(res, open(PRIV / "alpha_multi_results.json", "w"), indent=1, default=float)
