"""DraftKings historical overlap, pricing and agreement contrasts. No live inputs.

At |move forecast| >= 1, both-up, both-down, opposite, V3-only, V4-only
and neither partition the panel. V3 sets the diagnostic side on neither or
opposite, V4 on V4-only, V3 otherwise. The two no-action groups are hypothetical
diagnostics only. Summary rows such as both_same overlap the partition.
Directional accuracy excludes flat closes. Balanced accuracy averages recalls
conditional on realized up and down. Price CLV is expected net units per
unit risked, valuing entry against a rounded normal centered to reproduce
the no-vig closing quote conditional on no push (assumed SD 17, sensitivity
15/19). This is a modeling proxy, not acceptance or a validated fair price.

Main intervals are percentile 95% with entire Monday weeks drawn within season
and identical draws across groups. Thin cells (<4 active weeks) have no CI.
Drawdown is the maximum decline in cumulative net units at day end. Frequency
divides by observed calendar weeks, including weeks with zero signals. No
assumption links a point of adverse line movement to a specific time delay.
The standardized table weights years equally, avoiding a change in season mix
when selection rates differ. The adjusted table further matches on anchor
strength, time and side as described in matched().
"""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtr

OUT = Path("work5/execution")
KEY = ["book", "season", "date", "rowid"]
PARTS = ("both_up", "both_down", "opposite", "v3_only", "v4_only", "neither")
DRAWS = 10000


def load():
    cols = ["G", "total", "open_total", "close_total", "open_over", "open_under",
            "over_odds", "under_odds", "valid_open", "valid_label", "move_actual"]
    def read(name, fields):
        return pd.read_parquet("work4/" + name + ".parquet", columns=KEY + fields,
                               filters=[("book", "=", "DraftKings"), ("season", "in", [2024, 2026])])
    a, b = read("candidates", cols), read("regime", ["team"])
    d = a.merge(b, on=KEY, validate="1:1").sort_values(["date", "rowid"]).reset_index(drop=True)
    if len(d) != len(a) or len(d) != len(b) or not d[["valid_open", "valid_label"]].eq(True).all().all():
        raise ValueError("unpaired or invalid archive")
    if not np.isfinite(d[["G","team","open_total","close_total","open_over","open_under","total"]]).all().all():
        raise ValueError("incomplete archive")
    if not np.allclose(d.move_actual, d.close_total-d.open_total):
        raise ValueError("movement mismatch")
    d["week"] = d.date.dt.to_period("W").dt.start_time
    for sd in (15, 17, 19):
        d[f"mu{sd}"] = fair_mean(d.close_total, d.over_odds, d.under_odds, sd)
    return d


def pay(price):
    x = np.asarray(price, float)
    if np.any((abs(x) < 100) | np.isinf(x)):
        raise ValueError("unrecognized American price")
    return np.where(x < 0, -100 / x, x / 100)


def win_probs(mu, strike, sd):
    return ndtr((mu-np.floor(strike)-.5)/sd), ndtr((np.ceil(strike)-.5-mu)/sd)


def fair_mean(close, over, under, sd):
    """Invert normalized implied probabilities with push-aware bisection."""
    a, b = 1/(1+pay(over)), 1/(1+pay(under))
    target = a/(a+b)
    k = np.asarray(close, float)
    lo, hi = k-8*sd, k+8*sd
    for _ in range(40):
        mid = (lo+hi)/2
        up, down = win_probs(mid, k, sd)
        low = up/(up+down) < target
        lo, hi = np.where(low, mid, lo), np.where(low, hi, mid)
    return np.where(np.isfinite(target), (lo+hi)/2, np.nan)


def groups(d):
    v, t = d.G.abs() >= 1, d.team.abs() >= 1
    same = d.G*d.team > 0
    g = dict(both_up=v & t & same & (d.G > 0), both_down=v & t & same & (d.G < 0),
             opposite=v & t & ~same, v3_only=v & ~t, v4_only=t & ~v, neither=~v & ~t)
    g.update(both_same=v & t & same, v3=v, v4=t, v3_confirm_sign=v & same,
             v4_confirm_sign=t & same, signs_agree=same, signs_differ=~same)
    return g


def grade(d, pred, drift=0, fixed=None):
    side = np.sign(np.asarray(pred))
    if not np.isin(side, [-1, 1]).all():
        raise ValueError("no side")
    entry = d.open_total.to_numpy()+side*drift
    gain = pay(np.where(side > 0, d.open_over, d.open_under) if fixed is None else fixed)
    result = np.sign((d.total.to_numpy()-entry)*side)
    delta = d.move_actual.to_numpy()
    z = pd.DataFrame(dict(date=d.date, week=d.week, season=d.season, pred=pred,
                          side=side, clv=side*delta-drift, roi=np.where(result > 0, gain, result),
                          moved=delta != 0, up=delta > 0, down=delta < 0,
                          right=side*delta > 0, right_up=(side > 0) & (delta > 0),
                          right_down=(side < 0) & (delta < 0)))
    for sd in (15, 17, 19):
        a, b = win_probs(d[f"mu{sd}"].to_numpy(), entry, sd)
        z[f"ev{sd}"] = np.where(side > 0, gain*a-b, gain*b-a)
    z["priced"] = z.ev17.notna()
    z["n"] = 1
    return z


