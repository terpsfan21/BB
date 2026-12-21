"""Section 13: calibration of the totals model over every scored game, not only the flagged ones."""
import sys

import numpy as np
import pandas as pd
from scipy import stats

from ia_common import FWD, PRIV, ROOT, SEED, R, date_boot, finals, save
import market as M

fin = finals()
log = pd.read_csv(FWD / "predictions.csv", dtype=str)
ln = pd.read_csv(FWD / "lines.csv", dtype={"espn_id": str})
post = ln[(ln.observed == "post_game") & ln.provider.isin(["DraftKings", "Draft Kings"])].drop_duplicates("espn_id", keep="last").set_index("espn_id")
out = {}


def frame(record):
    d = R.select("totals_v1", log)
    d = d[(d.record == record) & d.muid.isin(fin)].copy()
    d["total"] = [sum(fin[g]) for g in d.muid]
    for k in ("open_total", "close_total"):
        d[k] = d.espn_id.map(post[k]).astype(float)
    d["games_in"] = pd.concat([d.t1_games_in_inputs.astype(float), d.t2_games_in_inputs.astype(float)], axis=1).min(axis=1)
    d["lag"] = (pd.to_datetime(d.game_day) - pd.to_datetime(d.ratings_snapshot)).dt.days
    return d.dropna(subset=["close_total", "open_total"])


def fit(y, x, days):
    r = M.ols(np.asarray(y, float), np.asarray(x, float)[:, None], days)[0]
    X = np.column_stack([np.ones(len(x)), x])
    b = np.linalg.lstsq(X, np.asarray(y, float), rcond=None)[0]
    ps, sp = stats.pearsonr(x, y), stats.spearmanr(x, y)
    return {"n": len(x), "intercept": b[0], **r, "pearson": ps.statistic, "pearson_p": ps.pvalue, "spearman": sp.statistic, "spearman_p": sp.pvalue}


d = frame("original")
e_close, e_open, move = d.total - d.close_total, d.total - d.open_total, d.close_total - d.open_total
cal = {"result minus close on signal": fit(e_close, d.signal, d.game_day), "result minus open on signal": fit(e_open, d.signal, d.game_day), "close minus open on signal": fit(move, d.signal, d.game_day),
       "result minus open on line move": fit(e_open, move, d.game_day)}
for nm, k in (("Nov 19-30", d.game_day < "2026-12-01"), ("Dec 1-8", (d.game_day >= "2026-12-01") & (d.game_day < "2026-12-09")), ("Dec 9-20", d.game_day >= "2026-12-09"), ("under 6 games played", d.games_in < 6), ("6+ games played", d.games_in >= 6)):
    cal[f"result minus close on signal, {nm}"] = fit(e_close[k], d.signal[k], d.game_day[k])
g = frame("gameday")
cal["result minus close on signal, game-day record"] = fit(g.total - g.close_total, g.signal, g.game_day)
out["calibration"] = cal
h = cal["result minus close on signal"]
out["against_expected_slope"] = {"backtest_walk_forward_slope": None, "z_vs_one": (h["slope"] - 1) / h["se"], "p_vs_one": 2 * stats.norm.sf(abs((h["slope"] - 1) / h["se"]))}

b = pd.cut(d.signal, [-9, -2, -1.5, -1, -.5, 0, .5, 1, 1.5, 2, 9], right=False)
out["buckets"] = [{"signal": str(k), "games": len(x), "mean_signal": x.signal.mean(), "result_minus_close": (x.total - x.close_total).mean(), "se": (x.total - x.close_total).std() / np.sqrt(len(x)), "result_minus_open": (x.total - x.open_total).mean(),
                   "line_move": (x.close_total - x.open_total).mean(), "over_close_pct": 100 * (x.total > x.close_total).sum() / max(1, (x.total != x.close_total).sum())} for k, x in d.groupby(b, observed=True)]
