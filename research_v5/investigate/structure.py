"""What the archived openers, closers and rows are: items 1-4, 7 and 8."""
import numpy as np
import pandas as pd
from .common import F, KEY, everything, est, fold, hits, ratio, save, sets, slope_corr


def quality(q):
    """How the opener, the close and V3 relate to each other and to the final total."""
    w = q.date.dt.to_period('W').dt.start_time
    y, fo, fc = q.move_actual, q.total - q.open_total, q.total - q.close_total
    s1, r1 = slope_corr(w, q.G, y)
    s2, r2 = slope_corr(w, q.G, fo)
    s3, r3 = slope_corr(w, q.G, fc)
    s4, _ = slope_corr(w, y, fo)
    a, lo, hi, _ = ratio(w, hits(y, q.G))
    win = np.sign(fo*q.G)
    return dict(n=len(q), acc=a, acc_lo=lo, acc_hi=hi, unchanged=(y == 0).mean(), mean_abs_move=y.abs().mean(),
                sd_move=y.std(), half_open=(q.open_total % 1 != 0).mean(), **est('r_move', r1),
                **est('slope_move', s1), **est('slope_final_minus_open', s2),
                **est('slope_final_minus_close', s3), **est('absorbed', s1/s2),
                final_win_rate=(win > 0).sum()/(win != 0).sum(), **est('r_final_minus_open', r2),
                **est('r_final_minus_close', r3), rmse_open=np.sqrt((fo**2).mean()),
                rmse_close=np.sqrt((fc**2).mean()), **est('slope_final_on_move', s4))


def openers(d):
    c = everything()
    c = c[c.G.notna() & c.source.isin(['mixed', 'explicit'])]
    save('opener_quality', [dict(book=b, season=s, **quality(q)) for (b, s), q in c.groupby(['book', 'season'])])
    rows = []
    for k, b in sets(d):
        eo, ec, m = b.open_total - b.F, b.close_total - b.F, b.y
        day = b.groupby('date')
        clump = lambda col: (day[col].agg(lambda s: s.value_counts().iloc[0]).sum()/len(b))
        rows.append(dict(**k, n=len(b), first=b.date.min().date(), last=b.date.max().date(),
            open_mean=b.open_total.mean(), open_sd=b.open_total.std(), close_mean=b.close_total.mean(),
            close_sd=b.close_total.std(), half_open=b.half_open.mean(), half_close=(b.close_total % 1 != 0).mean(),
            juice_equal=(b.open_over == b.open_under).mean(), hold=_hold(b.open_over, b.open_under).mean(),
            up=(m > 0).mean(), down=(m < 0).mean(), unchanged=(m == 0).mean(), mean_move=m.mean(),
            mean_abs=m.abs().mean(), median_abs=m.abs().median(), p90_abs=m.abs().quantile(.9),
            half_point_moves=(m.abs() == .5).mean(), over_8=(m.abs() > 8).mean(),
            open_minus_F=eo.mean(), sd_open_minus_F=eo.std(), sd_close_minus_F=ec.std(),
            r_open_F=b.open_total.corr(b.F), r_close_F=b.close_total.corr(b.F),
            explained_sd=m.std()*abs(m.corr(b.V3)), unexplained_sd=m.std()*np.sqrt(1-m.corr(b.V3)**2),
            same_day_mode_open=clump('open_total'), same_day_mode_close=clump('close_total')))
    save('openers', rows)


def _hold(a, b):
    from research_v3.panel import payout
    return 1/(1+payout(a)) + 1/(1+payout(b)) - 1


def _odds(seasons=(2024, 2025, 2026)):
    o = pd.read_parquet(F/'odds_books.parquet')
    return o[o.season.isin(seasons)]


def _cbbd():
    """Second provider's reported opener and last total. Not used by either model."""
    q = pd.read_parquet('work3/identity/lines.parquet')
    q = q[q.verified_identity.fillna(False).astype(bool) & q.both & q.season.ge(2024)]
    return q.drop_duplicates(['season', 'muid', 'book'], keep=False)


