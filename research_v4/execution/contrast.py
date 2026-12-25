"""Descriptive group differences with paired UTC day resampling."""
import numpy as np
import pandas as pd
from .paths import load, OUT, DK, replay, economics


def compare(g, day, counts, field, left, right):
    """Return differences in rates. Positive values imply a higher rate in the first group."""
    v = g[field]
    def stats(selector):
        x = v[selector].dropna()
        z = x.groupby(g.utc).agg(['sum','count']).reindex(day,fill_value=0)
        values = counts @ z.to_numpy(dtype=float)
        draws = np.divide(values[:,0],values[:,1],out=np.full(len(values),np.nan),where=values[:,1]>0)
        return len(x),x.mean(),int(z['count'].gt(0).sum()),draws
    nl,ml,dl,l = stats(left)
    nr,mr,dr,r = stats(right)
    diffs = l-r
    ok = np.isfinite(diffs)
    bounds = np.quantile(diffs[ok],[.025,.975]) if min(dl,dr)>=4 and ok.sum()>=.95*len(counts) else (np.nan,np.nan)
    return dict(left_n=nl,right_n=nr,left_days=dl,right_days=dr,left_rate=ml,right_rate=mr,
                difference=ml-mr,lo=bounds[0],hi=bounds[1],valid_draws=int(ok.sum()))


def run():
    d = load()
    _, z = replay(d)
    z = economics(z[z.venue == DK])
    z['exact_if_seen'] = z.exact.astype(float).where(z.seen)
    z['strike_if_seen'] = z.strike_seen.astype(float).where(z.seen)
    z['signed_loss_if_paired'] = z.point_loss.where(z.actual.notna())
    z['future_seen'] = z.pl_event.isin(z.loc[(z.minutes==60)&z.seen,'pl_event'])
    z['exact_common60'] = z.exact.astype(float).where(z.future_seen)
    day = d.utc.unique()
    counts = np.random.default_rng(945).multinomial(len(day),np.full(len(day),1/len(day)),4000)
    rows, panel = [], []
    for h,g in z.groupby('minutes'):
        for label,left,right in [('at_least_half_minus_smaller',g.mag>=.5,g.mag<.5),
                                 ('at_least_one_minus_smaller',g.mag>=1,g.mag<1),
                                 ('correct_minus_incorrect',g.result=='correct',g.result=='incorrect')]:
            for endpoint in ['exact','seen','loss_seen','exact_if_seen','strike_if_seen',
                             'exact_common60','signed_loss_if_paired','loss17']:
                rows.append(dict(minutes=h,contrast=label,endpoint=endpoint,
                                 **compare(g,day,counts,endpoint,left,right)))
        # Fixed common follow-up removes changing cohort composition, while selecting survivors.
        b = g[g.future_seen]
        p = b[b.actual.notna()]
        panel.append(dict(minutes=h,common_paths=len(b),retained=b.exact.sum(),retention=b.exact.mean(),
                          common_pairs=len(p),signed_loss=p.point_loss.mean(),ev_loss=p.loss17.mean()))
    pd.DataFrame(rows).to_csv(OUT/'contrast.csv',index=False)
    pd.DataFrame(panel).to_csv(OUT/'common60.csv',index=False)


if __name__ == '__main__':
    run()
