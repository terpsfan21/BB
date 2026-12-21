"""Section 7: look-ahead checks and strict reruns on the corrected historical table.  Research only."""
import sys

import numpy as np
import pandas as pd

import historical as H
from ia_common import CACHE, PRIV, ROOT, save

sys.path.insert(0, str(ROOT / "frozen/v1"))
import features as FZ  # noqa: E402  (read-only import of the frozen feature definitions)

g = H.games()
x = pd.read_parquet(CACHE / "hist_table_corrected.parquet")
e = x[x.excluded == ""]
cols = [c for c in H.features(g.head(5), H.V1["lgm"]).columns]
out = {}

# 1. ratings snapshot is dated before the game
lag = pd.concat([(g.date - pd.to_datetime(g[f"t{i}_tm_asof"])).dt.days for i in (1, 2)])
out["snapshot_lag_days"] = {"rows": int(lag.notna().sum()), "zero_or_negative": int((lag <= 0).sum()), "one_day": int((lag == 1).sum()), "two_plus": int((lag > 1).sum()), "max": int(lag.max()), "missing": int(lag.isna().sum())}

# 2. do the archived snapshots look like what Torvik showed at the time?  His stored pregame possessions were frozen before
#    each game, so they should be a stable function of the day-before tempo ratings in every season.
z = g.dropna(subset=["pre_poss_stored", "t1_tm_adjt", "t2_tm_adjt"])
fit = {}
for s, p in z.groupby("season"):
    a = np.column_stack([np.ones(len(p)), p.t1_tm_adjt, p.t2_tm_adjt])
    b, *_ = np.linalg.lstsq(a, p.pre_poss_stored, rcond=None)
    r = p.pre_poss_stored - a @ b
    fit[int(s)] = {"n": len(p), "r2": 1 - r.var() / p.pre_poss_stored.var(), "rmse": r.std()}
out["pregame_possessions_from_snapshot"] = fit

# 3. season-to-date rates: rebuild from box scores strictly before each date
box = g[["season", "muid", "date", "team1", "team2", "poss", "poss_40"] + [f"t{i}_{b}" for i in (1, 2) for b in FZ.BOX]].copy()
st = FZ.style_features(box, H.V1["league_means_per_game"], 4)
m = g[["season", "muid"] + [c for c in g.columns if "_s_" in c]].merge(st, on=["season", "muid"], suffixes=("", "_re"))
gp = pd.concat([m.t1_s_gp - m.t1_s_gp_re, m.t2_s_gp - m.t2_s_gp_re])
same = (m.t1_s_gp == m.t1_s_gp_re) & (m.t2_s_gp == m.t2_s_gp_re)
sc = [c for c in g.columns if "_s_" in c]
worst = max(float((m.loc[same, c] - m.loc[same, c + "_re"]).abs().max()) for c in sc)
long = pd.concat([g[["season", "date", "team1"]].rename(columns={"team1": "t"}), g[["season", "date", "team2"]].rename(columns={"team2": "t"})])
out["season_to_date_rebuild"] = {"games": len(m), "same_game_count": int(same.sum()), "max_difference_where_counts_match": worst,
                                 "stored_minus_rebuilt_games": {str(k): int(v) for k, v in gp.value_counts().head(6).items()},
                                 "team_days_with_two_games": int(long.duplicated().sum()),
                                 "note": "The archive here has Division I games only; the stored rates also count games against other divisions, so stored counts can be higher, never lower."}
first = long.groupby(["season", "t"]).date.min()
f1 = g.merge(first.rename("f").reset_index(), left_on=["season", "team1"], right_on=["season", "t"])
out["season_to_date_rebuild"]["first_game_rates_equal_league_mean"] = bool((f1[(f1.date == f1.f) & (f1.t1_s_gp == 0)].t1_s_o_3par.std() < 1e-9))

# 4. strict constants: league means, centring and scaling from earlier seasons only
H_LGM = H.V1["lgm"]