def books(d):
    """V3 scored on every other book's own opener, on the DraftKings fixtures of the same season."""
    rows = []
    for season in (2024, 2026):
        dk = d[d.book.eq('DraftKings') & d.season.eq(season)]
        f = fold(season)
        np.testing.assert_allclose(f(dk), dk.V3, atol=1e-8)
        o = _odds([season])
        o = o[o.is_close_field & o.open_total.between(80, 250)]
        src = [('ESPN', b, q[['espn_id', 'open_total', 'total']]) for b, q in o.groupby('book')]
        c = _cbbd()
        src += [('CBBD', b, q[['muid', 'reported_open', 'reported_total']]) for b, q in c[c.season.eq(season)].groupby('book')]
        for source, name, q in src:
            q.columns = [q.columns[0], 'o', 'c']
            z = dk.merge(q, on=q.columns[0], validate='1:1')
            if len(z) < 200:
                continue
            own = z.assign(open_total=z.o, close_total=z.c)
            p, y = f(own), (z.c - z.o).to_numpy()
            s, r = slope_corr(z.week, p, y)
            h, hd = hits(y, p), hits(z.y, z.V3)
            a, lo, hi, v = ratio(z.week, h)
            b, _, _, vd = ratio(z.week, hd)
            dl, dh = np.nanquantile(vd - v, [.025, .975])
            rows.append(dict(season=season, source=source, book=name, n=len(z), acc=a, acc_lo=lo, acc_hi=hi,
                dk_same_games=b, dk_minus_book=b-a, diff_lo=dl, diff_hi=dh, **est('r_move', r), **est('slope', s),
                acc_moves_1_plus=np.nanmean(h[np.abs(y) >= 1]), dk_moves_1_plus=np.nanmean(hd[z.y.abs() >= 1]),
                mean_abs=np.abs(y).mean(), unchanged=(y == 0).mean(), half_open=(z.o % 1 != 0).mean(),
                open_gap_to_dk=(z.o - z.open_total).abs().mean(), close_gap_to_dk=(z.c - z.close_total).abs().mean(),
                same_open=(z.o == z.open_total).mean(), same_close=(z.c == z.close_total).mean(),
                r_dkmove_opengap=z.y.corr(z.o - z.open_total)))
    save('books', rows)


def peers(d):
    """Is V3 only forecasting convergence to other books' openers? Peer clocks are unknown, so this is a diagnostic."""
    o = _odds()
    o = o[o.is_close_field & o.open_total.between(80, 250)]
    c = _cbbd()
    c = c[c.book.eq('Bovada')]
    rows = []
    for k, b in sets(d):
        q = o[o.season.eq(k['season']) & o.book.ne(k['book'])]
        med = q.groupby('espn_id').open_total.agg(['median', 'size'])
        if k['season'] == 2024:
            z, who = b.merge(med, left_on='espn_id', right_index=True).assign(peer=lambda t: t['median']), 'median of other books'
        elif k['season'] == 2026:
            z, who = b.merge(c[c.season.eq(2026)][['muid', 'reported_open']], on='muid').assign(peer=lambda t: t.reported_open), 'Bovada (CBBD)'
        else:
            continue
        g = z.peer - z.open_total
        on, off = g.ne(0), g.eq(0)
        r = z.assign(g=g)[['y', 'V3', 'g']].corr()
        part = (r.loc['y', 'V3'] - r.loc['y', 'g']*r.loc['V3', 'g'])/np.sqrt((1-r.loc['y', 'g']**2)*(1-r.loc['V3', 'g']**2))
        w = on & z.y.ne(0) & np.sign(g).ne(np.sign(z.V3))
        rows.append(dict(**k, peer=who, n=len(z), opener_differs=on.mean(), mean_abs_opener_gap=g.abs().mean(),
            mean_abs_close_gap=np.nan if k['season'] == 2024 else (z[['muid', 'close_total']].merge(c[c.season.eq(2026)], on='muid').eval('reported_total-close_total').abs().mean()),
            acc_peer_gap=np.nanmean(hits(z.y, g)[on]), acc_V3_same_games=np.nanmean(hits(z.y, z.V3)[on]),
            acc_V3_openers_equal=np.nanmean(hits(z.y, z.V3)[off]), acc_V3_when_they_disagree=np.nanmean(hits(z.y, z.V3)[w]),
            r_move_gap=r.loc['y', 'g'], r_move_V3=r.loc['y', 'V3'], r_V3_gap=r.loc['V3', 'g'], partial_r_move_V3=part))
    save('peers', rows)


