"""Section 9: what happened to the spread model in 2025-26, against every earlier evaluation season.
Exploratory: many cuts, one season.  Nothing here selects, filters or changes a model."""
import numpy as np
import pandas as pd
from scipy import stats

import historical as H
from ia_common import CACHE, PRIV, SEED, date_boot, save, wilson

s = pd.read_parquet(CACHE / "hist_B.parquet")
x = pd.read_parquet(CACHE / "hist_table_corrected.parquet")
cols = [c for c in H.features(H.games().head(5), H.V1["lgm"]).columns]
q = s[s.signal.abs() >= 1].copy()
q["win"] = (q.result > 0).astype(float).where(q.result != 0)
LAST = 2026
rng = np.random.default_rng(SEED)
out = {}


def wl(b):
    w, l = int((b.result > 0).sum()), int((b.result < 0).sum())
    return {"wins": w, "losses": l, "win_pct": 100 * w / (w + l) if w + l else None, "roi_pct": 100 * b.profit.mean() if len(b) else None, "bets": len(b)}


# ---- phases, every season
q["phase"] = np.where(q.date.dt.month >= 11, "Nov-Dec", np.where(q.date.dt.month <= 3, "Jan-Mar", "Apr"))
ph = {int(y): {p: wl(b[b.phase == p]) for p in ("Nov-Dec", "Jan-Mar")} for y, b in q.groupby("season")}
gap = {y: v["Nov-Dec"]["win_pct"] - v["Jan-Mar"]["win_pct"] for y, v in ph.items()}
out["phase_by_season"] = ph
out["phase_gap_points"] = gap


def phase_test(b, n=10000):
    """Shuffle whole dates between the two phases."""
    d = b[(b.phase != "Apr") & b.win.notna()].groupby("date").agg(w=("win", "sum"), n=("win", "size"), p=("phase", "first"))
    lab = (d.p == "Nov-Dec").to_numpy()
    w, m = d.w.to_numpy(), d.n.to_numpy()
    f = lambda L: w[L].sum() / m[L].sum() - w[~L].sum() / m[~L].sum()
    obs = f(lab)
    sims = np.array([f(rng.permutation(lab)) for _ in range(n)])
    return 100 * obs, float((np.abs(sims) >= abs(obs)).mean())


o, p = phase_test(q[q.season == LAST])
o0, p0 = phase_test(q[q.season < LAST])
out["phase_test"] = {"2025-26_gap": o, "2025-26_p": p, "earlier_seasons_gap": o0, "earlier_seasons_p": p0,
                     "earlier_seasons_with_same_direction": int(sum(v > 0 for y, v in gap.items() if y < LAST)), "earlier_seasons": sum(y < LAST for y in gap)}

# ---- is 2025-26 distinguishable from the others?
by = {int(y): wl(b) for y, b in q.groupby("season")}
W, L = np.array([v["wins"] for v in by.values()]), np.array([v["losses"] for v in by.values()])
chi = stats.chi2_contingency(np.array([W, L]), correction=False)
pool = W.sum() / (W + L).sum()
prior = W[:-1].sum() / (W[:-1] + L[:-1]).sum()
sims = rng.binomial((W + L)[None, :], pool, (20000, len(W))) / (W + L)
worst = (W / (W + L)).min()
z2 = stats.fisher_exact([[W[-1], L[-1]], [W[:-1].sum(), L[:-1].sum()]])
out["season_tests"] = {"by_season": by, "pooled_win_pct": 100 * pool, "prior_seven_win_pct": 100 * prior, "all_seasons_equal_p": chi.pvalue,
                       "p_worst_of_eight_this_low_at_pooled_rate": float((sims.min(1) <= worst).mean()), "last_vs_prior_fisher_p": z2.pvalue,
                       "p_this_low_if_true_rate_is_prior": float(stats.binom.cdf(W[-1], W[-1] + L[-1], prior)), "p_this_low_if_true_rate_is_break_even": float(stats.binom.cdf(W[-1], W[-1] + L[-1], 110 / 210))}

# ---- calibration, residual spread, market accuracy
cal = {}
for y, b in s.groupby("season"):
    e = (b.actual - b.mk).to_numpy()
    r = stats.linregress(b.signal, e)
    cal[int(y)] = {"games": len(b), "slope": r.slope, "slope_se": r.stderr, "correlation": r.rvalue, "residual_sd": float(np.std(e)), "close_mae": float(np.abs(e).mean()),
                   "close_plus_signal_mae": float(np.abs(e - b.signal).mean()), "signal_sd": float(b.signal.std()), "qualifying_share_pct": 100 * float((b.signal.abs() >= 1).mean())}
    for nm, k in (("Nov-Dec", b.date.dt.month >= 11), ("Jan-Mar", b.date.dt.month <= 4)):
        rr = stats.linregress(b.signal[k], e[k.to_numpy()])
        cal[int(y)][f"slope {nm}"], cal[int(y)][f"slope_se {nm}"] = rr.slope, rr.stderr
