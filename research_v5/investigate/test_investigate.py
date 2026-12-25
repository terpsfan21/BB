"""Quick checks on the methods, plus consistency of the published tables when they exist."""
import numpy as np
import pandas as pd
import pytest
from .accuracy import Pair
from .baselines import majority, ols, update
from .common import OUT, SCRATCH, draws, hits, profit, ratio, save, slope_corr
from .leakage import _shuffle


def games(n=600, seed=1):
    r = np.random.default_rng(seed)
    date = pd.Timestamp('2025-12-01') + pd.to_timedelta(np.sort(r.integers(0, 84, n)), unit='D')
    a = r.integers(0, 20, n)
    d = pd.DataFrame(dict(date=date, team1=a.astype(str), team2=((a + r.integers(1, 20, n)) % 20).astype(str),
                          V3=r.normal(size=n), majors=0, neutral=0))
    d['y'] = np.round(d.V3 + r.normal(size=n)*2)
    d['week'] = d.date.dt.to_period('W').dt.start_time
    return d


def test_update_uses_only_embargoed_past():
    d = games()
    w = np.sort(d.week.unique())[6]
    z = d.copy()
    z.loc[z.date >= w - pd.Timedelta(days=7), 'y'] = 99.
    a, b = update(d, d.V3), update(z, z.V3)
    now = d.week.eq(w).to_numpy()
    np.testing.assert_array_equal(a[now], b[now])
    assert np.abs(a - b)[(d.week > w + pd.Timedelta(days=14)).to_numpy()].max() > 1


def test_update_first_weeks_return_base():
    d = games()
    early = (d.date < d.date.min() + pd.Timedelta(days=7)).to_numpy()
    np.testing.assert_allclose(update(d, d.V3)[early], d.V3[early])


def test_majority_ignores_recent_games():
    d = games()
    d['y'] = np.where(d.date < d.date.min() + pd.Timedelta(days=35), 1., -1.)
    p = majority(d, -1.)
    assert (p[(d.week == d.week.unique()[5]).to_numpy()] == 1).all()
    assert (p[(d.week == d.week.min()).to_numpy()] == -1).all()


def test_hits_and_profit():
    h = hits([1, -1, 0, 2, -2], [.5, .5, 1, 0, -3])
    np.testing.assert_array_equal(np.nan_to_num(h, nan=9), [1, 0, 9, .5, 1])
    d = pd.DataFrame(dict(total=[150, 140, 145], open_total=[145.5, 145.5, 145.], open_over=[-110.]*3, open_under=[120.]*3))
    np.testing.assert_allclose(profit(d, [1, -1, 1]), [100/110, 1.2, 0.])


def test_kitagawa_is_additive_and_handles_single_season_cells():
    a, b = games(seed=2), games(seed=3)
    a.loc[a.index % 5 == 0, 'y'] = .5
    comp, total, r0, r1, no, on = Pair(a, b, 'V3', n=50).composition(['size'])
    np.testing.assert_allclose(total, r1 - r0)
    np.testing.assert_allclose((no - r0 + r1 - on)/2, total - comp, atol=1e-12)
    same, t, *_ = Pair(a, a, 'V3', n=5).composition(['size', 'direction'])
    assert abs(same[0]) < 1e-12 and abs(t[0]) < 1e-12


def test_bootstrap_is_deterministic_and_by_week():
    d = games()
    np.testing.assert_array_equal(draws(d.week, [d.y], 20), draws(d.week, [d.y], 20))
    e, lo, hi, _ = ratio(d.week, d.y)
    assert lo < e < hi and e == pytest.approx(d.y.mean())
    s, r = slope_corr(d.week, d.V3, d.y, n=10)
    assert s[0] == pytest.approx(np.polyfit(d.V3, d.y, 1)[0]) and r[0] == pytest.approx(d.V3.corr(d.y))
    assert np.isnan(ratio(np.zeros(5), np.ones(5))[1])


def test_shuffle_stays_inside_groups():
    g = np.array([2, 0, 1, 0, 2, 2, 1])
    p = _shuffle(g, np.random.default_rng(0))
    np.testing.assert_array_equal(g[p], g)
    assert sorted(p) == list(range(7))


def test_ols_recovers_line():
    x = np.linspace(0, 1, 50)[:, None]
    np.testing.assert_allclose(ols(x, 2 + 3*x[:, 0], 0), [2, 3], atol=1e-10)


def test_no_per_game_columns_published():
    with pytest.raises(ValueError):
        save('never', pd.DataFrame(dict(rowid=[1])))


@pytest.mark.skipif(not (OUT/'gate.csv').exists(), reason='run research_v5.investigate.run first')
def test_published_tables_agree():
    g = pd.read_csv(OUT/'gate.csv').set_index(['book', 'season'])
    b = pd.read_csv(OUT/'baselines.csv').set_index(['book', 'season', 'model'])
    for k in g.index:
        for m in ('V3', 'V4'):
            assert b.loc[(*k, m), 'acc'] == pytest.approx(g.loc[k, 'acc_'+m], abs=1e-4)
    assert (g.loc[('DraftKings', 2026), ['signals_V3', 'signals_V4']] == [886, 1815]).all()
    s = pd.read_csv(OUT/'decomposition.csv').pivot(index='model', columns='component', values='points')
    np.testing.assert_allclose(s[['size', 'direction', 'coverage', 'remaining alignment']].sum(axis=1), s['total rise'], atol=1e-3)
    for f in OUT.glob('*.csv'):
        assert not {'rowid', 'muid', 'espn_id', 'team1', 'team2'} & set(pd.read_csv(f, nrows=1).columns)


@pytest.mark.skipif(not (SCRATCH/'panel.parquet').exists(), reason='needs the private panel')
def test_archived_grading_matches():
    from research_v4.economics import grade
    d = pd.read_parquet(SCRATCH/'panel.parquet')
    b = d[d.book.eq('DraftKings') & d.season.eq(2026)]
    z = grade(b.assign(move_actual=b.y), 'V3')
    np.testing.assert_allclose(profit(b, np.sign(b.V3)), z.roi)