out["accuracy"] = {"mae_open": e_open.abs().mean(), "mae_close": e_close.abs().mean(), "mae_close_plus_signal": (e_close - d.signal).abs().mean(), "mae_open_plus_signal": (e_open - d.signal).abs().mean(), "residual_mean": e_close.mean(), "residual_median": e_close.median(),
                   "residual_sd": e_close.std(), "residual_skew": stats.skew(e_close), "residual_kurtosis": stats.kurtosis(e_close), "overs_at_close_pct": 100 * (e_close > 0).sum() / (e_close != 0).sum()}

# over and under, with a test that shuffles game results within dates
f = d[d.signal.abs() >= 1.5]
sides = {}
for nm, x in (("over", f[f.signal > 0]), ("under", f[f.signal < 0])):
    s = 1 if nm == "over" else -1
    sides[nm] = {"bets": len(x)}
    for k in ("open", "close"):
        z = s * (x.total - x[f"{k}_total"])
        sides[nm][k] = f"{int((z > 0).sum())}-{int((z < 0).sum())}-{int((z == 0).sum())}"
        sides[nm][k + "_mean_margin"] = z.mean()
t = stats.fisher_exact([[int((f[f.signal > 0].total > f[f.signal > 0].open_total).sum()), int((f[f.signal > 0].total < f[f.signal > 0].open_total).sum())],
                        [int((f[f.signal < 0].total < f[f.signal < 0].open_total).sum()), int((f[f.signal < 0].total > f[f.signal < 0].open_total).sum())]])
sides["difference_p"] = t.pvalue
out["over_under"] = sides

# is the direction right all the way through?  Recompute the signal from the logged standardized inputs and the frozen weights.
sys.path.insert(0, str(ROOT / "frozen/v1"))
import json  # noqa: E402
V = json.loads((ROOT / "frozen/v1/model.json").read_text())
inp = pd.read_csv(FWD / "prediction_inputs.csv")
inp = inp.merge(pd.read_csv(FWD / "predictions.csv")[["muid", "run_ts_utc", "signal", "direction", "kind"]], on=["muid", "run_ts_utc", "kind"])
re = V["intercept"] - V["centre"] + inp[V["features"]].to_numpy() @ np.array([V["coef"][c] for c in V["features"]])
out["pipeline_alignment"] = {"rows": len(inp), "max_abs_difference_recomputed": float(np.abs(re - inp.signal).max()), "direction_matches_sign_pct": 100 * float((np.where(inp.signal >= 1.5, "OVER", np.where(inp.signal <= -1.5, "UNDER", "")) == inp.direction.fillna("")).mean())}
tr = pd.read_parquet(ROOT / "frozen/v1/train_signals.parquet").merge(pd.read_parquet(ROOT / "data/processed/games.parquet", columns=["muid", "season", "err_close"]), on=["muid", "season"])
r = stats.linregress(tr.signal_in_sample, tr.err_close)
out["pipeline_alignment"]["training_slope_of_actual_minus_close"] = [r.slope, r.stderr]

# input drift this season against the training scale (mean 0, spread 1)
last = inp.sort_values("run_ts_utc").drop_duplicates("muid", keep="last")
dr = pd.DataFrame({"mean": last[V["features"]].mean(), "sd": last[V["features"]].std(), "coef": pd.Series(V["coef"])[V["features"]]})
dr["push_on_signal"] = dr["mean"] * dr.coef
out["input_drift"] = {"games": len(last), "inputs": dr.sort_values("mean", key=np.abs, ascending=False).head(12).rename_axis("input").reset_index().to_dict("records"), "net_push_points": dr.push_on_signal.sum(),
                      "mean_signal_all_games": d.signal.mean(), "note": "The training scale averages whole seasons; these games are all from December, so a shift is partly the calendar."}
