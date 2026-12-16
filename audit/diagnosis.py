"""Part 4: why did 2025-26 fall?  All on the corrected table and corrected walk-forward (variant C, 1.0+).
Diagnostic only: nothing here selects or changes a model.   Run: python3 audit/diagnosis.py"""
import glob
import json
import sys

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, "audit"); sys.path.insert(0, "src")
from common import PRIV, ROOT
import core

R = {}
a, fa, c, fc = core.frames(core.CORR_SPREADS)
sc = core.graded(core.walk(c, fc), "C")
sc["month"] = pd.to_datetime(sc.date).dt.month
sc["q"] = sc.signal.abs() >= 1.0
Q = sc[sc.q].copy()
LAST, PRIOR = Q[Q.season == 2026], Q[Q.season < 2026]


def r(rows, n_boot=1000):
    x = core.rec(rows, n_boot=n_boot)
    return {k: (float(v) if not isinstance(v, int) else v) for k, v in x.items()}


R["baseline"] = {"prior7": r(PRIOR), "2026": r(LAST), "all": r(Q),
                 "by_season": {int(s): r(Q[Q.season == s]) for s in sorted(Q.season.unique())}}

# ---------------------------------------------------------------- A. data quality
A = {}
A["source_by_season"] = {int(s): g.spread_source.value_counts().to_dict() for s, g in sc.groupby("season")}
A["tier_2026"] = sc[sc.season == 2026].tier.value_counts().to_dict()
A["books_2026"] = {str(k): int(v) for k, v in sc[sc.season == 2026].books.fillna(0).round().value_counts().sort_index().items()}
A["mean_books_by_season"] = {int(s): float(g.books.mean()) for s, g in sc.groupby("season")}
A["market_torvik_corr"] = {int(s): float(np.corrcoef(g.market_margin, g.torvik)[0, 1]) for s, g in sc.dropna(subset=["torvik"]).groupby("season")}
A["market_actual_corr"] = {int(s): float(np.corrcoef(g.market_margin, g.actual)[0, 1]) for s, g in sc.groupby("season")}
A["close_mae"] = {int(s): float(g.home_err.abs().mean()) for s, g in sc.groupby("season")}
A["half_point_share"] = {int(s): float((g.market_margin * 2 % 2 == 1).mean()) for s, g in sc.groupby("season")}
for shift, tag in ((0.5, "line_half_point_against"), (-0.5, "line_half_point_in_favour"), (1.0, "line_one_point_against")):
    def regrade(rows):
        m = rows.cover_margin - shift
        return pd.Series(np.sign(m), index=rows.index)
    A[tag] = {}
    for name, part in (("2026", LAST), ("prior7", PRIOR)):
        res = regrade(part)
        w, l, p = int((res > 0).sum()), int((res < 0).sum()), int((res == 0).sum())
        A[tag][name] = {"wins": w, "losses": l, "pushes": p, "pct": 100 * w / (w + l), "roi": 100 * (w * 100 / 110 - l) / len(res)}
multi = LAST[LAST.books >= 2]
A["2026_two_plus_books"] = r(multi)
A["2026_single_book"] = r(LAST[LAST.books < 2])
# cross-check against provider-level lines: how often do providers disagree by 1+ points in 2026?
rows = []
for p in glob.glob(str(ROOT / "data/raw/cbbd/lines/2026*.json")) + glob.glob(str(ROOT / "data/raw/cbbd/lines/*2026*.json")):
    for g in json.load(open(p)):
        sp = [x["spread"] for x in g.get("lines", []) if x.get("spread") is not None]
        if len(sp) >= 2:
            rows.append((g["gameId"], max(sp) - min(sp)))
if rows:
    d = pd.DataFrame(rows, columns=["id", "range"]).drop_duplicates("id")
    A["provider_range_2026"] = {"games": int(len(d)), "share_1pt_plus": float((d.range >= 1).mean()), "share_2pt_plus": float((d.range >= 2).mean()), "median": float(d.range.median())}
    ids = d.set_index("id").range
    LASTr = LAST.assign(rng=LAST.cbbd_src.str.replace("cbbd:", "").astype(float).map(ids))
    A["2026_providers_agree_within_half"] = r(LASTr[LASTr.rng <= 0.5])
    A["2026_providers_disagree_1plus"] = r(LASTr[LASTr.rng >= 1])
