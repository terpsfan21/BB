"""Falsification tests and common-support comparisons. Never used to select an offer."""
import numpy as np
import pandas as pd
from .fit import OUT, DK, ESPN, PAIR, KEY, load_data, ridge
from .score import summarize, compare


def standardized(first, second, name, axes):
    """Compare hit rates on common cells. Weight each by the smaller changed count."""
    groups = []
    for data in [first, second]:
        d = data[data.y.ne(0)].copy()
        d["hit"] = (d.refit*d.y > 0).astype(float)
        d["frozen"] = (d.warmup_only*d.y > 0).astype(float)
        d["n"] = 1
        groups.append(d.groupby(axes)[["n","hit","frozen"]].sum())
    both = groups[0].join(groups[1], how="inner", lsuffix="_a", rsuffix="_b")
    both = both[(both.n_a>=5)&(both.n_b>=5)]
    weights = np.minimum(both.n_a, both.n_b)
    out = dict(control=name, axes="|".join(axes), cells=len(both), overlap=weights.sum(),
               changed_24=both.n_a.sum(), changed_26=both.n_b.sum())
    for method in ["hit","frozen"]:
        for year, side in [(24,"a"),(26,"b")]:
            out[f"{method}_{year}"] = np.average(both[method+"_"+side]/both["n_"+side],
                                                  weights=weights)
        out[method+"_gap"] = out[method+"_26"]-out[method+"_24"]
    return out


def mix(d):
    d = d.copy()
    d["month"] = d.date.dt.month
    d["line"] = np.digitize(d.open_total, [135,145,155])
    d["equal_price"] = d.open_over.eq(d.open_under)
    d["quality_gap"] = (d.strength_gap >= 15)
    d["move_size"] = np.digitize(d.y.abs(), [1,2,3,4,6])
    d["move_sign"] = np.sign(d.y)
    d["signal"] = np.digitize(abs(d.refit), [.25,.5,1,1.5])
    d["forecast_sign"] = np.sign(d.refit)
    rows, strata = [], []
    for bk in [DK,ESPN]:
        a = d[d.book.eq(bk)&d.season.eq(2024)]
        b = d[d.book.eq(bk)&d.season.eq(2026)]
        for name, axes in [
            ("month", ["month"]),
            ("game_mix", ["month","line","neutral","conf","quality_gap"]),
            ("game_mix_prices", ["month","line","neutral","conf","quality_gap","equal_price"]),
            ("forecast_distribution", ["month","signal","forecast_sign"]),
            ("realized_direction", ["move_sign"]),
            ("realized_direction_size", ["move_sign","move_size"]),
            ("conditions_and_outcomes", ["month","line","move_size","move_sign","equal_price"])]:
            rows.append(dict(book=bk, **standardized(a,b,name,axes)))
        for g in (a,b):
            masks = {"all":g.y.notna(), "nov24_later":~(g.date.dt.month.eq(11)&g.date.dt.day.lt(24)),
                     "november":g.month.eq(11), "december":g.month.eq(12),
                     "jan_mar":g.month.between(1,3), "equal_price":g.equal_price,
                     "unequal_price":~g.equal_price, "half_open":g.open_total.mod(1).eq(.5),
                     "half_both":g.open_total.mod(1).eq(.5)&g.close_total.mod(1).eq(.5),
                     "min_1_actual":g.y.abs().ge(1), "exclude_large":g.y.abs().le(6),
                     "within10":g.y.abs().le(10), "both_rated":g.missing.eq(0),
                     "nonneutral":g.neutral.eq(0), "conference":g.conf.eq(1)}
            for field in ["move_size","signal"]:
                masks.update({field+"_"+str(i):g[field].eq(i) for i in sorted(g[field].unique())})
            for name, mask in masks.items():
                t = g[mask]
                if len(t) >= 20:
                    strata.append(dict(book=bk, season=g.season.iloc[0], subset=name,
                                       **summarize(t, seed=414)))
    pd.DataFrame(rows).to_csv(OUT/"standardized.csv", index=False)
    pd.DataFrame(strata).to_csv(OUT/"subsets.csv", index=False)


def check_sources(d):
    """Verify archive prices independently and identify repaired schedule rows."""
    o = pd.read_parquet("data/processed/odds_books.parquet",
                        filters=[("season",">=",2024),("season","<=",2026)])
    o = o[o.book.isin([DK, ESPN])].rename(columns={"total":"close_total"})
    k = ["season","book","espn_id"]
    x = d[d.source.eq("explicit")]
    match = x.merge(o[o.is_close_field], on=k, validate="1:1", suffixes=("", "_raw"))
    assert len(x) == len(match)
    for c in ["open_total","open_over","open_under","close_total"]:
        assert match[c].eq(match[c+"_raw"]).all()
    o = o[o.is_close_field].merge(x[k], on=k, how="left", indicator=True, validate="1:1")
    o["mapped"] = o._merge.eq("both")
    o.groupby(["season","book"]).agg(archive=("espn_id","size"), mapped=("mapped","sum"),
        first_open_missing=("open_total",lambda v:v.isna().sum())).to_csv(OUT/"archive_checks.csv")
    c = pd.read_parquet("work3/identity/lines.parquet")
    c = c[c.verified_identity & c.both].copy()
    c.book = c.book.replace({"Draft Kings": DK})
    w = d[d.source.eq("independent_schedule")].merge(c[PAIR+["reported_open","reported_total"]],
                                                     on=PAIR, validate="1:1")
    assert len(w) == len(c) == d.source.eq("independent_schedule").sum()
    assert (w.open_total==w.reported_open).all() and (w.close_total==w.reported_total).all()
    col = pd.read_csv("work3/identity/collision_audit.csv")
    col = col[col.verified]
    w = w.merge(col[KEY].assign(repaired=True), on=KEY, how="left", validate="m:1")
    w["repaired"] = w.repaired.eq(True)
    assert w.loc[w.repaired,KEY].drop_duplicates().shape[0] == 560
    # A repaired row is a sensitivity sample only. No archive price is imputed.
    return x, w


