"""Section 8: how much of the historical spread result could come from choosing the best-looking recipe.  Research only.

Grid fixed before running: 8 input sets x 5 penalties x 5 thresholds = 200 recipes.
Nested: for each outer season the recipe is picked only from earlier seasons, by the t-statistic of its inner walk-forward
units (inner test seasons start at 2017-18, so the first outer season has one inner season)."""
import warnings

import numpy as np
import pandas as pd

import historical as H
from ia_common import CACHE, OUT, SEED, date_boot, save

warnings.filterwarnings("ignore", category=RuntimeWarning)      # recipes with no bets in a window divide by zero and are ranked last
x = pd.read_parquet(CACHE / "hist_table_corrected.parquet")
e = x[x.excluded == ""].reset_index(drop=True)
C = [c for c in H.features(H.games().head(5), H.V1["lgm"]).columns]
off = [c for c in C if c.startswith("o_")]
dfn = [c for c in C if c.startswith("d_")]
mat = [c for c in C if c.startswith("x_")]
ros = [c for c in C if "ret_min" in c or "coach" in c]
SETS = {"all 24 (frozen recipe)": C, "no roster": [c for c in C if c not in ros], "no matchup": [c for c in C if c not in mat], "no roster or matchup": [c for c in C if c not in ros + mat],
        "offense only": off, "defense only": dfn, "no tempo": [c for c in C if c != "tempo_diff"], "tempo and roster only": ["tempo_diff"] + ros}
ALPHAS = (215.4, 1000.0, H.ALPHA, 4641.6, 10000.0)
CUTS = (0.5, 0.75, 1.0, 1.25, 1.5)
Y = (e.actual - e.mk).to_numpy()
season = e.season.to_numpy()
day = pd.factorize(e.date)[0]
nd = day.max() + 1


def signals(cols, alphas, first):
    """Walk-forward signals for several penalties at once."""
    X = e[cols].to_numpy()
    out = {a: np.full(len(e), np.nan) for a in alphas}
    for s in range(first, 2027):
        tr, te = season < s, season == s
        m, sd = X[tr].mean(0), X[tr].std(0, ddof=1)
        z, y = (X[tr] - m) / sd, Y[tr] - Y[tr].mean()
        w, v = np.linalg.eigh(z.T @ z)
        zy = v.T @ (z.T @ y)
        for a in alphas:
            out[a][te] = ((X[te] - m) / sd) @ (v @ (zy / (w + a)))
    return out


recipes, P = [], []
for name, cols in SETS.items():
    sig = signals(cols, ALPHAS, 2018)
    for a in ALPHAS:
        s = sig[a]
        r = np.sign(s) * np.sign(Y)
        prof = np.where(r > 0, H.PAY, np.where(r < 0, -1.0, 0.0))
        for c in CUTS:
            recipes.append((name, a, c))
            P.append(np.where(np.abs(s) >= c, prof, np.nan))
P = np.array(P)                                       # recipes x games, nan = no bet
K = len(recipes)
ref = recipes.index(("all 24 (frozen recipe)", H.ALPHA, 1.0))


def rec(mask_profit, sel):
    b = pd.DataFrame({"profit": mask_profit[sel], "date": e.date[sel]}).dropna()
    b["result"] = np.sign(b.profit)
    return H.rec(b)


outer = season >= H.FIRST_TEST
# every recipe over the outer seasons
rows = []
for k in range(K):
    p = P[k][outer]
    n = np.isfinite(p).sum()
    rows.append({"inputs": recipes[k][0], "penalty": recipes[k][1], "threshold": recipes[k][2], "bets": int(n), "roi_pct": 100 * np.nanmean(p) if n else np.nan, "units": np.nansum(p),
                 "win_pct": 100 * (p > 0).sum() / max(1, ((p > 0) | (p < 0)).sum())})
grid = pd.DataFrame(rows)