def league_means(b):
    ls = []
    for me, op in (("t1", "t2"), ("t2", "t1")):
        L = pd.DataFrame({"poss": b.poss, "poss_40": b.poss_40, **{k: b[f"{me}_{k}"] for k in FZ.BOX}, **{"o_" + k: b[f"{op}_{k}"] for k in FZ.BOX}})
        ls.append(L)
    L = pd.concat(ls).dropna(subset=["fga", "o_fga"]).assign(n=1.0)
    return {k: float(v) for k, v in L[FZ.SUMS].mean().items()}


def rebuilt(strict, K=4):
    """Walk-forward on rates rebuilt from Division I box scores; strict = every constant from earlier seasons."""
    base = g[[c for c in g.columns if "_s_" not in c]]
    keep = e[["season", "muid", "date", "mk", "actual"]]
    parts = []
    for s in range(H.FIRST_TEST, 2027):
        b = box[box.season <= s]
        means = league_means(b[b.season < s]) if strict else H.V1["league_means_per_game"]
        r = FZ.style_features(b, means, K)
        d = keep[keep.season <= s].merge(base.drop(columns=["date"]), on=["season", "muid"]).merge(r, on=["season", "muid"])
        if strict:
            pr = r[r.season < s]
            lgm = {k: float(pd.concat([pr[f"t1_s_{k}"], pr[f"t2_s_{k}"]]).mean()) for p in H.CROSS for k in p}
        else:
            lgm = H_LGM
        d = pd.concat([d[["season", "muid", "date", "mk", "actual"]], H.features(d, lgm)], axis=1).dropna()
        tr, te = d[d.season < s], d[d.season == s].copy()
        a, sd, w = H.ridge(tr, cols)
        te["signal"] = ((te[cols] - a) / sd).to_numpy() @ w
        parts.append(te)
    return H.grade(pd.concat(parts))


def show(name, s):
    q = s[s.signal.abs() >= 1]
    r = H.rec(q)
    r["seasons"] = {int(y): f"{int((b.result > 0).sum())}-{int((b.result < 0).sum())}-{int((b.result == 0).sum())}" for y, b in q.groupby("season")}
    r["eligible"] = len(s)
    print(f"{name:58s} {len(s)} {r['wins']}-{r['losses']}-{r['pushes']} {r['win_pct']:.2f}% roi {r['roi_pct']:+.2f} [{r['roi_lo']:+.1f},{r['roi_hi']:+.1f}]")
    return r


runs = {}
runs["reference (stored rates, all-season constants)"] = show("reference", H.walk(e, e, cols))
runs["rates rebuilt from Division I box scores, all-season constants"] = show("rebuilt, frozen constants", rebuilt(False))
runs["strict: rebuilt rates, constants from earlier seasons only"] = show("strict", rebuilt(True))
drop = {"without returning minutes": [c for c in cols if "ret_min" not in c],
        "without returning minutes and new coach": [c for c in cols if "ret_min" not in c and "coach" not in c],
        "box-score inputs only (no returning minutes, coach or tempo snapshot)": [c for c in cols if "ret_min" not in c and "coach" not in c and "tempo" not in c]}
for k, f in drop.items():
    runs[k] = show(k, H.walk(e, e, f))
# one-day-older ratings: what a stale snapshot costs
out["strict_runs"] = runs

# 5. returning minutes through time
r = g.assign(ret=(g.t1_ret_min + g.t2_ret_min) / 2, ret_share=(g.t1_xp_returner_share + g.t2_xp_returner_share) / 2, tr=(g.t1_xp_transfer_share + g.t2_xp_transfer_share) / 2,
             nw=(g.t1_xp_newcomer_share + g.t2_xp_newcomer_share) / 2).groupby("season")[["ret", "ret_share", "tr", "nw"]].mean()
out["roster_by_season"] = {int(k): {"returning_minutes": v.ret, "returner_share_of_current_minutes": v.ret_share, "transfer_share": v.tr, "newcomer_share": v.nw} for k, v in r.iterrows()}
print(r.round(3).to_string())
out["missing_feature_games"] = int((x.excluded == "missing_feature").sum())
out["missing_by_input"] = {c: int(x[c].isna().sum()) for c in cols if x[c].isna().any()}
save("leakage", out)
print({k: v for k, v in out.items() if k not in ("strict_runs", "roster_by_season", "missing_by_input")}); print(out["missing_by_input"])
