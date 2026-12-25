"""Historical checks on V4's changing accuracy and team corrections.

All inputs are existing development predictions. Rebuild from the V3 column,
without fitting V3. Dates are game dates, not verifiable information receipts.
The common-grid and movement-mix comparisons condition on the realized close
and are diagnostics only, never features, filters or prospective strata.
"""
from pathlib import Path
import numpy as np
import pandas as pd

OUT = Path("work5/validation")
KEY = ["book", "season", "date", "rowid"]


def archive():
    p = pd.read_parquet("work4/candidates.parquet", columns=KEY + [
        "team1", "team2", "espn_id", "open_total", "close_total", "move_actual",
        "G", "is_close_field", "open_over", "open_under"])
    q = pd.read_parquet("work4/regime.parquet", columns=KEY + ["weekly", "team"])
    d = p[p.book.isin(q.book.unique())].merge(q, on=KEY, how="outer",
                                            validate="one_to_one", indicator=True)
    if not d._merge.eq("both").all() or d.duplicated(["book", "season", "espn_id"]).any():
        raise ValueError("unmatched or repeated games")
    if not np.isfinite(d[["weekly", "team", "G", "move_actual"]]).all().all():
        raise ValueError("ungradable prediction")
    if not (d.close_total - d.open_total).eq(d.move_actual).all():
        raise ValueError("movement label mismatch")
    return d.sort_values(KEY).reset_index(drop=True)


def fit(h, q):
    """Weekly calibration followed by school residual shrinkage."""
    x = np.column_stack((np.ones(len(h)), h.G))
    y = (h.move_actual - h.G).to_numpy()
    b = np.linalg.solve(x.T @ x + 300 * np.eye(2), x.T @ y)
    error = y - x @ b
    schools = pd.Series(np.tile(error, 2), index=np.r_[h.team1, h.team2])
    by = schools.groupby(level=0)
    effect = by.sum() / (25 + by.size())
    weekly = q.G + b[0] + b[1] * q.G
    return weekly, weekly + q.team1.map(effect).fillna(0) + q.team2.map(effect).fillna(0)


def replay(g, order="archive", quarantine=False):
    """Only same book-season, strictly before Monday minus seven days.

    The reference selects the last 1100 after a date-only quicksort on the
    eligible prefix. A permanent row ID as tie breaker is a sensitivity run.
    Excluding a gross move here affects later weekly fits, never V3 weights.
    """
    if g[["book", "season"]].drop_duplicates().shape[0] != 1:
        raise ValueError("mixed history")
    g = g.sort_values(["date", "rowid"])
    out = []
    for monday, q in g.groupby(g.date - pd.to_timedelta(g.date.dt.weekday, unit="D")):
        h = g[g.date < monday - pd.Timedelta(days=7)]
        if quarantine:
            h = h[h.move_actual.abs() < 30]
        if order == "archive":
            h = h.sort_values("date", kind="quicksort")
        elif order != "rowid":
            raise ValueError(order)
        h = h.tail(1100)
        weekly, team = fit(h, q)
        out.append(pd.DataFrame(dict(weekly=weekly, team=team, history=len(h),
                                     last_label=pd.Series(h.date.max(), index=q.index, dtype='datetime64[ns]'),
                                     monday=monday)))
    return pd.concat(out).reindex(g.index)


def ratio(a, b):
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b != 0)


def values(s):
    n, u, d, tp, tn, base, week, mae, gb, gw, fixes, breaks = s.T
    return dict(games=n, moves=u+d, flat=n-u-d, correct=tp+tn,
                up_recall=ratio(tp, u), down_recall=ratio(tn, d),
                balanced=(ratio(tp, u) + ratio(tn, d)) / 2,
                all_favorable=(tp+tn)/n, acc=ratio(tp+tn, u+d),
                versus_v3=ratio(tp+tn-base, u+d), versus_weekly=ratio(tp+tn-week, u+d),
                v4_mae=mae/n, mae_gain_v3=gb/n, mae_gain_weekly=gw/n,
                fixes_v3=fixes, breaks_v3=breaks)


def score(g, draws=0, seed=171):
    y = g.move_actual.to_numpy()
    a, b, c = (g[col].to_numpy() for col in ["G", "weekly", "team"])
    hit, v3 = y*c > 0, y*a > 0
    err = abs(c-y)
    m = np.column_stack((np.ones(len(y)), y>0, y<0, hit & (y>0), hit & (y<0),
                         v3, y*b>0, err, abs(y-a)-err, abs(y-b)-err, hit & ~v3, ~hit & v3))
    ix, weeks = pd.factorize(g.date.dt.to_period("W-SUN"))
    sums = np.zeros((len(weeks), m.shape[1]))
    np.add.at(sums, ix, m)
    stats = dict(weeks=len(weeks), **values(sums.sum(axis=0)))
    if draws:
        rng = np.random.default_rng(seed)
        sample = rng.multinomial(len(weeks), np.ones(len(weeks))/len(weeks), size=draws) @ sums
        for key, x in values(sample).items():
            if key in ["acc", "balanced", "versus_v3", "versus_weekly", "mae_gain_v3", "mae_gain_weekly"]:
                stats[key+"_lo"], stats[key+"_hi"] = np.nanquantile(x, [.025, .975])
    return stats


