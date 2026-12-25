"""Walk-forward V5 candidates.

Every forecast for a Monday week uses two sources of labels only:
  prior     all rows from seasons strictly before the target season (2018 onward, any book)
  trailing  same book, same season, date < Monday - 7 days, most recent 1,100 records
V5A, the agreement groups and monthly V3/V4 errors were looked at first. V5B to V5M were then written down
and scored once, without later changes. K, L and M were prompted by that first look.

Each candidate has a `point` (used for closing-total error on every game) and a `signal` (used for
directional picks; zero means the rule passes). They differ only for the filters C, D, E and I.
"""
import numpy as np
import pandas as pd
from research_v4.distribution import GRID, count
from .data import EMBARGO

NAMES = {
    'V5A': 'Simple mean of V3 and V4',
    'V5B': 'Weighted mean, weight picked by lowest earlier MAE',
    'V5C': 'Mean, only when V3 and V4 agree on direction',
    'V5D': 'V3 pick confirmed by V4 direction',
    'V5E': 'V4 pick confirmed by V3 direction',
    'V5F': 'Inverse trailing-error-variance weights',
    'V5G': 'Separate recalibration for up and down calls',
    'V5H': 'Dynamic weight from trailing embargoed games',
    'V5I': 'Mean, passing when V3 and V4 disagree a lot',
    'V5J': 'Expected move from an empirical distribution',
    'V5K': 'Mean plus opener-price skew (extra)',
    'V5L': 'V3 until 300 embargoed games, then V4 (extra)',
    'V5M': 'Smaller of the two when they agree, else zero (extra)',
}
FILTERS = ('V5C', 'V5D', 'V5E', 'V5I')
CAP = 1100          # trailing records, inherited from V4
PSEUDO = 300        # shrinkage strength, inherited from V4
WGRID = np.round(np.arange(0, 1.01, .1), 1)      # weight on V3
CENTERS = np.round(np.arange(-5, 5.01, .1), 1)   # forecast grid of the distribution model


def kernel():
    """Gaussian kernel over the forecast, wider in the sparse tails."""
    h = .35+.15*np.abs(CENTERS)
    k = np.exp(-.5*((CENTERS[:, None]-CENTERS[None])/h[:, None])**2)
    return k


KERNEL = kernel()


def cell(m):
    return np.rint((np.clip(m, -5, 5)+5)*10).astype(int)


def cells(m, y):
    """Counts by forecast cell and half-point movement."""
    j = np.rint(2*np.clip(y, -15, 15)+30).astype(int)
    return np.bincount(cell(m)*len(GRID)+j, minlength=len(CENTERS)*len(GRID)).reshape(len(CENTERS), -1).astype(float)


def pmf_table(prior_counts, trailing_counts):
    """Prior seasons carry the weight of at most CAP games; trailing games carry full weight."""
    n = prior_counts.sum()
    c = prior_counts*min(1, CAP/max(n, 1))+trailing_counts
    base = c.sum(0)+.05
    base = base/base.sum()
    t = KERNEL@c+10*base          # ten pseudo-games at the overall distribution
    return t/t.sum(1, keepdims=True)


def side_moments(mean, diff, y):
    """Normal-equation blocks for calls above and below zero: y ~ 1, mean, V4-V3."""
    out = []
    for up in (True, False):
        s = (mean > 0) == up
        x = np.column_stack([np.ones(s.sum()), mean[s], diff[s]])
        out.append((x.T@x, x.T@y[s], int(s.sum())))
    return out


def side_fit(prior, trailing):
    beta = []
    for (a, b, n), (c, d, _) in zip(prior, trailing):
        w = min(1, CAP/max(n, 1))
        lam = PSEUDO*np.eye(3)
        beta.append(np.linalg.solve(w*a+c+lam, w*b+d+lam@np.array([0., 1., 0.])))
    return beta


