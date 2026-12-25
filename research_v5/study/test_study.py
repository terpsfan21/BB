import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from research_v4.distribution import GRID
from research_v4.erosion import evaluate
from .agreement import sides
from .candidates import build
from .data import attach_v4, publish
from .metrics import Frame, contrast, describe, drawdown, settle, top
from .movement import crps
from .scorer import SCHEMA, digest, load, read_model

RESULTS = Path(__file__).with_name('results')
CONTEXT = {'quote': {'point': 141.5, 'price1': -110, 'price2': -105, 'commence_utc': '2026-12-26T00:00:00Z'},
           'state': {'pre_model': 140.2, 'basketball': {}}}


@pytest.fixture
def frozen(tmp_path):
    m = dict(schema=SCHEMA, version='test-1', parameters=dict(weight_v3=.5, weight_v4=.5, min_abs_each=1.,
             require_same_direction=True, max_abs_input=25.))
    m['sha256'] = digest(m)
    p = tmp_path/'v5.json'
    p.write_text(json.dumps(m))
    return p


@pytest.fixture(scope='module')
def panel():
    """Two mixed prior seasons and one explicit season of invented games."""
    rng = np.random.default_rng(4)
    out = []
    for season, book, source, n in [(2020, 'mixed', 'mixed', 400), (2021, 'mixed', 'mixed', 400),
                                    (2024, 'TestBook', 'explicit', 900)]:
        g = rng.normal(0, 1, n)
        q = pd.DataFrame(dict(season=season, book=book, source=source, rowid=np.arange(n)+season*10000, G=g,
                              date=pd.Timestamp(f'{season-1}-11-06')+pd.to_timedelta(np.sort(rng.integers(0, 120, n)), unit='D'),
                              team1=rng.integers(0, 40, n).astype(str), team2=(rng.integers(0, 40, n)+40).astype(str),
                              move_actual=np.rint(2*(g+rng.normal(0, 2, n)))/2, sk=rng.normal(0, .02, n),
                              open_over=-110., open_under=-110., over_odds=-110., under_odds=-110., open_total=141.5))
        q['close_total'] = q.open_total+q.move_actual
        q['total'] = np.rint(q.close_total+rng.normal(0, 17, n))
        out.append(q)
    d = pd.concat(out, ignore_index=True)
    d['monday'] = d.date-pd.to_timedelta(d.date.dt.weekday, unit='D')
    d['month'] = d.date.dt.month
    return d


def test_scorer_rule(frozen):
    s = load(frozen)
    r = s(1.0, 2.0, CONTEXT)
    assert r['movement'] == 1.5 and r['qualifies'] is True and r['side'] == 'over' and r['side_price'] == -110
    assert s(-1.0, -1.0, CONTEXT)['qualifies'] is True
    assert s(-1.0, -1.0, CONTEXT)['v4_identical_to_v3'] is True
    assert s(.999, 3.0, CONTEXT)['qualifies'] is False        # mean above one point, V3 is not
    assert s(5.0, -1.0, CONTEXT)['agreement_group'] == 'both_opposite_directions'
    assert s(5.0, -1.0, CONTEXT)['qualifies'] is False
    assert s(0.0, 0.0, CONTEXT)['side'] == 'none'
    json.dumps(s(np.float64(1.2), np.float32(1.5), CONTEXT), allow_nan=False)


@pytest.mark.parametrize('v3,v4,change', [
    (None, 1, {}), (float('nan'), 1, {}), (1, float('inf'), {}), ('1', 1, {}), (True, 1, {}), (30, 1, {}),
    (1, 1, {'quote': None}), (1, 1, {'state': None}), (1, 1, {'state': {}}), (1, 1, {'quote': {'point': 141.5}}),
    (1, 1, {'quote': {'point': 14, 'price1': -110, 'price2': -110}}),
    (1, 1, {'quote': {'point': 141.5, 'price1': 1.91, 'price2': 1.91}})])
def test_scorer_rejects_bad_input(frozen, v3, v4, change):
    with pytest.raises(ValueError):
        load(frozen)(v3, v4, {**CONTEXT, **change})


def test_scorer_rejects_altered_file(frozen, tmp_path):
    m = json.loads(frozen.read_text())
    with pytest.raises(ValueError):
        load(frozen, expected_sha256='0'*64)
    m['parameters']['min_abs_each'] = .5
    frozen.write_text(json.dumps(m))
    with pytest.raises(ValueError):
        load(frozen)
    frozen.write_text('{')
    with pytest.raises(ValueError):
        load(frozen)
    with pytest.raises(ValueError):
        load(tmp_path/'missing.json')


def test_scorer_needs_only_numpy():
    code = ("import sys, research_v5.study.scorer; "
            "sys.exit(any(m.split('.')[0] in ('pandas','scipy','sklearn','research_v3','research_v4') for m in sys.modules))")
    assert subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[2]).returncode == 0


def test_groups_partition_every_game():
    rng = np.random.default_rng(1)
    a, b = rng.normal(0, 2, 5000), rng.normal(0, 2, 5000)
    g = sides(a, b)
    hit = sum((g[k] != 0).astype(int) for k in ('3', '5', '6', '7a', '8a'))
    assert (hit == 1).all()
    assert ((g['3'] != 0) == ((abs(a) >= 1) & (abs(b) >= 1) & (np.sign(a) == np.sign(b)))).all()
    assert (g['7a'] == -g['7b']).all()


