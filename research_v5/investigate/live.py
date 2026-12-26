"""Is the archived opener the number a live poller would have met? December 9-22, 2026, already-inspected data."""
import numpy as np
import pandas as pd
from .baselines import ols, projection
from .common import everything, hits, save

HOURS = (.17, .5, 1, 2, 4, 8, 12, 20)


def frame():
    q = pd.read_csv('work3/speed/predictions.csv')
    q['observed'] = pd.to_datetime(q.observed, utc=True)
    q['tip'] = pd.to_datetime(q.tip, utc=True)
    return q


def describe(name, o, c, gap, over, under, coef):
    """The same descriptive quantities for the archive and for the live feed."""
    ok = np.isfinite(c)
    y = c - o
    p = coef[0] + coef[1]*gap
    ch = ok & (y != 0)
    h = hits(y.where(ok, 0), p)
    n = int(ch.sum())
    a = np.nanmean(h[ch])
    r = np.corrcoef(y[ok & np.isfinite(gap)], gap[ok & np.isfinite(gap)])[0, 1]
    return dict(panel=name, n=len(o), graded=int(ok.sum()), open_mean=o.mean(), open_sd=o.std(), half_open=(o % 1 != 0).mean(),
        juice_equal=(over == under).mean(), distinct_over_prices=int(over.nunique()), unchanged=(y[ok] == 0).mean(),
        up_share=(y[ch] > 0).mean(), mean_move=y[ok].mean(), mean_abs=y[ok].abs().mean(), sd_move=y[ok].std(),
        acc_v3a_gap=a, acc_se=np.sqrt(a*(1-a)/n), r_move_v3a_gap=r, r_open_v3a=o.corr(gap + o))


def reference(d, seen, days=14, least=300):
    """How unusual is the live correlation next to every 14-day stretch of the archive?"""
    rows = []
    for (book, season), b in d.dropna(subset=['v3a_gap']).groupby(['book', 'season']):
        r = []
        for a in np.sort(b.date.unique()):
            w = b[(b.date >= a) & (b.date < a + pd.Timedelta(days=days))]
            if len(w) >= least:
                r.append(w.v3a_gap.corr(w.y))
        r = np.array(r)
        rows.append(dict(book=book, season=season, windows=len(r), minimum=r.min(), p05=np.quantile(r, .05),
                         median=np.median(r), live_value=seen, share_of_windows_at_or_below_live=(r <= seen).mean()))
    save('live_reference', rows)


def run(d):
    q = frame()
    a = everything()
    gap = projection(4).to_numpy()[a.rowid] - a.open_total.to_numpy()
    use = a.season.between(2018, 2026).to_numpy() & np.isfinite(gap)
    wf = {}
    for s in (2024, 2025, 2026, 2027):
        m = use & a.season.lt(s).to_numpy()
        wf[s] = ols(gap[m][:, None], a.move_actual.to_numpy()[m], 0)
    rows = []
    for book, s in [('DraftKings', 2024), ('ESPN BET', 2024), ('ESPN BET', 2025), ('DraftKings', 2026)]:
        b = d[d.book.eq(book) & d.season.eq(s)]
        for lab, m in [('Dec 9-22', b.date.between(f'{s-1}-12-09', f'{s-1}-12-22')), ('season', b.season.eq(s))]:
            z = b[m]
            rows.append(describe(f'{book} {s} archive, {lab}', z.open_total, z.close_total, z.v3a_gap, z.open_over, z.open_under, wf[s]))
    g1, g2 = q.pre_model - q.opening, q.pre_model - q.reported_open
    live = [('DraftKings 2027 live, first seen to last number within 5 min of tip', q, q.opening, q.closing, g1),
            ('DraftKings 2027 ESPN open field to ESPN close field, same games', q, q.reported_open, q.reported_close, g2)]
    b = q[q.bracket]
    live.append(('DraftKings 2027 live, launch bracketed by a poll 105-135 s earlier', b, b.opening, b.closing, g1[q.bracket]))
    for name, z, o, c, g in live:
        rows.append(describe(name, o, c, g, z.over_price, z.under_price, wf[2027]))
    save('live', rows)
    reference(d.assign(v3a_gap=np.where(d.v3a_gap.abs() < 1e-12, np.nan, d.v3a_gap)), rows[-2]['r_move_v3a_gap'])

    both = q.closing.notna()
    diff = q.opening - q.reported_open
    nature = [('games with a first live number and an ESPN open field', len(q)),
              ('share where first seen equals the ESPN open field', q.same_open.mean()),
              ('same share when the launch is bracketed by polls', b.same_open.mean()),
              ('largest absolute difference', diff.abs().max()),
              ('mean absolute difference', diff.abs().mean()),
              ('last live number equals the ESPN close field', (q.closing == q.reported_close)[both].mean()),
              ('mean absolute difference at the close', (q.closing - q.reported_close)[both].abs().mean()),
              ('median hours from first number to tip', q.mins.median()/60),
              ('10th percentile hours to tip', q.mins.quantile(.1)/60), ('90th percentile hours to tip', q.mins.quantile(.9)/60),
              ('share with the basketball inputs fixed before the first quote of any book', q.before_all.mean())]
    save('live_nature', [dict(measure=k, value=float(v)) for k, v in nature])

    t = pd.read_parquet('work3/totals.parquet', columns=['obs_ts_utc', 'pl_event', 'book', 'point', 'valid', 'tip'])
    t = t[t.book.eq('DraftKings') & t.valid & (t.obs_ts_utc < t.tip)].sort_values('obs_ts_utc')
    start = b[b.closing.notna()][['pl_event', 'observed', 'opening', 'closing']]
    path = []
    for h in HOURS:
        w = start.assign(at=(start.observed + pd.Timedelta(hours=h)).astype('datetime64[ns, UTC]')).sort_values('at')
        z = pd.merge_asof(w, t[['obs_ts_utc', 'pl_event', 'point']].astype({'obs_ts_utc': 'datetime64[ns, UTC]'}),
                          left_on='at', right_on='obs_ts_utc', by='pl_event')
        z = z[z.point.notna()]
        side, move = np.sign(z.closing - z.opening), z.point - z.opening
        final = (z.closing - z.opening).abs().sum()
        path.append(dict(hours_after_first=h, games=len(z), share_changed=move.ne(0).mean(), mean_abs_change=move.abs().mean(),
                         share_of_final_move_done=(side*move).sum()/final))
    save('live_path', path)