R["A"] = A

# ---------------------------------------------------------------- B. signal quality
B = {}
for s, g in sc.groupby("season"):
    sl = stats.linregress(g.signal, g.home_err)
    qq = g[g.q]
    slq = stats.linregress(qq.signal, qq.home_err)
    B[int(s)] = {
        "n": int(len(g)), "slope": float(sl.slope), "slope_se": float(sl.stderr), "intercept": float(sl.intercept), "corr": float(sl.rvalue),
        "slope_q": float(slq.slope), "slope_q_se": float(slq.stderr),
        "mae_close": float(g.home_err.abs().mean()), "mae_adj": float((g.home_err - g.signal).abs().mean()),
        "rmse_close": float(np.sqrt((g.home_err ** 2).mean())), "rmse_adj": float(np.sqrt(((g.home_err - g.signal) ** 2).mean())),
        "signal_sd": float(g.signal.std()), "share_q": float(g.q.mean()), "abs_signal_q": float(qq.signal.abs().mean()),
        "mean_cover_margin_q": float(qq.cover_margin.mean()), "median_cover_margin_q": float(qq.cover_margin.median()),
        "all_games_sign": r(g, 200),
        "narrow_1": [int(((qq.cover_margin.abs() <= 1) & (qq.result > 0)).sum()), int(((qq.cover_margin.abs() <= 1) & (qq.result < 0)).sum())],
        "narrow_3": [int(((qq.cover_margin.abs() <= 3) & (qq.result > 0)).sum()), int(((qq.cover_margin.abs() <= 3) & (qq.result < 0)).sum())],
        "wide_10": [int(((qq.cover_margin.abs() >= 10) & (qq.result > 0)).sum()), int(((qq.cover_margin.abs() >= 10) & (qq.result < 0)).sum())],
        "ot": [int(((qq.overtimes > 0) & (qq.result > 0)).sum()), int(((qq.overtimes > 0) & (qq.result < 0)).sum())],
        "non_ot": r(qq[qq.overtimes == 0], 200),
    }
pr = sc[sc.season < 2026]
sl = stats.linregress(pr.signal, pr.home_err)
B["prior7"] = {"slope": float(sl.slope), "slope_se": float(sl.stderr), "corr": float(sl.rvalue), "intercept": float(sl.intercept)}
R["B"] = B

# ---------------------------------------------------------------- C. breakdowns

names = pd.read_csv(PRIV / "names_cbbd.csv").set_index("source_name").team
rows = []
for p in glob.glob(str(ROOT / "data/raw/cbbd/lines/*.json")):
    for g in json.load(open(p)):
        rows.append((g["season"], g.get("homeTeam"), g.get("homeConference")))
        rows.append((g["season"], g.get("awayTeam"), g.get("awayConference")))
