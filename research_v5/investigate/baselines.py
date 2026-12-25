"""Non-basketball forecasts of the closing move, all fitted on information at least seven days old."""
from collections import defaultdict
import numpy as np
import pandas as pd
from research_v3.basket import early
from research_v3.openers.data import raw
from .common import KEY, SCRATCH, everything, load, profit, hits, ratio, save, sets, vigfree

TICK = .5
NAMES = {
    'unchanged': 'Line does not move',
    'always_up': 'Always up', 'always_down': 'Always down',
    'majority_season': 'Majority direction this season to Monday-7d',
    'majority_recent': 'Majority direction of the 14 days to Monday-7d',
    'majority_prior': 'Majority direction of the prior season',
    'price_wf': 'Opening number and juice, earlier seasons',
    'price_in': 'Opening number and juice, plus in-season update',
    'drift_team': 'In-season mean move and team mean moves only',
    'persist': 'Opening number, juice, in-season drift and team drift',
    'gap_pre': 'Raw pace x efficiency gap, earlier-season calibration',
    'gap_v3a': 'Ridge market-free projection gap, earlier-season calibration',
    'V3': 'V3 expanded ridge', 'V4': 'V4 weekly and team update', 'V5': 'Mean of V3 and V4'}
MARKET = ['always_up', 'always_down', 'majority_season', 'majority_recent', 'majority_prior', 'price_wf',
          'price_in', 'drift_team', 'persist']


def update(b, base, extra=None, teams=True, embargo=7, cap=1100, prior=300., team_prior=25., stable=False):
    """V4's weekly machinery with any base forecast. base=V3 and extra=None reproduces V4.

    Every Monday: shrink intercept, slope and extra terms on the same book and season, using only games
    dated before Monday less the embargo, then add shrunken team means of what is left.
    """
    base = np.asarray(base, float)
    E = np.empty((len(b), 0)) if extra is None else np.asarray(extra, float)
    X = np.column_stack([np.ones(len(b)), base, E])
    y = b.y.to_numpy(float)
    start = np.r_[0., 1., np.zeros(E.shape[1])]
    out = np.full(len(b), np.nan)
    week = b.week.to_numpy()
    t1, t2 = b.team1.to_numpy(), b.team2.to_numpy()
    row = pd.Series(np.arange(len(b)), index=b.index)
    kind = 'stable' if stable else 'quicksort'
    for w in np.unique(week):
        now = np.flatnonzero(week == w)
        past = b.date < pd.Timestamp(w) - pd.Timedelta(days=embargo)
        # V4 sorts by date with pandas' default (unstable) sort before taking the most recent rows.
        old = row.loc[b.loc[past, ['date']].sort_values('date', kind=kind).index].to_numpy()
        old = old[-cap:] if cap else old
        A = X[old]
        beta = np.linalg.solve(A.T@A + prior*np.eye(A.shape[1]), A.T@y[old] + prior*start)
        out[now] = X[now]@beta
        if not teams:
            continue
        s, n = defaultdict(float), defaultdict(int)
        for i, e in zip(old, y[old] - A@beta):
            for t in (t1[i], t2[i]):
                s[t] += e
                n[t] += 1
        eff = {t: s[t]/(n[t]+team_prior) for t in s}
        out[now] += [eff.get(t1[i], 0.) + eff.get(t2[i], 0.) for i in now]
    return out


def majority(b, fallback, span=None, least=30):
    """Sign of ups minus downs in the embargoed past, falling back to the prior-season direction."""
    out = np.full(len(b), float(fallback))
    for w in b.week.unique():
        cut = w - pd.Timedelta(days=7)
        h = b.y[(b.date < cut) & (b.y != 0) & (True if span is None else b.date >= cut - pd.Timedelta(days=span))]
        if len(h) >= least and np.sign(h).sum() != 0:
            out[b.week.eq(w)] = np.sign(np.sign(h).sum())
    return out


def price_terms(d):
    """Opening number, its square, juice and grid. Missing mixed-era juice is neutral."""
    z = (d.open_total - 145)/10
    juice = pd.Series(vigfree(d.open_over, d.open_under) - .5, index=d.index).fillna(0).clip(-.05, .05)*100
    return np.column_stack([z, z*z, juice, (d.open_total % 1 != 0).astype(float)])


def ols(a, y, ridge=1e-3):
    A = np.column_stack([np.ones(len(a)), a])
    P = np.eye(A.shape[1])*ridge*len(A)
    P[0, 0] = 0
    return np.linalg.solve(A.T@A + P, A.T@y)