def bootstrap(d):
    rng = np.random.default_rng(51524026)
    weeks, blocks = [], []
    for _, b in d.groupby("season"):
        w = sorted(b.week.unique())
        weeks.extend(w)
        blocks.append(rng.multinomial(len(w), np.full(len(w), 1/len(w)), DRAWS))
    return weeks, np.column_stack(blocks).astype(float)


def ratios(x):
    n, priced, clv, ev, roi, right, moved, ru, up, rd, down = x.T
    def div(a, b):
        return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b > 0)
    return dict(clv=div(clv,n), price_clv=div(ev,priced), roi=div(roi,n),
                accuracy=div(right,moved), balanced=(div(ru,up)+div(rd,down))/2,
                units=roi.astype(float))


def metrics(z, boot):
    weeks, draws = boot
    cols = ["n","priced","clv","ev17","roi","right","moved","right_up","up","right_down","down"]
    wk = z.groupby("week")[cols].sum().reindex(weeks, fill_value=0).to_numpy(float)
    obs = {k:v[0] for k,v in ratios(wk.sum(0, keepdims=True)).items()}
    samples = ratios(np.einsum("ij,jk->ik", draws, wk))
    if z.week.nunique() < 4:
        samples = {k:np.full_like(v, np.nan) for k,v in samples.items()}
    if (wk[:,8] > 0).sum() < 4 or (wk[:,10] > 0).sum() < 4:
        samples["balanced"][:] = np.nan
    if (wk[:,1] > 0).sum() < 4:
        samples["price_clv"][:] = np.nan
    return obs, samples


def intervals(samples):
    out = {}
    for k, values in samples.items():
        clean = values[np.isfinite(values)]
        limits = np.quantile(clean, [.025,.975]) if len(clean) >= .95*len(values) else [np.nan]*2
        out[k+"_lo"], out[k+"_hi"] = limits
    return out


def drawdown(z):
    curve = np.r_[0, z.groupby("date").roi.sum().cumsum().to_numpy()]
    return (np.maximum.accumulate(curve)-curve).max()


def summarize(d, z, boot):
    obs, samples = metrics(z, boot)
    return dict(n=len(z), share=len(z)/len(d), weeks=len(boot[0]), active_weeks=z.week.nunique(),
                per_week=len(z)/len(boot[0]), mean_v3=d.G.loc[z.index].mean(),
                mean_v4=d.team.loc[z.index].mean(), mean_pred=z.pred.mean(), mean_abs=z.pred.abs().mean(),
                overs=(z.side > 0).sum(), unders=(z.side < 0).sum(), moved=z.moved.sum(),
                correct=z.right.sum(), wins=(z.roi > 0).sum(), losses=(z.roi < 0).sum(),
                pushes=(z.roi == 0).sum(), ahead=(z.clv > 0).mean(), priced=z.priced.sum(),
                price_clv_sd15=z.ev15.mean(), price_clv_sd19=z.ev19.mean(),
                day_drawdown=drawdown(z), **obs, **intervals(samples)), samples


