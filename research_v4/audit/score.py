"""Movement skill and one-unit archive settlements. No liquidity or fill assumptions."""
import numpy as np
import pandas as pd
from .fit import OUT, DK, ESPN

REPS = 2500
RATES = ["acc", "balanced", "mcc", "gain", "corr", "roi", "edge_majority", "signed_move"]


def divide(a, b):
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b != 0)


def columns(d, name="refit"):
    p = d[name].to_numpy(float)
    y = d.y.to_numpy(float)
    if not np.isfinite(p).all() or (p == 0).any():
        raise ValueError("Need a finite, nonzero signed prediction")
    price = np.where(p > 0, d.open_over, d.open_under)
    settled = np.isfinite(price) & d.total.notna().to_numpy()
    margin = np.sign(p)*(d.total-d.open_total).to_numpy()
    unit = np.where(margin > 0, np.where(price < 0, -100/price, price/100), np.sign(margin))
    return pd.DataFrame(dict(n=np.ones(len(p)), up=y>0, down=y<0, flat=y==0, over=p>0,
        tp=(p>0)&(y>0), tn=(p<0)&(y<0), fp=(p>0)&(y<0), fn=(p<0)&(y>0),
        mae=abs(y-p), hold_mae=abs(y), signed_move=np.sign(p)*y, sq=(y-p)**2,
        ps=p, ys=y, pp=p*p, yy=y*y, py=p*y,
        graded=settled, wins=settled&(margin>0), losses=settled&(margin<0),
        pushes=settled&(margin==0), units=np.where(settled, unit, 0.),
        half_open=d.open_total.to_numpy()%1 == .5,
        half_close=d.close_total.to_numpy()%1 == .5,
        half_both=((d.open_total.to_numpy()%1 == .5) & (d.close_total.to_numpy()%1 == .5)),
        equal_price=d.open_over.eq(d.open_under).to_numpy()), dtype=float)


def metrics(a):
    n, up, down = a["n"], a["up"], a["down"]
    moved = up+down
    tp, tn, fp, fn = (a[c] for c in ["tp", "tn", "fp", "fn"])
    acc = divide(tp+tn, moved)
    majority = divide(np.maximum(up, down), moved)
    vy = np.maximum(0., a["yy"]*n-a["ys"]**2)
    vp = np.maximum(0., a["pp"]*n-a["ps"]**2)
    return dict(n=n, up=up, down=down, flat=a["flat"], over=a["over"], changed=moved,
        up_share=up/n, down_share=down/n, flat_share=a["flat"]/n, over_share=a["over"]/n,
        tp=tp, tn=tn, fp=fp, fn=fn, correct=tp+tn, acc=acc,
        hold_flat_acc=a["flat"]/n, always_up=divide(up,moved), always_down=divide(down,moved),
        majority=majority, edge_majority=acc-majority, all_hit=(tp+tn)/n,
        up_recall=divide(tp,up), down_recall=divide(tn,down),
        balanced=.5*(divide(tp,up)+divide(tn,down)),
        mcc=divide(tp*tn-fp*fn, np.sqrt((tp+fp)*(tn+fn)*up*down)),
        mae=a["mae"]/n, hold_mae=a["hold_mae"]/n,
        gain=(a["hold_mae"]-a["mae"])/n, rmse=np.sqrt(a["sq"]/n),
        signed_move=a["signed_move"]/n, corr=divide(a["py"]*n-a["ps"]*a["ys"],np.sqrt(vy*vp)),
        slope=divide(a["py"]*n-a["ps"]*a["ys"], vp),
        pred_mean=a["ps"]/n, move_mean=a["ys"]/n, pred_sd=np.sqrt(vp)/n, move_sd=np.sqrt(vy)/n,
        graded=a["graded"], wins=a["wins"], losses=a["losses"], pushes=a["pushes"],
        units=a["units"], roi=divide(a["units"],a["graded"]),
        half_open=a["half_open"], half_close=a["half_close"], half_both=a["half_both"],
        equal_price=a["equal_price"])


def values(a):
    return {k:float(v) for k,v in metrics(a.sum()).items()}


