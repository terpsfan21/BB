"""Three leakage checks: training dates, shuffled targets, and altered future rows."""
import numpy as np
import pandas as pd
from .candidates import NAMES, build
from .data import RESULTS, attach_v4

SHUFFLES = 20
POINTS = ['V3', 'V4', *NAMES]


def cutoffs(log):
    """No training label may be on or after Monday minus seven days, or come from the target season's future."""
    seen = log.last_training_date.notna()
    assert (log.last_training_date[seen] < log.cutoff[seen]).all()
    assert (log.cutoff == log.week-pd.Timedelta(days=7)).all()
    assert (log.prior_last_season < log.season).all()
    return dict(check='training dates', weeks_checked=len(log), violations=0,
                smallest_gap_days=int((log.week-log.last_training_date)[seen].dt.days.min()))


def future(d, share=.5, seed=77):
    """Replace every later label, forecast and price with noise; earlier forecasts must not move."""
    rng = np.random.default_rng(seed)
    base, _, _ = build(d)
    rows = []
    for (book, year), b in d[d.source == 'explicit'].groupby(['book', 'season']):
        cut = b.date.sort_values().iloc[int(len(b)*share)]
        bad = d.copy()
        late = ((d.date >= cut) | (d.season > year)).to_numpy()
        bad.loc[late, 'move_actual'] = rng.choice(np.arange(-8, 8.5, .5), late.sum())
        for k, s in (('G', 3.), ('sk', .1)):
            bad.loc[late, k] = rng.normal(0, s, late.sum())
        bad = attach_v4(bad)
        new, _, _ = build(bad, targets=[(book, year)])
        ref = base[(base.book == book) & (base.season == year)].reset_index(drop=True)
        assert (ref.rowid == new.rowid).all()
        early = (ref.date < cut).to_numpy()
        cols = POINTS+[k+'_sig' for k in POINTS]
        gap = np.abs(ref[cols].to_numpy()-new[cols].to_numpy())
        assert gap[early].max() < 1e-12
        assert gap[~early].max() > .1
        rows.append(dict(check='altered future', book=book, season=year, rows_altered=int(late.sum()),
                         earlier_forecasts=int(early.sum()), largest_change_before=float(gap[early].max()),
                         largest_change_after=float(gap[~early].max())))
    return rows


def shuffled(d, draws=SHUFFLES, seed=505):
    """Permute the movement among games of the same book and week, then rebuild V4 and every candidate.

    A permutation keeps each week's average move, so a forecast that is right about the week as a whole keeps
    a little skill. The second version also removes the weekly average, which is the strict null.
    """
    return pd.concat([_shuffled(d, draws, seed, c) for c in (False, True)], ignore_index=True)


def _shuffled(d, draws, seed, centred):
    rng = np.random.default_rng(seed)
    blocks = list(d.groupby(['season', 'book', 'monday']).indices.values())
    y0 = d.move_actual.to_numpy()
    acc = {}
    for r in range(draws+1):
        q = d.copy()
        if r:
            y = y0.copy()
            for ix in blocks:
                y[ix] = y0[rng.permutation(ix)]
                if centred:
                    y[ix] -= y[ix].mean()
            q['move_actual'] = y
        out, _, _ = build(attach_v4(q))
        for (book, year), b in out.groupby(['book', 'season']):
            t = b.move_actual.to_numpy()
            for k in POINTS:
                p = b[k].to_numpy()
                live = (t != 0) & (p != 0)
                up, down = live & (t > 0), live & (t < 0)
                big = np.abs(p) >= 1
                acc.setdefault((book, year, k), []).append((
                    .5*((p[up] > 0).mean()+(p[down] < 0).mean()), np.abs(t).mean()-np.abs(t-p).mean(),
                    (t*np.sign(p))[big].mean() if big.any() else np.nan))
    rows = []
    for (book, year, k), v in acc.items():
        v = np.array(v)
        real, null = v[0], v[1:]
        picks = null[np.isfinite(null[:, 2]), 2]      # shuffled models often make no 1-point call at all
        rows.append(dict(null='week average removed' if centred else 'shuffled within week', book=book,
                         season=year, model=k, shuffles=draws, balanced_real=real[0],
                         balanced_shuffled=null[:, 0].mean(), balanced_shuffled_max=null[:, 0].max(),
                         mae_gain_real=real[1], mae_gain_shuffled=null[:, 1].mean(),
                         mae_gain_shuffled_max=null[:, 1].max(), clv_real=real[2],
                         shuffles_with_picks=len(picks), clv_shuffled=picks.mean() if len(picks) else np.nan,
                         clv_shuffled_max=picks.max() if len(picks) else np.nan))
    return pd.DataFrame(rows)


def run(d, log):
    a = pd.DataFrame([cutoffs(log), *future(d)])
    a.to_csv(RESULTS/'leakage_dates_and_future.csv', index=False, float_format='%.6g')
    s = shuffled(d)
    s.to_csv(RESULTS/'leakage_shuffle.csv', index=False, float_format='%.6g')
    return a, s
