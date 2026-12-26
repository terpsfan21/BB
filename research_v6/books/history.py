"""Questions 3 and 4 on the season archive: undated peer openers and opening juice, added to V4 walk-forward."""
import numpy as np
import pandas as pd
from research_v3.panel import fair
from research_v4.economics import grade
from research_v5.investigate.baselines import update
from research_v5.investigate.common import F, load as load_panel
from .stats import blocks, gap, mean, save, slope, test

DK, EB = 'DraftKings', 'ESPN BET'


def panel():
    """Explicit archive rows with V3 and V4 as published, juice in points of probability and undated peer gaps."""
    d = load_panel()
    if d.season.max() > 2026:
        raise ValueError('season 2027 must not be loaded')
    d['juice'] = (100*d['skew']).clip(-5, 5)
    d['implied'] = fair(d.open_total, d.open_over, d.open_under)-d.open_total
    o = pd.read_parquet(F/'odds_books.parquet')
    o = o[o.is_close_field & o.open_total.between(80, 250) & o.season.eq(2024) & o.book.ne(DK)]
    m = d.season.eq(2024) & d.book.eq(DK)
    for name, q in [('gap', o), ('gap_espn', o[o.book.eq(EB)]), ('gap_mgm', o[o.book.eq('MGM')])]:
        d.loc[m, name] = d.espn_id[m].map(q.groupby('espn_id').open_total.median())-d.open_total[m]
    c = pd.read_parquet('work3/identity/lines.parquet')
    c = c[c.verified_identity.fillna(False).astype(bool) & c.both & c.season.eq(2026) & c.book.eq('Bovada') & c.reported_open.between(80, 250)]
    c = c.drop_duplicates('muid', keep=False).set_index('muid').reported_open
    m = d.season.eq(2026) & d.book.eq(DK)
    d.loc[m, 'gap'] = d.muid[m].map(c)-d.open_total[m]
    return d


def picks(b, p, least=1.):
    """Per-game sums for picks of at least one point: count, changed, right, closing value, price-adjusted value, return."""
    z = grade(b.assign(pick=np.where(np.abs(p) >= least, p, 0.)), 'pick')
    on = z.side.ne(0).to_numpy()
    v = np.column_stack([on, on & (z.y != 0), on & (z.y*z.side > 0), z.clv, z.ev17, z.roi, on & z.ev17.notna()]).astype(float)
    return np.where(on[:, None], np.nan_to_num(v), 0.)


def refit(b, base, extra=None):
    """V4's weekly update without team terms: Mondays, games older than seven days, shrunk toward the base forecast."""
    return update(b, b[base].to_numpy(), extra=None if extra is None else b[[extra]].to_numpy(), teams=False, stable=True)


def add(b, base, extra, label, planned=(None, None), question=''):
    """Base forecast against the same forecast refitted weekly with one extra market term."""
    b = b[np.isfinite(b[extra])].reset_index(drop=True)
    y, old = b.y.to_numpy(), b[base].to_numpy()
    new, plain = refit(b, base, extra), refit(b, base)
    r = mean(b.week, np.abs(y-old)-np.abs(y-new), 0.)
    s = mean(b.week, np.abs(y-plain)-np.abs(y-new), 0.)
    if planned[0]:
        test(planned[0], f'{question}: {label}', r, 'MAE gain, points')
    u, v = picks(b, old), picks(b, new)
    part = slope(b.week, b[extra], y, given=[b[base]])
    res = lambda a: a-np.polyval(np.polyfit(old, a, 1), old)
    acc = lambda q: ((q*y) > 0).sum()/(y != 0).sum()
    row = dict(what=label, n=len(b), term_differs=b[extra].ne(0).mean(), r_move=np.corrcoef(b[extra], y)[0, 1], partial_r=np.corrcoef(res(b[extra].to_numpy()), res(y))[0, 1],
               partial_slope=part['est'], slope_lo=part['lo'], slope_hi=part['hi'], mae_base=np.abs(y-old).mean(), mae_new=np.abs(y-new).mean(),
               gain=r['est'], lo=r['lo'], hi=r['hi'], p=r['p'], gain_over_refit=s['est'], refit_lo=s['lo'], refit_hi=s['hi'], accuracy_base=acc(old), accuracy_new=acc(new), weeks=r['blocks'])
    for i, name in [(3, 'clv'), (4, 'price_clv'), (5, 'roi')]:
        k = 6 if i == 4 else 0
        g = gap(b.week, v[:, i], v[:, k], u[:, i], u[:, k])
        row.update({f'{name}_base': u[:, i].sum()/u[:, k].sum(), f'{name}_new': v[:, i].sum()/v[:, k].sum(), f'{name}_diff': g['est'], f'{name}_lo': g['lo'], f'{name}_hi': g['hi']})
        if name == 'roi' and planned[1]:
            test(planned[1], f'Return at 1 point or more: {label}', g, 'units per pick')
    row.update(picks_base=int(u[:, 0].sum()), picks_new=int(v[:, 0].sum()))
    return row