def matched(g):
    return g[g.date.dt.month.isin([12, 1, 2, 3]) & g.is_close_field.eq(True)
             & g.open_total.mod(1).eq(.5) & g.close_total.mod(1).eq(.5)]


def composition(d, draws=10000):
    """Symmetric decomposition: differences in hit rates vs mix in 4 movement bins."""
    rng = np.random.default_rng(376)
    counts, cells = [], []
    for season, g in matched(d[d.book.eq("DraftKings") & d.move_actual.ne(0)]).groupby("season"):
        idx, w = pd.factorize(g.date.dt.to_period("W-SUN"))
        bins = g.move_actual.abs().clip(upper=4).to_numpy(int)-1
        n = np.zeros((len(w), 4))
        hit = np.zeros_like(n)
        np.add.at(n, (idx, bins), 1)
        np.add.at(hit, (idx, bins), (g.move_actual*g.team > 0).to_numpy(int))
        weights = np.vstack((np.ones(len(w)), rng.multinomial(len(w), np.ones(len(w))/len(w), draws)))
        total = weights @ n
        rates = ratio(weights @ hit, total)
        mass = total / total.sum(axis=1, keepdims=True)
        counts.append((mass, rates))
        for j in range(4):
            cells.append(dict(season=season, absolute_points=["1","2","3","4+"][j],
                              moves=total[0,j], weight=mass[0,j], accuracy=rates[0,j]))
    (p, a), (q, b) = counts
    terms = dict(difference=q*b-p*a, within_size=(p+q)*(b-a)/2, mix=(q-p)*(a+b)/2)
    out = []
    for name, v in terms.items():
        s = v.sum(axis=1)
        lo, hi = np.nanquantile(s[1:], [.025, .975])
        out.append(dict(term=name, estimate=s[0], lo=lo, hi=hi, valid_draws=np.isfinite(s[1:]).sum()))
    return pd.DataFrame(cells), pd.DataFrame(out)


def run():
    d = archive()
    OUT.mkdir(parents=True, exist_ok=True)
    levels, strata, replays, schools = [], [], [], []
    for i, ((book, season), g) in enumerate(d.groupby(["book","season"])):
        label = dict(book=book, season=season)
        ref = replay(g)
        if ((ref.monday-ref.last_label).dt.days <= 7).any():
            raise AssertionError("embargo")
        delta = (ref[["weekly","team"]]-g[["weekly","team"]]).abs().max().max()
        if delta > 1e-10:
            raise AssertionError(f"archive mismatch {book} {season} {delta} check date tie ordering")
        levels.append(dict(**label, max_error=delta, **score(g, 10000, seed=501+i)))
        for field, z in [("month", g.date.dt.strftime("%Y-%m")),
                         ("equal_open_price", g.open_over.eq(g.open_under)),
                         ("history", pd.cut(ref.history, [-1, 0, 1099, 1100], labels=["cold","partial","full"])),
                         ("explicit_close", g.is_close_field)]:
            for value, group in g.groupby(z, observed=True):
                strata.append(dict(**label, feature=field, value=value, **score(group)))
        common = matched(g)
        if len(common):
            strata.append(dict(**label, feature="dec_mar_half_explicit", value=True, **score(common, 10000, seed=901+i)))
        for variant in ["rowid", "quarantine_30"]:
            if variant == "quarantine_30" and not g.move_actual.abs().ge(30).any():
                continue
            test = replay(g, "rowid") if variant == "rowid" else replay(g, quarantine=True)
            tmp = g.assign(weekly=test.weekly, team=test.team)
            if variant == "quarantine_30":
                tmp = tmp[tmp.move_actual.abs()<30]
            old, new = g.loc[tmp.index, "team"], tmp.team
            replays.append(dict(**label, variant=variant,
                                max_shift=(old-new).abs().max(),
                                changed_sign=(old*new<0).sum(),
                                changed_gate=(old.abs().ge(1)!=new.abs().ge(1)).sum(),
                                **score(tmp)))
        # Exclude appearances from grading only. No refitting of either model.
        inc = (g.move_actual-g.weekly).abs() - (g.move_actual-g.team).abs()
        by = pd.Series(np.tile(inc, 2), index=np.r_[g.team1,g.team2]).groupby(level=0)
        remainder = (inc.sum()-by.sum())/(len(g)-by.size())
        block = inc.groupby(g.date.dt.to_period("W-SUN"))
        lost = (inc.sum()-block.sum())/(len(g)-block.size())
        schools.append(dict(**label, schools=len(remainder), gain=inc.mean(),
                            omit_one_school_min=remainder.min(), omit_one_school_max=remainder.max(),
                            omit_one_week_min=lost.min(), omit_one_week_max=lost.max()))
    cells, parts = composition(d)
    for name, rows in dict(summary=levels, strata=strata, sensitivity=replays, concentration=schools,
                           common_cells=cells, year_gap=parts).items():
        pd.DataFrame(rows).to_csv(OUT / (name+".csv"), index=False)


if __name__ == "__main__":
    run()
