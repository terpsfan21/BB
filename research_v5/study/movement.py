"""Scores for the V5J movement distribution against simpler distributions."""
import numpy as np
import pandas as pd
from research_v4.distribution import GRID, calibrate, count, predict
from .data import EMBARGO, SRC, publish
from .metrics import interval

EVENTS = {'moves up': GRID > 0, 'moves at least 1 point': np.abs(GRID) >= 1, 'unchanged': GRID == 0}


def climatology(d, prior):
    """Trailing same-book distribution without any forecast. Same embargo and cap as the candidates."""
    p0 = count(prior.move_actual.to_numpy())
    p0 = p0*min(1, 1100/p0.sum())
    out = np.empty((len(d), len(GRID)))
    for w in np.unique(d.monday):
        past = d[d.date < pd.Timestamp(w)-EMBARGO].tail(1100)
        c = p0+count(past.move_actual.to_numpy())+.05
        out[(d.monday == w).to_numpy()] = c/c.sum()
    return out


def crps(p, y):
    """Exact for a distribution on the half-point grid."""
    return .5*((p.cumsum(1)-(GRID[None] >= y[:, None]))**2).sum(1)


def run(frames, d, pmf):
    raw = pd.read_parquet(SRC/'candidates.parquet').dropna(subset=['G'])
    rows, cal = [], []
    for f in frames:
        b = f.d
        y = np.clip(b.move_actual.to_numpy(float), -15, 15)
        ours = pmf[b.index_in_build.to_numpy()]
        prior = raw[raw.season < f.season]
        models = {'V5J': ours, 'V4 recent table on V3': predict(prior, b, f.season, f.book, 'recent'),
                  'No forecast (trailing average)': climatology(b, prior)}
        score = {k: crps(p, y) for k, p in models.items()}
        for k, p in models.items():
            assert np.allclose(p.sum(1), 1)
            c = p.cumsum(1)
            q = lambda a: GRID[(c < a).sum(1).clip(max=len(GRID)-1)]
            rec = dict(book=f.book, season=f.season, model=k, n=len(y), crps=score[k].mean(),
                       mae_expected=np.abs(p@GRID-y).mean(), mae_median=np.abs(q(.5)-y).mean(),
                       coverage80=((y >= q(.1)) & (y <= q(.9))).mean(), width80=(q(.9)-q(.1)).mean())
            for base in models:
                if base != k:
                    g = score[base]-score[k]
                    w = np.bincount(f.week, g, f.W)
                    n = np.bincount(f.week, minlength=f.W)
                    lo, hi = interval((f.draws@w)/(f.draws@n))
                    tag = 'climatology' if base.startswith('No') else 'V5J' if base == 'V5J' else 'V4_table'
                    rec.update({f'crps_gain_vs_{tag}': g.mean(), f'crps_gain_vs_{tag}_lo': lo, f'crps_gain_vs_{tag}_hi': hi})
            for e, mask in EVENTS.items():
                pe = p[:, mask].sum(1).clip(1e-5, 1-1e-5)
                ye = mask[np.rint(2*y+30).astype(int)].astype(float)
                a, s = calibrate(ye, pe)
                tag = e.replace(' ', '_')
                rec.update({tag+'_observed': ye.mean(), tag+'_predicted': pe.mean(),
                            tag+'_logloss': -(ye*np.log(pe)+(1-ye)*np.log1p(-pe)).mean(),
                            tag+'_brier': ((pe-ye)**2).mean(), tag+'_cal_intercept': a, tag+'_cal_slope': s})
                bins = np.minimum((pe*10).astype(int), 9)
                for j in np.unique(bins):
                    m = bins == j
                    cal.append(dict(book=f.book, season=f.season, model=k, event=e, bin=j/10, n=int(m.sum()),
                                    predicted=pe[m].mean(), observed=ye[m].mean()))
            rows.append(rec)
    return publish(pd.DataFrame(rows), 'distribution_scores'), publish(pd.DataFrame(cal), 'distribution_calibration')