out["calibration"] = cal
sl = np.array([v["slope"] for v in cal.values()])
se = np.array([v["slope_se"] for v in cal.values()])
w = 1 / se[:-1] ** 2
pm, ps = (sl[:-1] * w).sum() / w.sum(), np.sqrt(1 / w.sum())
out["slope_change"] = {"prior": pm, "prior_se": ps, "last": sl[-1], "last_se": se[-1], "z": (sl[-1] - pm) / np.hypot(ps, se[-1]), "p": float(2 * stats.norm.sf(abs((sl[-1] - pm) / np.hypot(ps, se[-1])))),
                       "heterogeneity_all_eight_p": float(stats.chi2.sf((((sl - (sl / se ** 2).sum() / (1 / se ** 2).sum()) / se) ** 2).sum(), len(sl) - 1))}

# ---- where: every cut, all seasons before against the last one, with a permutation for the largest gap
q["backs"] = np.where(q.mk == 0, "pick'em", np.where(np.sign(q.mk) == q.side, "favorite", "underdog"))
q["site"] = np.where(q.neutral == 1, "neutral", np.where(q.side > 0, "home team", "road team"))
q["spread_size"] = pd.cut(q.mk.abs(), [-1, 3, 6.5, 10, 15, 99], labels=["0-3", "3.5-6.5", "7-10", "10.5-15", "15.5+"]).astype(str)
q["strength"] = np.where(q.signal.abs() >= 1.5, "1.5+", "1.0-1.5")
bret = np.where(q.side > 0, q.t2_ret_min, q.t1_ret_min)
q["returning"] = pd.cut(bret, [-1, .2, .35, .5, 9], labels=["under 20%", "20-35%", "35-50%", "50%+"]).astype(str)
q["schedule"] = pd.cut((q.t1_tm_barthag + q.t2_tm_barthag) / 2, [0, .35, .55, .75, 1], labels=["weakest", "below avg", "above avg", "strongest"]).astype(str)
q["game_kind"] = q.game_type.map({"nonconf": "non-conference", "conf": "conference", "conf_tourney": "tournaments", "postseason": "tournaments"})
q["line_source"] = q.source
q["overtime"] = np.where(q.overtimes > 0, "overtime", "regulation")
cuts, cells = {}, []
for c in ("phase", "game_kind", "backs", "site", "spread_size", "strength", "returning", "schedule", "overtime"):
    cuts[c] = {}
    for v, b in q.groupby(c):
        a, z = wl(b[b.season < LAST]), wl(b[b.season == LAST])
        cuts[c][str(v)] = {"earlier": a, "last": z}
        if min(a["wins"] + a["losses"], z["wins"] + z["losses"]) >= 30:
            n1, n2 = a["wins"] + a["losses"], z["wins"] + z["losses"]
            p1, p2 = a["win_pct"] / 100, z["win_pct"] / 100
            cells.append((c, str(v), 100 * (p2 - p1), (p2 - p1) / np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)))
out["cuts"] = cuts
out["cells"] = [{"cut": a, "group": b, "change_points": d, "z": z} for a, b, d, z in sorted(cells, key=lambda t: t[3])]
# largest phase-by-anything interaction is not meaningful on its own: compare the largest |z| after removing the overall drop
over = (W[-1] / (W[-1] + L[-1]) - prior) * 100
resid = max(abs(d - over) for _, _, d, _ in cells)
out["cells_note"] = {"cells": len(cells), "overall_drop_points": over, "largest_departure_from_overall_drop_points": resid}

# ---- concentration: teams and conferences are taken from team names only (no conference field in the archive)
b = q[q.season == LAST]
tm = pd.concat([b[["team1", "profit"]].rename(columns={"team1": "t"}), b[["team2", "profit"]].rename(columns={"team2": "t"})]).groupby("t").profit.agg(["sum", "size"])
backed = pd.Series(np.where(b.side > 0, b.team2, b.team1), index=b.index)
bk = b.groupby(backed).profit.agg(["sum", "size"]).sort_values("sum")
tot = b.profit.sum()
out["concentration"] = {"units": tot, "teams_backed": len(bk), "most_bets_on_one_team": int(bk["size"].max()), "worst_five_teams_units": float(bk["sum"].head(5).sum()), "best_five_teams_units": float(bk["sum"].tail(5).sum()),
                        "units_without_worst_five_teams": float(tot - bk["sum"].head(5).sum()), "worst_teams": {k: [float(v["sum"]), int(v["size"])] for k, v in bk.head(5).iterrows()}}

