"""Strict walk-forward: for each test season, league means (for shrinkage and centring), the centring
constants `lgm` and the standardisation all come from seasons BEFORE the test season.  K sensitivity
and a nested K choice are included.  Reads the frozen feature code; writes only to private audit storage.

Run: python3 audit/strict.py
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "audit"); sys.path.insert(0, "src"); sys.path.insert(0, "frozen/v1")
from common import PRIV, ROOT
import core
import build_dataset as B
import features as FZ
import spread_factors_study as F

CENTRE = ("o_3par", "d_3par", "o_tov", "d_tov", "o_orb", "d_orb", "o_ftr", "d_ftr")
SCOLS = None


def full_sked():
    p = PRIV / "full_sked.parquet"
    if p.exists():
        return pd.read_parquet(p)
    full = pd.concat([B.load_sked(y) for y in B.SEASONS], ignore_index=True)
    full.to_parquet(p, index=False)
    return full


def league_means(full, before):
    """Per-game league sums exactly as src/freeze_model.py builds them, from seasons < `before`."""
    full = full[full.season < before]
    longs = []
    for me, opp in (("t1", "t2"), ("t2", "t1")):
        L = pd.DataFrame({"poss": full.poss, "poss_40": full.poss_40})
        for b in FZ.BOX:
            L[b] = full[f"{me}_{b}"]
            L["o_" + b] = full[f"{opp}_{b}"]
        longs.append(L)
    L = pd.concat(longs).dropna(subset=["fga", "o_fga"])
    L["n"] = 1.0
    return {k: float(v) for k, v in L[FZ.SUMS].mean().items()}


def signed(g, lgm):
    f = pd.DataFrame(index=g.index)
    f["tempo_diff"] = g.t2_tm_adjt - g.t1_tm_adjt
    f["ret_min_diff"] = g.t2_ret_min - g.t1_ret_min
    f["new_coach_diff"] = g.t2_new_coach - g.t1_new_coach
    early = np.exp(-np.minimum(g.t1_s_gp, g.t2_s_gp) / 6.0)
    f["ret_min_diff_x_early"] = f.ret_min_diff * early
    for r in F.RATES:
        f[r + "_diff"] = g[f"t2_s_{r}"] - g[f"t1_s_{r}"]
    for o, d in (("o_3par", "d_3par"), ("o_tov", "d_tov"), ("o_orb", "d_orb"), ("o_ftr", "d_ftr")):
        f[f"x_{o[2:]}"] = ((g[f"t2_s_{o}"] - lgm[o]) * (g[f"t1_s_{d}"] - lgm[d])
                           - (g[f"t1_s_{o}"] - lgm[o]) * (g[f"t2_s_{d}"] - lgm[d]))
    return f


def fold_frames(base, full, season, K, strict=True):
    """Feature frames for training seasons < season and the test season, built with pre-season constants."""
    gm = core.games()
    scols = [c for c in gm.columns if "_s_" in c]
    if strict:
        m = league_means(full, season)
        st = FZ.style_features(full[full.season <= season], m, K)
    else:
        v1 = F.V1
        st = FZ.style_features(full[full.season <= season], v1["league_means_per_game"], K)
    g = base[base.season <= season].drop(columns=[c for c in scols if c in base.columns]).merge(st, on=["muid", "season"], how="left")
    if strict:
        prior = gm[gm.season < season][["muid", "season"]].merge(st, on=["muid", "season"])
        lgm = {k: float(pd.concat([prior[f"t1_s_{k}"], prior[f"t2_s_{k}"]]).mean()) for k in CENTRE}
    else:
        lgm = F.V1["lgm"]
    return g, lgm


def run(path, K=4, strict=True, alpha=core.ALPHA):
    a, fa, c, fc = core.frames(path)
    full = full_sked()
    gm = core.games()
    raw = ["season", "muid", "t1_tm_adjt", "t2_tm_adjt", "t1_ret_min", "t2_ret_min", "t1_new_coach", "t2_new_coach"]
    metacols = [x for x in c.columns if x not in fc and x not in ("t1_s_gp", "t2_s_gp") and x not in raw[2:]]
    base = c[metacols].merge(gm[raw], on=["season", "muid"])
    # variant A/B universe may differ slightly from C; keep each variant's own row set
    base_a = a[[x for x in a.columns if x not in fa and x not in ("t1_s_gp", "t2_s_gp") and x not in raw[2:]]].merge(gm[raw], on=["season", "muid"])
    out = {"A": [], "B": [], "C": []}
    for season in sorted(s for s in c.season.unique() if s >= core.FIRST_TEST):
        g, lgm = fold_frames(base, full, season, K, strict)
        f = signed(g, lgm)
        fr = pd.concat([g, f], axis=1).dropna(subset=list(f.columns))
        tr, te = fr[fr.season < season], fr[fr.season == season].copy()
        mean, sd, beta = core.fit(tr, list(f.columns), "home_err", alpha)
        te["signal"] = ((te[f.columns] - mean) / sd).to_numpy() @ beta
        out["C"].append(te[metacols + ["signal"]])
        ga, lgm = fold_frames(base_a, full, season, K, strict)
        ga = ga.reset_index(drop=True)
        fz = FZ.model_features(ga, lgm)[F.V1["features"]]
        fr = pd.concat([ga, fz], axis=1).dropna(subset=list(fz.columns))
        tr, te0 = fr[fr.season < season], fr[fr.season == season]
        for v, target in (("A", "home_err"), ("B", "fav_err")):
            mean, sd, beta = core.fit(tr, list(fz.columns), target, alpha)
            te = te0[[x for x in base_a.columns]].copy()
            te["signal"] = ((te0[fz.columns] - mean) / sd).to_numpy() @ beta
            out[v].append(te)
    return {v: pd.concat(p) for v, p in out.items()}


def summarise(sc):
    res = {}
    for v in "ABC":
        g = core.graded(sc[v], v)
        res[v] = {str(cut): core.rec(g[g.signal.abs() >= cut]) for cut in (0.5, 1.0, 1.5)}
    g = core.graded(sc["C"], "C")
    q = g[g.signal.abs() >= 1.0]
    res["C_seasons"] = {int(s): core.rec(q[q.season == s]) for s in sorted(q.season.unique())}
    res["C_eligible"] = int(len(g))
    return res


if __name__ == "__main__":
    results = {}
    for tag, path in (("orig", core.ORIG_SPREADS), ("corr", core.CORR_SPREADS)):
        # sanity: the non-strict rebuild with frozen constants must reproduce the standard walk-forward
        chk = run(path, 4, strict=False)
        a, fa, c, fc = core.frames(path)
        ref = core.walk(c, fc)
        m = ref[["season", "muid", "signal"]].merge(chk["C"][["season", "muid", "signal"]], on=["season", "muid"], suffixes=("", "_re"))
        print(tag, "rebuild check rows", len(m), len(ref), "max diff", float((m.signal - m.signal_re).abs().max()))
        results[f"{tag}_rebuild"] = summarise(chk)
        for K in (2, 4, 8):
            sc = run(path, K, strict=True)
            for v in "ABC":
                sc[v].to_parquet(PRIV / f"strict_{tag}_K{K}_{v}.parquet", index=False)
            results[f"{tag}_strict_K{K}"] = summarise(sc)
            r = results[f"{tag}_strict_K{K}"]["C"]["1.0"]
            print(tag, "strict K", K, r["wins"], r["losses"], r["pushes"], round(r["pct"], 2), round(r["roi"], 2))
    json.dump(results, open(PRIV / "strict_results.json", "w"), indent=1, default=float)