def resample(a, d, rng, week=False):
    grouped = d.date.dt.to_period("W") if week else d.date
    daily = a.groupby(grouped.to_numpy()).sum()
    # Draw dates with replacement. Keep all games on a sampled date together.
    n = len(daily)
    counts = rng.multinomial(n, np.full(n,1/n), size=REPS)
    return metrics(dict(zip(daily.columns, (counts@daily.to_numpy()).T)))


def intervals(b, prefix=""):
    out = {}
    for k in RATES:
        sample = b[k][np.isfinite(b[k])]
        if len(sample):
            out[prefix+k+"_lo"], out[prefix+k+"_hi"] = np.quantile(sample, [.025, .975])
    return out


def summarize(d, name="refit", seed=None, week=False):
    a = columns(d, name)
    row = values(a)
    row["dates"] = d.date.nunique()
    if seed is not None:
        row.update(intervals(resample(a, d, np.random.default_rng(seed))))
        if week:
            row.update(intervals(resample(a, d, np.random.default_rng(seed), True), "week_"))
    return row


def compare(d, first, second, name="refit", other=None, week=False):
    """Paired clusters for two signals on the same games, independent for different years."""
    other = other or name
    aa, bb = columns(first,name), columns(second,other)
    a, b = values(aa), values(bb)
    rng = np.random.default_rng(604)
    u = resample(aa, first, rng, week)
    if np.array_equal(first.rowid,second.rowid):
        rng = np.random.default_rng(604)
    v = resample(bb, second, rng, week)
    return dict(contrast=d, block="week" if week else "day", n1=len(first), n2=len(second),
                **{k:b[k]-a[k] for k in RATES},
                **intervals({k:v[k]-u[k] for k in RATES}))


def run():
    d = pd.read_parquet(OUT/"historical.parquet")
    d = d[d.source.eq("explicit")].copy()
    pools = pd.read_csv(OUT/"fits.csv").model.unique().tolist() + ["placebo"]
    rows, summaries, diffs, paired, calendar = [], [], [], [], []
    for (book, yr), t in d.groupby(["book", "season"]):
        key = dict(book=book, season=yr)
        for floor in (0, 1):
            g = t[t.refit.abs().ge(floor)]
            for side, sub in [("both",g), ("over",g[g.refit>0]), ("under",g[g.refit<0])]:
                rows.append(dict(**key, min_move=floor, side=side,
                                 **summarize(sub, seed=yr, week=True)))
        a = columns(t)
        boot = resample(a, t, np.random.default_rng(7))
        for name in pools:
            if t[name].isna().all():
                continue
            c = columns(t, name)
            results = values(c)
            sample = resample(c, t, np.random.default_rng(7))
            selected = t[t[name].abs().ge(1)]
            if len(selected):
                score = summarize(selected, name)
                results.update({"at1_"+m:score[m] for m in ["n","acc","gain","signed_move","roi"]})
            summaries.append(dict(**key, model=name, **results, **intervals(sample)))
            paired.append(dict(**key, model=name,
                        **{k:results[k]-values(a)[k] for k in ["acc","gain"]},
                        **intervals({k:sample[k]-boot[k] for k in RATES})))
        for month, u in t.groupby(t.date.dt.month):
            calendar.append(dict(**key, month=month, start=u.date.min(), end=u.date.max(),
                                 **summarize(u)))
    for book in [DK, ESPN]:
        a = d[d.book.eq(book)&d.season.eq(2024)]
        b = d[d.book.eq(book)&d.season.eq(2026)]
        for week in (False, True):
            for cut in (0,1):
                diffs.append(compare(f"{book} 2026 minus 2024 min{cut}",
                    a[a.refit.abs()>=cut], b[b.refit.abs()>=cut], week=week))
            diffs.append(compare(f"{book} frozen year effect", a,b,"warmup_only",week=week))
            diffs.append(compare(f"{book} update on 2026", b,b,"warmup_only","refit",week))
    for name, tab in [("season_sides",rows), ("training_pools",summaries), ("pool_minus_refit",paired),
                      ("year_contrasts",diffs), ("months",calendar)]:
        pd.DataFrame(tab).to_csv(OUT/f"{name}.csv", index=False, float_format="%.10g")


if __name__ == "__main__":
    run()