def direction(d):
    """Season, month and week drift, and how much of the variance of moves it can explain."""
    rows = []
    for k, b in sets(d):
        parts = [('season', 'all', b)]
        parts += [('month', str(m), q) for m, q in b.groupby(b.date.dt.to_period('M'))]
        parts += [('week', str(m.date()), q) for m, q in b.groupby('week')]
        for unit, name, q in parts:
            ch = q.y != 0
            if len(q) < 30:
                continue
            rows.append(dict(**k, unit=unit, period=name, n=len(q), up_share=(q.y > 0).sum()/ch.sum(),
                mean_move=q.y.mean(), mean_abs=q.y.abs().mean(), acc_V3=np.nanmean(hits(q.y, q.V3)),
                acc_V4=np.nanmean(hits(q.y, q.V4)), acc_persist=np.nanmean(hits(q.y, q.persist))))
    save('direction', rows)
    icc = []
    for k, b in sets(d):
        for unit in ('date', 'week'):
            g = b.groupby(unit).y
            n, m, v = g.size(), g.mean(), g.var(ddof=1).fillna(0)
            within = (v*(n-1)).sum()/(len(b)-len(n))
            between = (n*(m-b.y.mean())**2).sum()/(len(n)-1)
            size = (len(b) - (n**2).sum()/len(b))/(len(n)-1)
            comp = max(0., (between-within)/size)
            best = np.maximum((b.y > 0).groupby(b[unit]).sum(), (b.y < 0).groupby(b[unit]).sum()).sum()/(b.y != 0).sum()
            icc.append(dict(**k, unit=unit, periods=len(n), f_ratio=between/within, drift_sd=np.sqrt(comp),
                            share_of_variance=comp/(comp+within), hindsight_majority_acc=best))
    save('drift', icc)


def grid(d):
    rows = []
    for k, b in sets(d):
        a = b.y.abs()
        fo, fc = b.half_open, b.close_total % 1 != 0
        for name, m in [('all', a.ge(0)), ('integer open', ~fo), ('half open', fo), ('half open and close', fo & fc),
                        ('integer open or close', ~(fo & fc)), ('drop half-point moves', a.ne(.5)),
                        ('moves of 1 or more', a.ge(1)), ('moves of 2 or more', a.ge(2)),
                        ('equal juice', b.open_over.eq(b.open_under)), ('unequal juice', b.open_over.ne(b.open_under))]:
            q = b[m]
            if len(q) < 50:
                continue
            row = dict(**k, subset=name, n=len(q), share=len(q)/len(b), unchanged=(q.y == 0).mean(),
                       half_moves=(q.y.abs() == .5).mean(), mean_abs=q.y.abs().mean())
            for c in ('V3', 'V4', 'persist', 'price_wf'):
                row['acc_'+c] = np.nanmean(hits(q.y, q[c]))
            rows.append(row)
    save('grid', rows)