def test_future_rows_never_reach_earlier_forecasts(panel):
    d = attach_v4(panel)
    base, log, pmf = build(d)
    assert np.allclose(pmf.sum(1), 1) and np.allclose(base.V5A, (base.V3+base.V4)/2)
    seen = log.last_training_date.notna()
    assert (log.last_training_date[seen] < log.week[seen]-pd.Timedelta(days=7)).all()
    assert (log.prior_last_season < log.season).all()
    cut = pd.Timestamp('2024-01-10')
    bad = panel.copy()
    late = (bad.date >= cut) & (bad.season == 2024)
    bad.loc[late, ['move_actual', 'G', 'sk']] = [9., -4., .3]
    new, _, _ = build(attach_v4(bad))
    cols = [c for c in base if c.startswith('V')]
    early = (base.date < cut).to_numpy()
    np.testing.assert_array_equal(base.loc[early, cols], new.loc[early, cols])
    assert not np.allclose(base.loc[~early, cols], new.loc[~early, cols])


def test_labels_inside_the_embargo_are_ignored(panel):
    week = pd.Timestamp('2024-01-08')
    bad = panel.copy()
    recent = (bad.season == 2024) & (bad.date >= week-pd.Timedelta(days=7))
    assert recent.any()
    bad.loc[recent, 'move_actual'] = 12.
    a, b = (build(attach_v4(x))[0] for x in (panel, bad))
    cols = [c for c in a if c.startswith('V')]
    m = a.monday == week
    assert m.any()
    np.testing.assert_array_equal(a.loc[m, cols], b.loc[m, cols])


def test_settlement_matches_v4_erosion(panel):
    d = panel[panel.season == 2024].assign(V3=lambda x: x.G)
    q = d[d.G.abs() >= 1]
    for drift in (0, .5, 1):
        assert settle(q, np.sign(q.G).to_numpy(), drift).mean() == pytest.approx(evaluate(q, drift)['roi'])


def test_bootstrap_and_differences(panel):
    d = panel[panel.season == 2024].assign(V3=lambda x: x.G, V4=lambda x: x.G*.5)
    f = Frame(d)
    s, all_games = np.where(f.d.G.abs() >= 1, np.sign(f.d.G), 0.), np.sign(f.d.G).to_numpy()
    r = describe([f], [s])
    picks = f.d.G.abs() >= 1
    assert r['n'] == picks.sum()
    assert r['clv'] == pytest.approx((np.sign(f.d.G)*f.d.move_actual)[picks].mean())
    assert r['clv_lo'] < r['clv'] < r['clv_hi']
    same = contrast([f], [s], [s])
    assert all(x['diff'] == 0 and x['p'] == 1 for x in same)
    x = [q for q in contrast([f], [s], [all_games]) if q['metric'] == 'clv'][0]
    assert x['diff'] > 0 and x['p'] < .05 and x['lo'] < x['diff'] < x['hi']
    few = np.zeros(len(s))
    few[:10] = 1
    assert all('p' not in q for q in contrast([f], [few], [s]))       # too few picks to test


def test_drawdown_and_top():
    assert list(top(np.array([.5, -3., 2., -.1]), 2)) == [0, -1, 1, 0]

    class Fake:
        season = 2024
        d = pd.DataFrame(dict(date=pd.to_datetime(['2024-01-01', '2024-01-01', '2024-01-02', '2024-01-03'])))

        def rows(self, s):
            from .metrics import COLS, I
            z = np.zeros((4, len(COLS)))
            z[:, I['roi']] = [1, 1, -1.5, -1]
            return z
    assert drawdown([Fake()], [np.ones(4)]) == 2.5


def test_crps_of_a_certain_forecast():
    p = np.zeros((2, len(GRID)))
    p[:, GRID == 1] = 1
    np.testing.assert_allclose(crps(p, np.array([1., 3.5])), [0, 2.5])


def test_small_cells_are_blanked(tmp_path, monkeypatch):
    monkeypatch.setattr('research_v5.study.data.RESULTS', tmp_path)
    t = publish(pd.DataFrame(dict(n=[0, 3, 5], roi=[np.nan, .9, .1])), 'x')
    assert np.isnan(t.roi[1]) and t.roi[2] == .1


def test_published_tables_hold_no_game_rows():
    files = sorted(RESULTS.glob('*.csv'))
    assert files
    banned = {'rowid', 'espn_id', 'muid', 'team1', 'team2', 'open_total', 'close_total', 'open_over', 'open_under',
              'over_odds', 'under_odds', 'date', 'total'}
    for f in files:
        t = pd.read_csv(f)
        assert not banned & set(t.columns), f.name
        if 'n' in t and 'roi' in t:
            assert t.loc[t.n.between(1, 4), ['roi', 'clv']].isna().all().all(), f.name


@pytest.mark.skipif(not Path('work5/v5_frozen.json').exists(), reason='private frozen file absent')
def test_registered_rule():
    m = read_model('work5/v5_frozen.json')
    p = m['parameters']
    assert (p['weight_v3'], p['weight_v4'], p['min_abs_each']) == (.5, .5, 1.)
    assert load('work5/v5_frozen.json').version == m['version']