def build(d, targets=None, distribution=True):
    """Return target rows with candidate columns, per-week parameters, and the predicted PMFs."""
    d = d.reset_index(drop=True)
    v3, v4, y = (d[k].to_numpy(float) for k in ('V3', 'V4', 'move_actual'))
    mean, diff = (v3+v4)/2, v4-v3
    season, dates = d.season.to_numpy(), d.date.to_numpy()
    sk = d.sk.fillna(0).to_numpy(float)
    explicit = (d.source == 'explicit').to_numpy()
    abs_err = np.abs(v3[:, None]*WGRID+v4[:, None]*(1-WGRID)-y[:, None])
    points = {k: np.full(len(d), np.nan) for k in NAMES}
    signals = {k: np.full(len(d), np.nan) for k in FILTERS}
    pmf = np.full((len(d), len(GRID)), np.nan) if distribution else None
    log = []
    keys = targets or [k for k, _ in d[explicit].groupby(['book', 'season'])]
    for book, year in keys:
        old = season < year
        assert old.any() and season[old].max() < year
        p_abs = abs_err[old].sum(0)
        p_mse = np.array([np.mean((v[old]-y[old])**2) for v in (v3, v4)])
        p_d2 = np.mean(diff[old]**2)
        p_gap = np.quantile(np.abs(diff[old]), .75)
        p_side = side_moments(mean[old], diff[old], y[old])
        p_cells = cells(mean[old], y[old])
        ox = old & explicit
        p_skew = np.array([sk[ox]@(y-mean)[ox], sk[ox]@sk[ox]])
        own = np.flatnonzero((season == year) & (d.book == book).to_numpy())
        for w in np.unique(d.monday.to_numpy()[own]):
            ix = own[d.monday.to_numpy()[own] == w]
            cut = np.datetime64(pd.Timestamp(w)-EMBARGO)
            past = own[dates[own] < cut]
            past = past[np.argsort(dates[past], kind='stable')]
            tail = past[-CAP:]
            assert not len(past) or dates[past].max() < cut
            a, b, m, g = v3[ix], v4[ix], mean[ix], diff[ix]
            agree = a*b > 0
            points['V5A'][ix] = m
            wb = WGRID[np.argmin(p_abs+abs_err[past].sum(0))]
            points['V5B'][ix] = wb*a+(1-wb)*b
            points['V5C'][ix], signals['V5C'][ix] = m, np.where(agree, m, 0)
            points['V5D'][ix], signals['V5D'][ix] = a, np.where(agree, a, 0)
            points['V5E'][ix], signals['V5E'][ix] = b, np.where(agree, b, 0)
            mse = np.array([((v[tail]-y[tail])**2).sum() for v in (v3, v4)])
            mse = (mse+PSEUDO*p_mse)/(len(tail)+PSEUDO)
            wf = (1/mse[0])/(1/mse).sum()
            points['V5F'][ix] = wf*a+(1-wf)*b
            beta = side_fit(p_side, side_moments(mean[tail], diff[tail], y[tail]))
            x = np.column_stack([np.ones(len(ix)), m, g])
            points['V5G'][ix] = np.where(m > 0, x@beta[0], x@beta[1])
            wh = (diff[tail]@(y-v3)[tail]+PSEUDO*p_d2*.5)/(diff[tail]@diff[tail]+PSEUDO*p_d2)
            wh = float(np.clip(wh, 0, 1))
            points['V5H'][ix] = a+wh*g
            q = np.quantile(np.abs(diff[tail]), .75) if len(tail) >= PSEUDO else p_gap
            points['V5I'][ix], signals['V5I'][ix] = m, np.where(np.abs(g) <= q, m, 0)
            s = p_skew+np.array([sk[past]@(y-mean)[past], sk[past]@sk[past]])
            slope = s[0]/(s[1]+.1)
            points['V5K'][ix] = m+slope*sk[ix]
            points['V5L'][ix] = b if len(past) >= PSEUDO else a
            points['V5M'][ix] = np.where(agree, np.sign(m)*np.minimum(np.abs(a), np.abs(b)), 0)
            if distribution:
                table = pmf_table(p_cells, cells(mean[tail], y[tail]))
                pmf[ix] = table[cell(m)]
                points['V5J'][ix] = pmf[ix]@GRID
            log.append(dict(book=book, season=year, week=pd.Timestamp(w), n=len(ix), prior_rows=int(old.sum()),
                            prior_last_season=int(season[old].max()), trailing_rows=len(past),
                            last_training_date=pd.Timestamp(dates[past].max()) if len(past) else pd.NaT,
                            cutoff=pd.Timestamp(cut), weight_v3_B=wb, weight_v3_F=wf, weight_v3_H=1-wh,
                            gap_limit_I=q, skew_slope_K=slope,
                            up_intercept=beta[0][0], up_slope=beta[0][1], up_diff=beta[0][2],
                            down_intercept=beta[1][0], down_slope=beta[1][1], down_diff=beta[1][2]))
    keep = np.isin(np.arange(len(d)), np.concatenate(
        [np.flatnonzero((season == s) & (d.book == b).to_numpy()) for b, s in keys]))
    out = d[keep].copy()
    for k, v in points.items():
        if k == 'V5J' and not distribution:
            continue
        out[k] = v[keep]
        out[k+'_sig'] = signals[k][keep] if k in signals else v[keep]
        assert out[k].notna().all() and out[k+'_sig'].notna().all()
    for k in ('V3', 'V4'):
        out[k+'_sig'] = out[k]
    return out.reset_index(drop=True), pd.DataFrame(log), pmf[keep] if distribution else None