def source(d):
    """Provider fields, missingness, equality and swap tests against the second provider."""
    o, c = _odds(), _cbbd()
    c['book'] = c.book.replace({'Draft Kings': 'DraftKings'})
    rows = []
    for k, b in sets(d):
        q = o[o.book.eq(k['book']) & o.season.eq(k['season'])]
        e = q[q.is_close_field & q.open_total.notna()]
        same = e.open_total.eq(e.total)
        z = b.merge(c[['season', 'muid', 'book', 'reported_open', 'reported_total']], on=['season', 'muid', 'book'])
        moved = z.open_total.ne(z.close_total)
        lost = e[~e.espn_id.isin(b.espn_id)]
        rows.append(dict(**k, archive_rows=len(q), explicit_close=q.is_close_field.mean(), open_missing=q.open_total.isna().mean(),
            open_price_missing=q.open_over.isna().mean(), open_equals_close=same.mean(),
            open_close_and_prices_equal=(same & e.open_over.eq(e.over_odds) & e.open_under.eq(e.under_odds)).mean(),
            duplicate_book_rows=int(q.duplicated('espn_id').sum()), graded=len(b), not_graded=len(lost),
            not_graded_unchanged=lost.open_total.eq(lost.total).mean(), graded_unchanged=(b.y == 0).mean(),
            not_graded_mean_abs=(lost.total - lost.open_total).abs().mean(), graded_mean_abs=b.y.abs().mean(),
            cbbd_games=len(z), cbbd_same_open=z.open_total.eq(z.reported_open).mean(),
            cbbd_same_close=z.close_total.eq(z.reported_total).mean(),
            cbbd_open_absdiff=(z.open_total - z.reported_open).abs().mean(),
            cbbd_close_absdiff=(z.close_total - z.reported_total).abs().mean(),
            swapped=int((moved & z.open_total.eq(z.reported_total) & z.close_total.eq(z.reported_open)).sum()),
            open_matches_their_close_only=int((moved & z.open_total.eq(z.reported_total) & z.open_total.ne(z.reported_open)).sum()),
            acc_V3_cbbd_labels=np.nanmean(hits(z.reported_total - z.reported_open, z.V3)) if len(z) else np.nan,
            acc_V3_same_games=np.nanmean(hits(z.y, z.V3)) if len(z) else np.nan))
    save('source', rows)


def selection(d):
    """Share of Division I games graded, by season and stratum, with accuracy in each stratum."""
    g = pd.read_parquet(F/'games.parquet', columns=['season', 'muid', 'date', 'neutral', 'game_type'])
    p = pd.read_parquet(F/'p2_games.parquet', columns=['season', 'muid', 'majors'])
    g = g[g.season.ge(2024)].merge(p, on=['season', 'muid'], validate='1:1')
    levels = lambda t: [('all', t.season.ge(0))] + [(f'majors={v}', t.majors.eq(v)) for v in (0, 1, 2)] + \
        [(v, t.game_type.eq(v)) for v in ('nonconf', 'conf', 'conf_tourney', 'postseason')] + \
        [('neutral', t.neutral.eq(1))] + \
        [(m, t.date.dt.month.isin(v)) for m, v in [('Nov', [11]), ('Dec', [12]), ('Jan', [1]), ('Feb', [2]), ('Mar-Apr', [3, 4])]] + \
        [('from Nov 24', t.date.ge(pd.to_datetime((t.season-1).astype(str) + '-11-24')))]
    rows = []
    for k, b in sets(d):
        s = g[g.season.eq(k['season'])]
        for (name, m), (_, u) in zip(levels(b), levels(s)):
            q = b[m]
            row = dict(**k, stratum=name, graded=len(q), division1=int(u.sum()), coverage=len(q)/max(1, u.sum()), mix=len(q)/len(b))
            if len(q) >= 50:
                row.update({'acc_'+c: np.nanmean(hits(q.y, q[c])) for c in ('V3', 'V4', 'persist')}, mean_abs=q.y.abs().mean())
            rows.append(row)
    save('selection', rows)