def disagreement(d):
    q = 'Undated peer gap added'
    a, b = (d[d.book.eq(DK) & d.season.eq(s)] for s in (2024, 2026))
    rows, t = [], 7
    for base in ('V4', 'V3'):
        for z, col, who in [(a, 'gap', '2024 median of other books'), (a, 'gap_espn', '2024 ESPN BET'), (a, 'gap_mgm', '2024 MGM'), (b, 'gap', '2026 Bovada')]:
            rows.append(add(z, base, col, f'{who} on {base}', (f'T{t}', None), q))
            t += 1
    save('archive_gap', rows)


def juice(d, dk):
    """Opening juice as a predictor of the move, against what the price already implies, and on top of V4."""
    rows, tests = [], {(DK, 2024): ('T15', 'T18', 'T22'), (DK, 2026): ('T16', 'T19', 'T23'), (EB, 2024): (None, 'T20', None), (EB, 2025): (None, 'T21', None)}
    live = dk[dk.close.notna()]
    live = live.assign(y=live.close-live.open, implied=fair(live.open, live.over, live.under)-live.open, juice=live['skew'], book=DK, season=2027, week=live.day)
    out = []
    for (book, s), (t_slope, t_gain, t_roi) in [*tests.items(), ((DK, 2027), ('T17', None, None))]:
        b = live if s == 2027 else d[d.book.eq(book) & d.season.eq(s)]
        name = f'{book} {s if s < 2027 else "December 2026, no scores used"}'
        ok = b.implied.notna()
        r = slope(b.week[ok], b.implied[ok], b.y[ok], null=1.)
        if t_slope:
            test(t_slope, f'Move on price-implied shift: {name}', r, 'points per implied point, against 1')
        on = b.juice.ne(0) & b.y.ne(0)
        h = mean(b.week[on], np.sign(b.juice[on]) == np.sign(b.y[on]))
        row = dict(set=name, n=len(b), unequal=b.juice.ne(0).mean(), mean_abs_implied=b.implied.abs().mean(), slope_per_implied_point=r['est'], slope_lo=r['lo'], slope_hi=r['hi'], p_against_1=r['p'],
                   r_move=b.juice.corr(b.y), changed_unequal=int(on.sum()), same_direction=h['est'], dir_lo=h['lo'], dir_hi=h['hi'], blocks=r['blocks'])
        if s < 2027:
            v = picks(b.reset_index(drop=True), np.sign(b.juice.to_numpy())*9)
            w = b.week.to_numpy()
            for i, k, c in [(3, 0, 'clv'), (4, 6, 'price_clv'), (5, 0, 'roi')]:
                m = mean(w, v[:, i], by=v[:, k])
                row.update({f'{c}_betting_juice_side': m['est'], f'{c}_lo': m['lo'], f'{c}_hi': m['hi']})
            out.append(add(b, 'V4', 'juice', f'{name} juice on V4', (t_gain, t_roi), 'Opening juice added'))
        rows.append(row)
    save('juice', rows)
    save('juice_on_v4', out)


def run(dk):
    d = panel()
    disagreement(d)
    juice(d, dk)