def source_table(d, x, w):
    rows, counts, contrasts = [], [], []
    for kind, g in [("last_only",d[d.source.eq("last_only")]), ("all_verified", w),
                    ("repaired",w[w.repaired]), ("not_repaired",w[~w.repaired])]:
        for (yr, bk), t in g.groupby(["season","book"]):
            rows.append(dict(season=yr, book=bk, sample=kind, open="as_stored",
                             later="as_stored", **summarize(t, seed=602)))
    for (yr,bk), a in x.groupby(["season","book"]):
        for lab, b in [("same_book_CBBD",w[w.book.eq(bk)]), ("Bovada_CBBD",w[w.book.eq("Bovada")]),
                       ("ESPN_BET_archive", x[x.book.eq(ESPN)])]:
            if lab=="ESPN_BET_archive" and bk!=DK:
                continue
            left = a[a.rowid.isin(b.rowid)].sort_values("rowid").reset_index(drop=True)
            right = b[b.rowid.isin(a.rowid)].sort_values("rowid").reset_index(drop=True)
            if not len(left):
                continue
            assert np.array_equal(left.rowid, right.rowid)
            op, cl = left.open_total-right.open_total, left.close_total-right.close_total
            key = dict(season=yr,book=bk,reference=lab)
            counts.append(dict(**key, n=len(left), same_open=op.eq(0).sum(), same_close=cl.eq(0).sum(),
                same_both=(op.eq(0)&cl.eq(0)).sum(), open_abs=op.abs().mean(), close_abs=cl.abs().mean(),
                open_diff_ge2=(op.abs()>=2).sum(), close_diff_ge2=(cl.abs()>=2).sum(),
                opposing_moves=(left.y*right.y<0).sum(), changed_both=(left.y*right.y!=0).sum(),
                opposite_forecast=(left.refit*right.refit<0).sum()))
            contrasts.append(compare(f"{yr} {bk} {lab} minus primary", left,right))
            for subset, mask in [("all",op.notna()), ("same_open",op.eq(0)),
                                 ("different_open",op.ne(0)), ("both_equal",op.eq(0)&cl.eq(0))]:
                if mask.sum()<10:
                    continue
                for op_name, data in [("primary",left),("reference",right)]:
                    for cl_name, market in [("primary",left),("reference",right)]:
                        sample = data[mask].copy()
                        sample["close_total"] = market.close_total[mask]
                        sample["y"] = sample.close_total-sample.open_total
                        rows.append(dict(**key, sample=subset, open=op_name, later=cl_name,
                                         **summarize(sample, seed=603)))
    pd.DataFrame(rows).to_csv(OUT/"provider_scores.csv", index=False, float_format="%.10g")
    pd.DataFrame(counts).to_csv(OUT/"discrepancies.csv", index=False)
    pd.DataFrame(contrasts).to_csv(OUT/"provider_contrasts.csv", index=False)


def fixed_market_free(d):
    """Use one pre-2022 market-free anchor for both years to isolate line quality."""
    s, z = load_data()
    train = s.source.eq("mixed")
    te = s.source.eq("explicit")
    k = ["opener","pace_adjusted_gap","simple_gap"]
    a = z.drop(columns=k).to_numpy(float)
    anchor = ridge(a[train],a[te],s.close_total[train].to_numpy(),.01)
    assert (d.rowid.to_numpy() == s.rowid[te].to_numpy()).all()
    d = d.assign(anchor=anchor)
    rows = []
    for (yr, bk), t in d.groupby(["season","book"]):
        for kind, g in [("all",t),("dec_mar",t[t.date.dt.month.isin([12,1,2,3])])]:
            if not len(g):
                continue
            go = g.anchor-g.open_total
            gc = g.anchor-g.close_total
            h = g.warmup_only
            # var(open error)-var(close error)=2cov(open error,move)-var(move)
            rows.append(dict(season=yr,book=bk,sample=kind,n=len(g), open_sd=go.std(),close_sd=gc.std(),
                open_bias=go.mean(), close_bias=gc.mean(), open_to_close_var_gain=go.var()-gc.var(),
                gap_move_corr=go.corr(g.y), gap_move_slope=go.cov(g.y)/go.var(),
                gap_hit=(go*g.y>0).sum()/g.y.ne(0).sum(), frozen_corr=h.corr(g.y),
                frozen_slope=h.cov(g.y)/h.var(), frozen_cov=h.cov(g.y),
                open_forecast_cov=h.cov(g.open_total), close_forecast_cov=h.cov(g.close_total),
                final_opener_corr=h.corr(g.total-g.open_total),
                final_close_corr=h.corr(g.total-g.close_total),
                final_close_mae=abs(g.total-g.close_total).mean(),
                final_open_mae=abs(g.total-g.open_total).mean()))
    pd.DataFrame(rows).to_csv(OUT/"fixed_anchor.csv", index=False)


def run():
    d = pd.read_parquet(OUT/"historical.parquet")
    x, w = check_sources(d)
    mix(x)
    source_table(d,x,w)
    fixed_market_free(x)


if __name__ == "__main__":
    run()
