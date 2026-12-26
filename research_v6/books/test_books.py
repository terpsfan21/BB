"""Blind cutoff, censoring on examples with known answers, order of books, and the embargo."""
import numpy as np
import pandas as pd
import pytest
from research_v6.books import feed as fd, history, order, speed, stats


def test_blind_drops_late_quotes_and_late_games():
    q = pd.DataFrame([('a', '2026-12-24T12:21:59Z', '2026-12-24T12:22:00Z'), ('a', '2026-12-24T12:22:00Z', '2026-12-24T12:22:00Z'),
                      ('b', '2026-12-20T00:00:00Z', '2026-12-24T12:22:01Z'),
                      ('c', '2026-12-20T00:00:00Z', '2026-12-21T00:00:00Z'), ('c', '2026-12-20T00:02:00Z', '2026-12-26T00:00:00Z')],
                     columns=['pl_event', 'obs_ts_utc', 'commence_utc'])
    for c in ('obs_ts_utc', 'commence_utc'):
        q[c] = fd.utc(q[c])
    z = fd.blind(q)
    assert list(z.pl_event) == ['a'] and (z.obs_ts_utc < fd.BLIND).all()
    assert fd.BLIND == pd.Timestamp('2026-12-24T12:22:00Z')
    assert max(fd.DAYS) == '2026-12-24' and min(fd.DAYS) == '2026-12-09'


@pytest.mark.skipif(not fd.RAW.exists(), reason='private archive not present')
def test_loaded_archive_respects_the_cutoff(monkeypatch):
    opened, read = [], pd.read_csv
    monkeypatch.setattr(pd, 'read_csv', lambda f, *a, **k: opened.append(str(f)) or read(f, *a, **k))
    q, polls, _ = fd.load()
    assert q.obs_ts_utc.max() < fd.BLIND and q.commence_utc.max() <= fd.BLIND and polls.max() < fd.BLIND
    assert len(opened) == 17 and not any(x in f for f in opened for x in ('12-25', '12-26', 'v5_ops', 'private_collector'))


def board(*quotes, sec=(0, 120, 240, 360, 3600, 3720)):
    """quotes: (poll, book, total, over, under, provider age). One game, tip two hours after the first poll."""
    polls = pd.DatetimeIndex(pd.Timestamp('2026-12-15T20:00:00Z')+pd.to_timedelta(np.array(sec), unit='s'))
    q = pd.DataFrame(quotes, columns=['poll', 'book', 'point', 'price1', 'price2', 'age']).assign(game='g', commence_utc=polls[0]+pd.Timedelta(hours=2))
    return fd.Feed(q, polls)


def life(f, book='DraftKings', **kw):
    o = f.openers[f.openers.book.eq(book)]
    return tuple(speed.lifetimes(f, o, **kw).iloc[0])


def test_loss_gap_and_missing_quote():
    dk = lambda k, p, u=-110, age=5: (k, 'DraftKings', p, -110, u, age)
    # Seen at polls 1-3, changed only after the hour-long gap: censored at step 2, lost somewhere in steps 3 to 29.
    f = board(dk(1, 140.5), dk(2, 140.5), dk(3, 140.5), dk(4, 141.5), dk(5, 141.5))
    assert f.openers.exact.all() and life(f) == (2, 0, 2, 29)
    # Price-only change counts for the under and not for the number or the over.
    f = board(dk(1, 140.5), dk(2, 140.5, -115), dk(3, 141.5))
    assert life(f) == (2, 1, 1, 2)
    assert life(f, terms='number and over price')[:2] == (2, 1) and life(f, terms='number and under price')[:2] == (1, 1)
    # A missing quote censors, or is a loss in the strict version. A stale quote is not an observation.
    f = board(dk(1, 140.5), dk(3, 141.5))
    assert life(f) == (0, 0, 0, 2) and life(f, pull_is_loss=True)[:2] == (1, 1)
    f = board(dk(1, 140.5), dk(2, 141.5, age=500), dk(3, 141.5))
    assert life(f)[:2] == (1, 1) and life(f, max_age=180) == (0, 0, 0, 2)


def test_opener_behind_a_gap_has_no_launch_time_and_order_is_dated():
    a, b, c = (4, 'DraftKings', 140.5, -110, -110, 5), (2, 'FanDuel', 141.5, -110, -110, 5), (4, 'BetMGM', 141.5, -110, -110, 5)
    f = board(a, b, c)
    o = f.openers.set_index('book')
    assert not o.exact['DraftKings'] and o.exact['FanDuel']
    first = dict(zip(f.openers.book, zip(f.openers.poll, f.openers.exact)))
    assert order.relation(f, first, 'FanDuel', 'DraftKings') == 'before' and order.relation(f, first, 'DraftKings', 'FanDuel') == 'after'
    assert order.relation(f, first, 'DraftKings', 'BetMGM') == 'unknown' and order.relation(f, first, 'DraftKings', 'Pinnacle') == 'never'


