"""Static sensitivity only. Retain the original selections and prices, move the entry line."""
import numpy as np
import pandas as pd
from .cutoff import OUT, interval


def evaluate(d, drift, fixed=None):
    """Independent one-unit settlement, including pushes at an integer."""
    if drift < 0 or not np.isfinite(drift) or not (d.G.abs() >= 1).all():
        raise ValueError('require a one-point signal and a nonnegative drift')
    s = np.sign(d.G)
    entry = d.open_total + s * drift
    price = np.where(s > 0, d.open_over, d.open_under) if fixed is None else np.full(len(d), fixed)
    if not (np.isfinite(price) & (np.abs(price) >= 100)).all() or not np.isfinite(
            d[['G','open_total','close_total','total']]).all().all():
        raise ValueError('need complete lines, scores and two-sided quotes')
    margin = (d.total-entry)*s
    payoff = np.where(price > 0, price/100, -100/price)
    ret = np.select([margin > 0, margin < 0], [payoff, -1], default=0.)
    edge = (d.close_total-entry)*s
    return dict(n=len(d), wins=int((margin > 0).sum()), losses=int((margin < 0).sum()),
                pushes=int((margin == 0).sum()), roi=ret.mean(), clv=edge.mean(),
                ahead=(edge > 0).mean(), tied=(edge == 0).mean(),
                **interval(d, ret))


def run():
    d = pd.read_parquet(OUT/'candidates.parquet')
    d = d[(d.source == 'explicit') & (d.book == 'DraftKings')].copy()
    assert len(d) == d.rowid.nunique() == 9012 and set(d.season) == {2024, 2026}
    assert np.allclose(d.move_actual, d.close_total-d.open_total)
    selected = d[d.G.abs() >= 1]
    rows = []
    for year, b in list(selected.groupby('season')) + [('pooled', selected)]:
        for side, q in [('both', b), ('over', b[b.G>0]), ('under', b[b.G<0])]:
            for fixed in (None, -110, -115, -120):
                for drift in (0, .5, 1, 1.5, 2, 2.5, 3):
                    rows.append(dict(season=year, side=side, pricing=fixed or 'listed',
                                     drift=drift, **evaluate(q, drift, fixed)))
    out = pd.DataFrame(rows)
    assert (out.n == out.wins+out.losses+out.pushes).all()
    assert (out.groupby(['season','side','pricing'],sort=False).roi.diff().dropna() <= 1e-12).all()
    base = pd.read_csv(OUT/'sides.csv').query("book=='DraftKings' and model=='G' and threshold==1")
    for r in base.itertuples():
        a = out[(out.season==r.season)&(out.side==r.side)&(out.pricing=='listed')&(out.drift==0)]
        np.testing.assert_allclose(a[['n','wins','losses','pushes','roi','clv']].values[0],
                                   [r.games,r.wins,r.losses,r.pushes,r.roi,r.signed_clv])
    out.to_csv(OUT/'erosion.csv',index=False)


if __name__ == '__main__':
    run()