def matched(d, z, anchor, boot):
    """Descriptive adjustment for season, 4-week period, side and anchor magnitude.

    Within supported strata, compare both_same to anchor-only. Weight by the
    number of anchor-only observations (standardize to excluded games).
    Bootstrap the within-stratum contrast with reference weights and support
    held fixed, using week-clustered linearized mean differences. This cannot
    remove all selection effects or recover unobserved counterfactual lines.
    """
    g = groups(d)
    mask = g[anchor+"_only"] | g["both_same"]
    h = z.loc[mask].copy()
    first = d.groupby("season").week.transform("min")
    h["period"] = ((d.week-first).dt.days//28).loc[h.index]
    h["band"] = np.floor(h.pred.abs()*4)
    h["agree"] = g["both_same"].loc[h.index]
    keys = ["season", "period", "side", "band"]
    counts = h.groupby(keys+["agree"]).size().unstack(fill_value=0).reindex(columns=[False,True],fill_value=0)
    support = counts[(counts.min(axis=1) >= 3)]
    ref_n = support[False].sum()
    info = dict(anchor=anchor, cells=len(support), matched_both=support[True].sum(),
                matched_only=ref_n, all_only=g[anchor+"_only"].sum())
    if not ref_n:
        return info
    h = h.join(support[False].rename("weight"), on=keys, how="inner")
    wk, draws = boot
    info["matched_weeks"] = h.week.nunique()
    for field in ("clv", "roi"):
        sub = h.groupby(keys+["agree"])[field]
        mean = sub.transform("mean")
        weight = np.where(h.agree,1,-1) * h.weight / (ref_n*sub.transform("size"))
        diff = (weight*h[field]).sum()
        linear = (weight*(h[field]-mean)).groupby(h.week).sum().reindex(wk, fill_value=0)
        stats = diff + np.einsum("ij,j->i", draws-1, linear)
        info[field] = diff
        if len(support) >= 4 and info["matched_weeks"] >= 8:
            info.update(intervals({field:stats}))
    return info


def standardized(d):
    """Average within-season differences. Reuse stratified whole-week draws."""
    weeks, draws = bootstrap(d)
    lookup = pd.Index(weeks)
    results = []
    for model, col in (("v3", "G"), ("v4", "team")):
        point, rep = [], []
        for _, frame in d.groupby("season"):
            w = sorted(frame.week.unique())
            boot = w, draws[:, lookup.get_indexer(w)]
            z = grade(frame, frame[col])
            masks = groups(frame)
            lhs, l = metrics(z.loc[masks["both_same"]],boot)
            rhs, r = metrics(z.loc[masks[model]],boot)
            point.append({k:lhs[k]-rhs[k] for k in lhs if k!="units"})
            rep.append({k:l[k]-r[k] for k in l if k!="units"})
        values = {k:np.mean([row[k] for row in point]) for k in point[0]}
        draws_diff = {k:np.mean([row[k] for row in rep], axis=0) for k in values}
        results.append(dict(lhs="both_same",rhs=model,seasons=len(point),
                            **values, **intervals(draws_diff)))
    return results


def run():
    d = load()
    overview, contrasts, stress, adjust, byweek = [], [], [], [], []
    for season, frame in [*d.groupby("season"), ("pooled", d)]:
        boot = bootstrap(frame)
        groups_here = groups(frame)
        scored = {k:grade(frame, frame[col]) for k,col in (("v3","G"),("v4","team"))}
        for model in ("v3", "v4"):
            adjust.append(dict(season=season, **matched(frame, scored[model], model, boot)))
        observed, sampled = {}, {}
        for group, mask in groups_here.items():
            model = "v4" if group.startswith("v4") else "v3"
            z = scored[model].loc[mask]
            for side, y in (("all",z), ("over",z[z.side > 0]), ("under",z[z.side < 0])):
                if side != "all" and not len(y):
                    continue
                s, b = summarize(frame, y, boot)
                overview.append(dict(season=season, group=group, partition=group in PARTS,
                                     side=side, direction_source=model, **s))
                if side == "all":
                    observed[group], sampled[group] = s, b
                    if season != "pooled":
                        for week, sub in y.groupby("week"):
                            byweek.append(dict(season=season, group=group, week=week, n=len(sub),
                                               moved=sub.moved.sum(), correct=sub.right.sum(),
                                               clv=sub.clv.mean(), net=sub.roi.sum()))
        for lhs,rhs in [("both_same","v3"), ("both_same","v4"), ("both_same","v3_only"),
                        ("both_same","v4_only"), ("v3_confirm_sign","v3"), ("v4_confirm_sign","v4")]:
            diffs = {k:sampled[lhs][k]-sampled[rhs][k] for k in sampled[lhs]}
            contrasts.append(dict(season=season, lhs=lhs, rhs=rhs, n_left=observed[lhs]["n"],
                                  n_right=observed[rhs]["n"],
                                  **{k:observed[lhs][k]-observed[rhs][k] for k in diffs},
                                  **intervals(diffs)))
        for drift in (0,.5,1,1.5,2):
            for price in (None,-110,-115,-120):
                for model, names in [("v3",["both_same","v3","v3_only"]), ("v4",["v4","v4_only"])]:
                    trial = grade(frame, frame.G if model == "v3" else frame.team, drift, price)
                    for name in names:
                        y = trial.loc[groups_here[name]]
                        obs, samples = metrics(y, boot)
                        stress.append(dict(season=season, group=name, price=price or "listed",
                                           drift=drift, n=len(y), ahead=(y.clv>0).mean(),
                                           wins=(y.roi>0).sum(), losses=(y.roi<0).sum(),
                                           pushes=(y.roi==0).sum(), priced=y.priced.sum(),
                                           day_drawdown=drawdown(y), **obs,
                                           **intervals({k:samples[k] for k in ["price_clv","roi"]})))
    OUT.mkdir(exist_ok=True, parents=True)
    for key, records in [("overlap",overview), ("paired",contrasts), ("stress",stress),
                         ("adjusted",adjust), ("weeks",byweek), ("standardized",standardized(d))]:
        pd.DataFrame(records).to_csv(OUT/(key+".csv"), index=False)


if __name__ == "__main__":
    run()