def test_book_outage_is_not_absence():
    sec = np.arange(4)*120.
    q = pd.DataFrame(dict(game=['x', 'x', 'y'], poll=[0, 3, 0]))
    assert list(fd.outages(sec, q, pd.Series(dict(x=1e4, y=100.)))) == [False, True, True, False]
    assert not fd.outages(sec, q[q.game.eq('y')], pd.Series(dict(x=1e4, y=100.))).any()


def test_kaplan_meier_known_answer():
    z = pd.DataFrame(dict(step=[1, 1, 2, 3, 3], lost=[1, 0, 1, 1, 0]))
    s = np.column_stack(speed.tally(z)).sum(0).astype(float)
    np.testing.assert_allclose([speed.km(s, k) for k in (1, 2, 3, 10)], [4/5, 4/5*2/3, 4/5*2/3/2, 4/5*2/3/2])


def test_turnbull_equals_kaplan_meier_without_gaps_and_uses_intervals():
    left, right = np.array([0, 1, 1, 2, 3]), np.array([1, np.inf, 2, 3, np.inf])
    s = speed.turnbull(left, right, np.ones((1, 5)), iters=5000)[0]
    np.testing.assert_allclose(s[:2], [4/5, 4/5*2/3], atol=1e-6)
    # Half the games changed in a gap between steps 2 and 60, half never did.
    s = speed.turnbull(np.array([2, 2, 120, 120]), np.array([60, 60, np.inf, np.inf]), np.ones((1, 4)))[0]
    np.testing.assert_allclose(s[[0, 1, 5, 6]], [1, 1, .5, .5], atol=1e-9)


def test_refit_uses_only_labels_older_than_monday_minus_seven_days():
    r = np.random.default_rng(3)
    d = pd.DataFrame(dict(date=pd.Timestamp('2025-12-01')+pd.to_timedelta(np.sort(r.integers(0, 70, 800)), unit='D'), V4=r.normal(size=800), gap=r.normal(size=800)))
    d['y'], d['week'], d['team1'], d['team2'] = d.V4+d.gap+r.normal(size=800), d.date.dt.to_period('W').dt.start_time, 'a', 'b'
    w = np.sort(d.week.unique())[5]
    late = d.assign(y=np.where(d.date >= w-pd.Timedelta(days=7), 99., d.y))
    just = d.assign(y=np.where(d.date == w-pd.Timedelta(days=8), 99., d.y))
    now = d.week.eq(w).to_numpy()
    np.testing.assert_array_equal(history.refit(d, 'V4', 'gap')[now], history.refit(late, 'V4', 'gap')[now])
    assert np.abs(history.refit(d, 'V4', 'gap')-history.refit(just, 'V4', 'gap'))[now].min() > 0
    first = (d.week <= d.week.min()+pd.Timedelta(days=7)).to_numpy()
    np.testing.assert_allclose(history.refit(d, 'V4', 'gap')[first], d.V4[first])


def test_block_statistics():
    r = np.random.default_rng(5)
    x, day = r.normal(size=3000), r.integers(0, 30, 3000)
    y = 2*x+r.normal(size=3000)
    s = stats.slope(day, x, y, null=2.)
    assert abs(s['est']-np.polyfit(x, y, 1)[0]) < 1e-9 and s['lo'] < 2 < s['hi'] and s['p'] > .01
    assert stats.slope(day, x, y)['p'] < 1e-10
    np.testing.assert_allclose(stats.holm([.01, .04, np.nan, .02]), [.03, .04, np.nan, .04])


def test_published_tables_are_aggregates():
    with pytest.raises(ValueError):
        stats.save('never', [dict(game='x', n=9)])
    for f in stats.RESULTS.glob('*.csv'):
        t = pd.read_csv(f)
        assert not {'game', 'pl_event', 'espn_id', 'muid', 'rowid', 'team1', 'team2'} & set(t.columns)
        n = [c for c in ('n', 'games', 'at_risk') if c in t]
        value = [c for c in ('survive', 'share', 'slope', 'est', 'gain') if c in t]
        if n and value:
            assert t.loc[t[n].lt(5).any(axis=1), value].isna().all().all(), f.name