G0 = pd.read_parquet(ROOT / "data/processed/games.parquet")
sys.path.insert(0, str(ROOT / "frozen/v1"))
import features as FZ  # noqa: E402
F0 = FZ.model_features(G0, V["lgm"])
z0 = (F0[V["features"]] - pd.Series(V["mean"])) / pd.Series(V["sd"])
dec = z0[(G0.date.dt.month == 12) & (G0.season >= 2016)].groupby(G0.season).mean()
out["input_drift"]["compared_with_past_decembers"] = [{"input": c, "this_season": float(last[c].mean()), "past_december_min": float(dec[c].min()), "past_december_max": float(dec[c].max()), "outside_past_range": bool(not dec[c].min() <= last[c].mean() <= dec[c].max())} for c in dr["mean"].abs().sort_values(ascending=False).index[:14]]

# walk-forward history on the same measure: slope of (actual - close) on signal by season, and by December
x = G0[G0.close_total.notna() & G0.pre_total.notna()].copy()
Xz = F0.loc[x.index, V["features"]]
ok = Xz.notna().all(axis=1)
x, Xz = x[ok], Xz[ok]
hist, allp = {}, []
for s in range(2019, 2027):
    a, c = (x.season < s) & (x.season >= 2016), x.season == s
    m, sd = Xz[a].mean(), Xz[a].std()
    z, y = ((Xz[a] - m) / sd).to_numpy(), x.err_close[a].to_numpy()
    w = np.linalg.solve(z.T @ z + V["ridge_alpha"] * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    sg = ((Xz[c] - m) / sd).to_numpy() @ w
    p = pd.DataFrame({"s": sg, "e": x.err_close[c].to_numpy(), "month": x.date[c].dt.month.to_numpy(), "season": s})
    allp.append(p)
    r1, k = stats.linregress(p.s, p.e), p.month.isin([11, 12])
    r2 = stats.linregress(p.s[k], p.e[k])
    q = p[p.s.abs() >= 1.5]
    win = lambda j: 100 * float((np.sign(j.s) == np.sign(j.e))[j.e != 0].mean()) if len(j) else None
    hist[s] = {"slope": r1.slope, "se": r1.stderr, "slope_nov_dec": r2.slope, "se_nov_dec": r2.stderr, "bets": len(q), "win_pct": win(q), "win_pct_over": win(q[q.s > 0]), "win_pct_under": win(q[q.s < 0])}
P = pd.concat(allp)
r = stats.linregress(P.s, P.e)
out["history"] = {"by_season": hist, "pooled_slope": r.slope, "pooled_se": r.stderr}
out["against_expected_slope"].update(backtest_walk_forward_slope=r.slope, z_live_vs_backtest=(h["slope"] - r.slope) / np.hypot(h["se"], r.stderr), p_live_vs_backtest=2 * stats.norm.sf(abs((h["slope"] - r.slope) / np.hypot(h["se"], r.stderr))))

# where does the line movement toward the model come from?  Split the move by whether the opener was ahead of the prediction.
mv = d.assign(move=move)
out["line_move"] = {"corr_signal_move": float(np.corrcoef(d.signal, move)[0, 1]), "mean_abs_move": move.abs().mean(), "mean_move": move.mean(),
                    "flagged_mean_move_toward": float((np.sign(f.signal) * (f.close_total - f.open_total)).mean()),
                    "flagged_result_beyond_close": float((np.sign(f.signal) * (f.total - f.close_total)).mean()), "flagged_result_beyond_close_se": float((np.sign(f.signal) * (f.total - f.close_total)).std() / np.sqrt(len(f))),
                    "flagged_result_beyond_open": float((np.sign(f.signal) * (f.total - f.open_total)).mean())}
save("totals_calibration", out)
if __name__ == "__main__":
    r2 = lambda o: {k: r2(x) for k, x in o.items()} if isinstance(o, dict) else [r2(x) for x in o] if isinstance(o, list) else (round(float(o), 3) if isinstance(o, (float, np.floating)) else o)
    print("=====TOT")
    for k, x_ in out.items():
        print(k, json.dumps(r2(x_), default=str).replace("}, ", "},\n  "))