cf = pd.DataFrame(rows, columns=["season", "name", "conf"]).dropna()
cf["team"] = cf.name.map(names)
cf = cf.dropna(subset=["team"]).groupby(["season", "team"]).conf.agg(lambda x: x.mode().iat[0]).to_dict()
POWER = {"ACC", "Big 12", "Big Ten", "SEC", "Big East", "Pac-12"}
for d in (sc, Q):
    d["c1"] = [cf.get((s, t)) for s, t in zip(d.season, d.team1)]
    d["c2"] = [cf.get((s, t)) for s, t in zip(d.season, d.team2)]
    p1, p2 = d.c1.isin(POWER), d.c2.isin(POWER)
    d["conf_tier"] = np.select([d.c1.isna() | d.c2.isna(), p1 & p2, p1 | p2], ["unknown", "both power", "one power"], "neither power")
    d["phase"] = np.select([d.game_type == "nonconf", d.game_type == "conf"], ["non-conference", "conference"], "tournaments")
    d["venue"] = np.where(d.neutral == 1, "neutral", np.where(d.side > 0, "bet on home team", "bet on road team"))
    d["bet_type"] = np.where(d.market_margin == 0, "pick'em", np.where(d.side * d.market_margin > 0, "favourite", "underdog"))
    d["spread_size"] = pd.cut(d.market_margin.abs(), [-0.1, 3, 6.5, 10, 15, 60], labels=["0-3", "3.5-6.5", "7-10", "10.5-15", "15.5+"]).astype(str)
    d["band"] = pd.cut(d.signal.abs(), [0, 0.5, 1.0, 1.5, 9], labels=["<0.5", "0.5-1.0", "1.0-1.5", "1.5+"], right=False).astype(str)
    d["month_name"] = d.month.map({11: "Nov", 12: "Dec", 1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr"})
    bet_ret = np.where(d.side > 0, d.t2_ret_min, d.t1_ret_min)
    d["bet_team_continuity"] = pd.cut(bet_ret, [-0.01, 0.3, 0.5, 0.7, 1.01], labels=["<30%", "30-50%", "50-70%", "70%+"]).astype(str)
    d["continuity_gap"] = pd.cut((d.t2_ret_min - d.t1_ret_min).abs(), [-0.01, 0.15, 0.35, 1.01], labels=["<15 pts", "15-35 pts", "35+ pts"]).astype(str)
    d["new_coach_game"] = np.where((d.t1_new_coach + d.t2_new_coach) > 0, "a new coach", "no new coach")
    d["games_played"] = pd.cut(np.minimum(d.t1_s_gp, d.t2_s_gp), [-1, 4, 9, 19, 60], labels=["0-4", "5-9", "10-19", "20+"]).astype(str)
LAST, PRIOR = Q[Q.season == 2026], Q[Q.season < 2026]
C = {}
DIMS = ["month_name", "phase", "venue", "bet_type", "spread_size", "band", "conf_tier", "bet_team_continuity", "continuity_gap", "new_coach_game", "games_played"]
n_groups = 0
for dim in DIMS:
    tab = {}
    mix = 0.0
    p_prior_all = (PRIOR.result > 0).sum() / (PRIOR.result != 0).sum()
    for k in sorted(set(Q[dim])):
        a_, b_ = PRIOR[PRIOR[dim] == k], LAST[LAST[dim] == k]
        ra, rb = r(a_, 300), r(b_, 300)
        na, nb = ra.get("wins", 0) + ra.get("losses", 0), rb.get("wins", 0) + rb.get("losses", 0)
        z = None
        if na > 30 and nb > 30:
            pa, pb = ra["wins"] / na, rb["wins"] / nb
            pp = (ra["wins"] + rb["wins"]) / (na + nb)
            z = float((pb - pa) / np.sqrt(pp * (1 - pp) * (1 / na + 1 / nb)))
            n_groups += 1
        if nb:
            mix += nb / (LAST.result != 0).sum() * ((ra["wins"] / na) if na else p_prior_all)
        tab[k] = {"prior": ra, "last": rb, "share_prior": float(len(a_) / len(PRIOR)), "share_last": float(len(b_) / len(LAST)), "z": z}
    p_last_all = (LAST.result > 0).sum() / (LAST.result != 0).sum()
    C[dim] = {"table": tab, "composition_pts": float(100 * (mix - p_prior_all)), "within_pts": float(100 * (p_last_all - mix))}
C["n_groups_tested"] = n_groups
# conference detail for 2026 (bet-on team's conference)
Q["bet_conf"] = np.where(Q.side > 0, Q.c2, Q.c1)
LAST = Q[Q.season == 2026]; PRIOR = Q[Q.season < 2026]
cd = {}
for k, g in LAST.groupby("bet_conf"):
    if len(g) >= 25:
        pg = PRIOR[PRIOR.bet_conf == k]
        cd[k] = {"last": [int((g.result > 0).sum()), int((g.result < 0).sum())], "prior": [int((pg.result > 0).sum()), int((pg.result < 0).sum())]}
C["bet_conference_2026"] = cd
C["continuity_by_season"] = {int(s_): {"mean_ret_min": float(pd.concat([g.t1_ret_min, g.t2_ret_min]).mean()), "sd_ret_min_diff": float((g.t2_ret_min - g.t1_ret_min).std()),
                                         "new_coach_rate": float(pd.concat([g.t1_new_coach, g.t2_new_coach]).mean())} for s_, g in sc.groupby("season")}
R["C"] = C

# ---------------------------------------------------------------- D. factors
D = {"factors": {}, "families": {}}
FAM = {"tempo": ["tempo_diff"], "roster": ["ret_min_diff", "new_coach_diff", "ret_min_diff_x_early"],
       "offence": [f for f in fc if f.startswith("o_")], "defence": [f for f in fc if f.startswith("d_")],
       "matchup": [f for f in fc if f.startswith("x_")]}
train = c[c.season < 2026]
mean, sd, beta = core.fit(train, fc, "home_err")
test = sc[sc.season == 2026]
z = ((test[fc] - mean) / sd)
contrib = z * beta
qmask = test.q.values
for j, f in enumerate(fc):
    zt = (train[f] - mean[f]) / sd[f]
    uni_prior = stats.linregress(zt, train.home_err)
    uni_last = stats.linregress(z[f], test.home_err)
    per_season = [float(stats.linregress((g[f] - mean[f]) / sd[f], g.home_err).slope) for s, g in c[c.season < 2026].groupby("season")]
    D["factors"][f] = {
        "beta": float(beta[j]), "uni_slope_prior": float(uni_prior.slope), "uni_slope_prior_se": float(uni_prior.stderr),
        "uni_slope_2026": float(uni_last.slope), "uni_slope_2026_se": float(uni_last.stderr),
        "prior_season_min": min(per_season), "prior_season_max": max(per_season),
        "same_sign_as_beta_2026": bool(np.sign(uni_last.slope) == np.sign(beta[j])),
        "z_change": float((uni_last.slope - uni_prior.slope) / np.hypot(uni_last.stderr, uni_prior.stderr * np.sqrt(len(train) / (len(train) / 11)))),
        # points of 2026 cover margin (on qualifying bets) attributable to this factor's push: mean of contrib * sign(side) and its payoff
        "mean_abs_contrib_q": float(contrib[f][qmask].abs().mean()),
        "payoff_cov_2026": float((contrib[f] * (test.home_err - test.home_err.mean())).mean()),
        "feature_mean_shift_sd": float(z[f].mean()), "feature_sd_ratio": float(z[f].std()),
    }
# payoff covariance for prior seasons with their own walk-forward betas
for fam, cols in FAM.items():
    out = {}
    for season in sorted(sc.season.unique()):
        tr, te = c[c.season < season], sc[sc.season == season]
        m_, s_, b_ = core.fit(tr, fc, "home_err")
        zz = (te[fc] - m_) / s_
        part = (zz[cols] * b_[[fc.index(x) for x in cols]]).sum(axis=1)
        sl = stats.linregress(part, te.home_err)
        out[int(season)] = {"slope": float(sl.slope), "se": float(sl.stderr), "sd": float(part.std())}
    D["families"][fam] = out
# drop-one-family diagnostic walk-forwards
drop = {}
for fam, cols in list(FAM.items()) + [("none", [])]:
    feats = [f for f in fc if f not in cols]
    g = core.graded(core.walk(c, feats), "C")
    qq = g[g.signal.abs() >= 1.0]
    share = float((sc.signal.abs() >= 1.0).mean())
    top = g[g.signal.abs() >= g.signal.abs().quantile(1 - share)]
    drop[fam] = {"prior7": r(qq[qq.season < 2026], 300), "2026": r(qq[qq.season == 2026], 300),
                 "top_share_prior7": r(top[top.season < 2026], 300), "top_share_2026": r(top[top.season == 2026], 300)}
D["drop_one_family"] = drop
only = {}
for fam, cols in FAM.items():
    g = core.graded(core.walk(c, cols), "C")
    share = float((sc.signal.abs() >= 1.0).mean())
    top = g[g.signal.abs() >= g.signal.abs().quantile(1 - share)]
    only[fam] = {"top_share_prior7": r(top[top.season < 2026], 300), "top_share_2026": r(top[top.season == 2026], 300)}
D["only_one_family"] = only
R["D"] = D

# ---------------------------------------------------------------- E. variance
E = {}
p0 = (PRIOR.result > 0).sum() / (PRIOR.result != 0).sum()
n = int((LAST.result != 0).sum()); w = int((LAST.result > 0).sum())
E["prior_rate"] = float(p0); E["n_2026"] = n; E["w_2026"] = w
E["binom_p_one_season"] = float(stats.binom.cdf(w, n, p0))
p_all = (Q.result > 0).sum() / (Q.result != 0).sum()
E["binom_p_vs_overall_rate"] = float(stats.binom.cdf(w, n, p_all))
# date-block: design effect from within-date clustering
rng = np.random.default_rng(5)
def season_rates(rows, nb=4000):
    d = rows.groupby("date").result.agg(w=lambda x: (x > 0).sum(), l=lambda x: (x < 0).sum())
    idx = rng.integers(0, len(d), size=(nb, len(d)))
    W, L = d.w.to_numpy()[idx].sum(1), d.l.to_numpy()[idx].sum(1)
    return W / (W + L)
b26, bpr = season_rates(LAST), season_rates(PRIOR)
E["boot_2026_ci"] = [float(np.quantile(b26, .025) * 100), float(np.quantile(b26, .975) * 100)]
E["boot_diff_ci"] = [float(np.quantile(b26 - bpr, .025) * 100), float(np.quantile(b26 - bpr, .975) * 100)]
E["boot_p_diff_ge_0"] = float((b26 - bpr >= 0).mean())
se_block = b26.std(); se_binom = np.sqrt(0.25 / n)
E["design_effect"] = float((se_block / se_binom) ** 2)
zc = (w / n - p0) / (np.sqrt(p0 * (1 - p0) / n) * np.sqrt(max(E["design_effect"], 1)))
E["z_clustered"] = float(zc); E["p_clustered_one_season"] = float(stats.norm.cdf(zc))
E["p_any_of_8_seasons_this_bad"] = float(1 - (1 - stats.norm.cdf(zc)) ** 8)
# if the true rate were the pooled 8-season rate, chance the worst of 8 seasons is at or below 2026's
sizes = [int((Q[Q.season == s].result != 0).sum()) for s in sorted(Q.season.unique())]
sim = np.column_stack([rng.binomial(m_, p_all, 20000) / m_ for m_ in sizes])
E["p_worst_of_8_at_or_below"] = float((sim.min(1) <= w / n).mean())
E["season_rates"] = {int(s): float((g.result > 0).sum() / (g.result != 0).sum() * 100) for s, g in Q.groupby("season")}
# heterogeneity across seasons (chi-square)
tab = np.array([[(g.result > 0).sum(), (g.result < 0).sum()] for s, g in Q.groupby("season")])
chi = stats.chi2_contingency(tab)
E["season_heterogeneity_p"] = float(chi[1])
# nine combos in 2026
nine = {}
for v in "ABC":
    g = core.graded(pd.read_parquet(PRIV / f"scored_corr_{v}.parquet"), v)
    for cut in (0.5, 1.0, 1.5):
        qq = g[g.signal.abs() >= cut]
        nine[f"{v}{cut}"] = {"prior7": r(qq[qq.season < 2026], 300), "2026": r(qq[qq.season == 2026], 300)}
E["nine"] = nine
# subgroup search: how many cells looked at, how many with |z|>=1.96, expected by chance
zs = [v["z"] for dim in DIMS for v in C[dim]["table"].values() if v["z"] is not None]
E["subgroups"] = {"cells": len(zs), "abs_z_ge_1.96": int(sum(abs(x) >= 1.96 for x in zs)), "expected_by_chance": 0.05 * len(zs),
                  "min_z": float(min(zs)), "max_z": float(max(zs))}
R["E"] = E
json.dump(R, open(PRIV / "diagnosis_results.json", "w"), indent=1, default=float)
sc.to_parquet(PRIV / "diagnosis_scored.parquet", index=False)
print("done")