# nested choice
nested, picks = np.full(len(e), np.nan), []
for s in range(H.FIRST_TEST, 2027):
    inner = (season >= 2018) & (season < s)
    q = P[:, inner]
    n = np.isfinite(q).sum(1)
    t = np.where(n >= 200, np.nanmean(np.where(n[:, None] > 0, q, 0), axis=1) / (np.nanstd(np.where(n[:, None] > 0, q, 0), axis=1) / np.sqrt(np.maximum(n, 1))), -np.inf)
    k = int(np.argmax(t))
    te = season == s
    nested[te] = P[k][te]
    picks.append({"season": s, "inputs": recipes[k][0], "penalty": recipes[k][1], "threshold": recipes[k][2], "inner_t": float(t[k]), **{a: b for a, b in rec(P[k], te).items()}})
nest = rec(nested, outer)

# fixed frozen inputs, only penalty and threshold chosen inside
sub = [k for k in range(K) if recipes[k][0].startswith("all 24")]
n2 = np.full(len(e), np.nan)
for s in range(H.FIRST_TEST, 2027):
    q = P[sub][:, (season >= 2018) & (season < s)]
    n = np.isfinite(q).sum(1)
    t = np.where(n >= 200, np.nanmean(q, 1) / (np.nanstd(q, 1) / np.sqrt(np.maximum(n, 1))), -np.inf)
    n2[season == s] = P[sub[int(np.argmax(t))]][season == s]
nest2 = rec(n2, outer)

# best-of-K test: resample whole dates for all recipes together, centred on each recipe's own mean (no true edge)
rng = np.random.default_rng(SEED)
F = np.where(np.isfinite(P[:, outer]), P[:, outer], 0.0)
N = np.isfinite(P[:, outer]).astype(float)
d_out = pd.factorize(day[outer])[0]
D = d_out.max() + 1
S_, N_ = np.zeros((K, D)), np.zeros((K, D))
for j in range(K):
    S_[j], N_[j] = np.bincount(d_out, F[j], D), np.bincount(d_out, N[j], D)
use = np.flatnonzero(N_.sum(1) >= 500)
S_, N_ = S_[use], N_[use]
mean = S_.sum(1) / N_.sum(1)
resid = S_ - mean[:, None] * N_
se = np.sqrt((resid ** 2).sum(1)) / N_.sum(1)
tobs = mean / se
B = 4000
hit_all, hit_nine = [], []
for _ in range(B):
    w = np.bincount(rng.integers(0, D, D), minlength=D)
    tb = (resid @ w) / (N_ @ w) / se
    hit_all.append(tb.max())
hit_all = np.array(hit_all)
pos = int(np.flatnonzero(use == ref)[0])
out = {"recipes": K, "recipes_with_500_bets": len(use), "frozen_recipe": rec(P[ref], outer), "frozen_recipe_t": tobs[pos], "frozen_recipe_rank_by_t": int((tobs > tobs[pos]).sum() + 1),
       "best_recipe": {**dict(zip(("inputs", "penalty", "threshold"), recipes[use[int(tobs.argmax())]])), "t": tobs.max()},
       "single_test_p": float((np.array([((resid[pos] @ np.bincount(rng.integers(0, D, D), minlength=D)) / N_[pos].sum() / se[pos]) for _ in range(4000)]) >= tobs[pos]).mean()),
       "p_frozen_recipe_allowing_for_all_recipes": float((hit_all >= tobs[pos]).mean()), "p_best_recipe_allowing_for_all_recipes": float((hit_all >= tobs.max()).mean()),
       "critical_t_95_all_recipes": float(np.quantile(hit_all, .95)),
       "selection_adjusted_lower_bound_roi_pct": 100 * float(mean[pos] - np.quantile(hit_all, .95) * se[pos]),
       "nested_all_choices": nest, "nested_penalty_and_threshold_only": nest2, "nested_picks": picks,
       "grid_summary": {"roi_positive_share": float((grid[grid.bets >= 500].roi_pct > 0).mean()), "median_roi_pct": float(grid[grid.bets >= 500].roi_pct.median())},
       "note": "Leaves out the choices that cannot be replayed: the factor list itself, the 4-game shrinkage, the early-season constant, and earlier totals research on the same seasons."}
grid.to_csv(OUT / "selection_grid.csv", index=False)
save("selection", out)
for k, v in out.items():
    print(k, v)