import glob, json  # noqa: E401,E402
_, names, _ = H.match_cbbd(H.cbbd())
conf = {}
for f in glob.glob(str(H.RAW / f"cbbd/lines/{LAST}*.json")):
    for r in json.load(open(f)):
        for t, c in ((r["homeTeam"], r.get("homeConference")), (r["awayTeam"], r.get("awayConference"))):
            if t in names and c:
                conf[names[t]] = c
cb = b.groupby(backed.map(conf).fillna("unknown")).profit.agg(["sum", "size"]).sort_values("sum")
out["concentration"]["conferences"] = {k: [float(v["sum"]), int(v["size"])] for k, v in cb.iterrows()}
out["concentration"]["conferences_losing"] = [int((cb["sum"] < 0).sum()), len(cb)]
out["concentration"]["units_without_worst_three_conferences"] = float(tot - cb["sum"].head(3).sum())

# ---- feature drift against the training data (standardized mean shift, spread ratio, population stability)
e = x[x.excluded == ""]
drift = []
for y in range(H.FIRST_TEST, LAST + 1):
    tr, te = e[e.season < y], e[e.season == y]
    for c in cols:
        a, z = tr[c].to_numpy(), te[c].to_numpy()
        edges = np.unique(np.quantile(a, np.linspace(0, 1, 11)))
        edges[0], edges[-1] = -np.inf, np.inf
        pa, pz = np.histogram(a, edges)[0] / len(a) + 1e-6, np.histogram(z, edges)[0] / len(z) + 1e-6
        drift.append((y, c, (z.mean() - a.mean()) / a.std(), z.std() / a.std(), float(((pz - pa) * np.log(pz / pa)).sum())))
d = pd.DataFrame(drift, columns=["season", "input", "mean_shift_sd", "sd_ratio", "psi"])
out["drift_max_psi_by_season"] = {int(y): {"max_psi": float(p.psi.max()), "input": p.loc[p.psi.idxmax(), "input"], "mean_psi": float(p.psi.mean())} for y, p in d.groupby("season")}
out["drift_last"] = d[d.season == LAST].sort_values("psi", ascending=False).drop(columns="season").to_dict("records")

# ---- market efficiency where an opener exists (CBBD providers, 2024-25 part and 2025-26)
op = q.dropna(subset=["cbbd_open"])
op["clv"] = op.side * (op.mk - op.cbbd_open)
op["open_result"] = np.sign(op.side * (op.actual - op.cbbd_open))
out["openers"] = {int(y): {"bets": len(b), "mean_line_move_toward_model": b.clv.mean(), "toward_pct": 100 * (b.clv > 0).mean(), "against_pct": 100 * (b.clv < 0).mean(),
                           "at_open": f"{int((b.open_result > 0).sum())}-{int((b.open_result < 0).sum())}-{int((b.open_result == 0).sum())}", "at_close": f"{int((b.result > 0).sum())}-{int((b.result < 0).sum())}-{int((b.result == 0).sum())}"}
                  for y, b in op.groupby("season")}
# favourites across the whole market
al = s[s.mk != 0]
fav = np.sign(np.sign(al.mk) * (al.actual - al.mk))
out["market_favorites_cover_pct"] = {int(y): 100 * float((fav[al.season == y] > 0).sum() / (fav[al.season == y] != 0).sum()) for y in sorted(al.season.unique())}
# matchup terms
fam = {}
for y in range(H.FIRST_TEST, LAST + 1):
    tr, te = e[e.season < y], e[e.season == y]
    m, sd, bta = H.ridge(tr, cols)
    z = ((te[cols] - m) / sd).to_numpy() * bta
    err = (te.actual - te.mk).to_numpy()
    fam[y] = {}
    for f, pre in (("offense", "o_"), ("defense", "d_"), ("matchup", "x_"), ("tempo", "tempo")):
        k = [i for i, c in enumerate(cols) if c.startswith(pre)]
        r = stats.linregress(z[:, k].sum(1), err)
        fam[y][f] = [r.slope, r.stderr]
out["family_slopes"] = fam
save("diagnosis_2025_26", out)
if __name__ == "__main__":
    for k in ("phase_by_season", "phase_gap_points", "phase_test", "season_tests", "slope_change", "cells_note", "concentration", "drift_max_psi_by_season", "openers", "market_favorites_cover_pct", "family_slopes"):
        print(k, {a: (b if not isinstance(b, dict) else {c: (round(float(v), 3) if isinstance(v, (float, np.floating)) else v) for c, v in b.items()}) for a, b in out[k].items()} if isinstance(out[k], dict) else out[k])
    print(pd.DataFrame(out["calibration"]).T.round(3).to_string()); print(pd.DataFrame(out["cells"]).round(2).to_string()); print(pd.DataFrame(out["drift_last"]).head(6).round(3).to_string())