def projection(lag):
    """V3A market-free walk-forward total, using ratings no newer than `lag` days before the game."""
    file = SCRATCH/f'v3a_lag{lag}.parquet'
    g = raw()
    if file.exists():
        s = pd.read_parquet(file).v3a
        if len(s) == len(g):
            return s
    x = early.design(early.snapshots(g, lag))
    p, _ = early.walk(g, x, g.total)
    p.rename('v3a').to_frame().to_parquet(file)
    return p


def build(fresh=True):
    """Attach every baseline to the explicit rows."""
    d = load()
    allrows = everything()
    allrows['v3a_gap'] = projection(4).to_numpy()[allrows.rowid] - allrows.open_total
    x = pd.read_parquet('work3/openers/x.parquet', columns=['pre'])
    allrows['pre_gap'] = x.pre.to_numpy()[allrows.rowid] - allrows.open_total
    d = d.merge(allrows[KEY + ['v3a_gap', 'pre_gap']], on=KEY, how='left', validate='1:1')
    P, A = price_terms(d), price_terms(allrows)
    y = allrows.move_actual.to_numpy()
    for k in ('price_wf', 'price_in', 'drift_team', 'persist', 'gap_pre', 'gap_v3a',
              'majority_season', 'majority_recent', 'majority_prior'):
        d[k] = np.nan
    d['always_up'], d['always_down'], d['unchanged'] = TICK, -TICK, 0.
    for (book, season), ix in d.groupby(['book', 'season']).groups.items():
        b = d.loc[ix].reset_index(drop=True)
        past = allrows.season.lt(season).to_numpy()
        fit = ols(A[past], y[past])
        wf = np.column_stack([np.ones(len(b)), P[ix]])@fit
        d.loc[ix, 'price_wf'] = wf
        d.loc[ix, 'price_in'] = update(b, wf, extra=P[ix], teams=False)
        d.loc[ix, 'persist'] = update(b, wf, extra=P[ix])
        d.loc[ix, 'drift_team'] = update(b, np.zeros(len(b)))
        for name, col in [('gap_pre', 'pre_gap'), ('gap_v3a', 'v3a_gap')]:
            use = past & np.isfinite(allrows[col].to_numpy()) & (allrows.season >= 2018).to_numpy()
            c = ols(allrows.loc[use, [col]].to_numpy(), y[use], 0)
            # Early games without a rating vintage get no call.
            d.loc[ix, name] = np.nan_to_num(c[0] + c[1]*b[col].to_numpy())
        # The last earlier season of this book, or the last mixed-source season when there is none.
        own = allrows[allrows.book.eq(book) & allrows.season.lt(season)]
        own = own if len(own) else allrows[allrows.season.lt(season)]
        last = own[own.season.eq(own.season.max())].move_actual
        prev = np.sign(np.sign(last).sum()) or 1.
        d.loc[ix, 'majority_prior'] = TICK*prev
        d.loc[ix, 'majority_season'] = TICK*majority(b, prev)
        d.loc[ix, 'majority_recent'] = TICK*majority(b, prev, span=14)
    if fresh:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        d.to_parquet(SCRATCH/'panel.parquet', index=False)
    return d


def score(d, k):
    """Directional, error and archived-price metrics for one forecast on one set of games."""
    y, p = d.y.to_numpy(), d[k].to_numpy()
    side = np.sign(p)
    h = hits(y, p)
    call = side != 0
    row = dict(n=len(d), changed=int((y != 0).sum()), mae=np.abs(p-y).mean())
    if not call.any():
        return row
    clv, roi = np.where(call, side*y, np.nan), profit(d, side)
    a, lo, hi, _ = ratio(d.week, h)
    up, dn = h[y > 0].mean(), h[y < 0].mean()
    row.update(acc=a, acc_lo=lo, acc_hi=hi, acc_flat_as_miss=np.nansum(h)/len(d), balanced=(up+dn)/2,
               clv=np.nanmean(clv), roi=np.nanmean(roi))
    for lab, s in [('over', 1), ('under', -1)]:
        m = side == s
        row.update({lab+'_n': int(m.sum()), lab+'_acc': np.nanmean(h[m]) if (m & (y != 0)).any() else np.nan,
                    lab+'_clv': clv[m].mean() if m.any() else np.nan, lab+'_roi': roi[m].mean() if m.any() else np.nan})
    m = np.abs(p) >= 1
    if m.any():
        _, rlo, rhi, _ = ratio(d.week[m], roi[m])
        row.update(n1=int(m.sum()), acc1=np.nanmean(h[m]), clv1=clv[m].mean(), roi1=roi[m].mean(), roi1_lo=rlo, roi1_hi=rhi)
    return row


def run():
    d = build()
    rows = [dict(**k, model=m, label=NAMES[m], **score(b, m)) for k, b in sets(d) for m in NAMES]
    return save('baselines', rows)


if __name__ == '__main__':
    print(run().to_string())