def matching(d):
    """Wrong-game openers would sit far from both the projection and other books."""
    rng = np.random.default_rng(88)
    o = _odds()
    o = o[o.is_close_field & o.open_total.between(80, 250)]
    c = _cbbd()
    rows = []
    for k, b in sets(d):
        peer = b[KEY + ['espn_id', 'open_total', 'close_total']].merge(
            o[o.season.eq(k['season']) & o.book.ne(k['book'])][['espn_id', 'open_total', 'total']], on='espn_id', suffixes=('', '_p'))
        alt = b.merge(c[c.book.eq('Bovada') & c.season.eq(k['season'])][['muid', 'reported_open', 'reported_total']], on='muid')
        po = pd.concat([peer.groupby('rowid').agg(o=('open_total', 'first'), c=('close_total', 'first'), po=('open_total_p', 'median'), pc=('total', 'median')),
                        alt.set_index('rowid')[['open_total', 'close_total', 'reported_open', 'reported_total']].set_axis(['o', 'c', 'po', 'pc'], axis=1)])
        po = po[~po.index.duplicated()]
        # Openers handed to another game on the same day show what mismatches would look like.
        wrong = b.groupby('date').open_total.transform(lambda s: rng.permutation(s.to_numpy()))
        far = lambda s: (s - b.F).abs().gt(15)
        both = b[far(b.open_total) & ~far(b.close_total)]
        keep = b.y.abs() <= 8
        pair = b.assign(pair=[tuple(sorted(t)) for t in zip(b.team1, b.team2)])
        rep = pair.groupby('pair').open_total.agg(['first', 'last', 'size']).query('size>1')
        shuffled_r = np.corrcoef(rep['first'], rng.permutation(rep['last']))[0, 1] if len(rep) > 5 else np.nan
        tip = pd.to_datetime(b.tip_utc, utc=True).dt.tz_convert('America/New_York').dt.tz_localize(None).dt.normalize()
        rows.append(dict(**k, n=len(b), duplicate_games=int(b.duplicated('rowid').sum()), duplicate_events=int(b.duplicated('espn_id').sum()),
            tip_date_matches=(tip == b.date).mean(), moves_over_8=int((~keep).sum()),
            open_far_from_F=int(far(b.open_total).sum()), close_far_from_F=int(far(b.close_total).sum()),
            wrong_pairing_far=far(wrong).mean(), open_far_close_near=len(both),
            peer_games=len(po), open_off_peers_by_8=int((po.o - po.po).abs().gt(8).sum()), close_off_peers_by_8=int((po.c - po.pc).abs().gt(8).sum()),
            rematches=len(rep), rematch_r=rep['first'].corr(rep['last']) if len(rep) > 5 else np.nan, rematch_r_shuffled=shuffled_r,
            acc_V3=np.nanmean(hits(b.y, b.V3)), acc_V3_no_outliers=np.nanmean(hits(b.y, b.V3)[keep]),
            acc_V4=np.nanmean(hits(b.y, b.V4)), acc_V4_no_outliers=np.nanmean(hits(b.y, b.V4)[keep])))
    save('matching', rows)
    # A close captured in play would track the final score too well once the line has moved a lot.
    rows = []
    for k, b in sets(d):
        for lo, hi in [(0, .1), (.1, 1.6), (1.6, 3.1), (3.1, 5.1), (5.1, 99)]:
            q = b[b.y.abs().ge(lo) & b.y.abs().lt(hi)]
            if len(q) >= 30:
                e = q.total - q.close_total
                rows.append(dict(**k, move_from=lo, move_to=hi, n=len(q), rmse_close=np.sqrt((e**2).mean()),
                                 rmse_open=np.sqrt(((q.total-q.open_total)**2).mean()), within_2=e.abs().le(2).mean()))
    save('close_quality', rows)


def run(d):
    openers(d)
    books(d)
    peers(d)
    direction(d)
    grid(d)
    source(d)
    selection(d)
    matching(d)
