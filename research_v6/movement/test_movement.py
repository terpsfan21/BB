"""python -m pytest -q research_v6/movement   (about 40 seconds, needs work4/ and data/ in place)"""
import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize
from research_v5.study.data import EMBARGO, attach_v4, load
from research_v5.study.metrics import Frame
from research_v6.movement import protocol
from research_v6.movement.models import EVENTS, GRID, folds, groups, logit_map, median, walk
from research_v6.movement.run import RESULTS, gate
from research_v6.movement.score import live_sides, paired


@pytest.fixture(scope='module')
def d():
    x = attach_v4(load())
    x['pos'] = range(len(x))
    return x


@pytest.fixture(scope='module')
def out(d):
    return protocol.pipeline(d)


def test_gate_reproduces_v4_and_stops_on_a_mismatch(d, monkeypatch):
    assert gate(d).v4_signals.tolist() == [1138, 1815]
    monkeypatch.setattr('research_v6.movement.run.check_v4', lambda x: 0)
    with pytest.raises(SystemExit):
        gate(d.assign(V4=d.V4*1.02))


def test_embargo(d, out):
    assert protocol.embargo_check(out['log']) >= 8
    key = ('DraftKings', 2026)
    ix = groups(d)[key]
    w, new, past = list(folds(d, ix))[8]
    cut = pd.Timestamp(w)-EMBARGO
    inside = ((d.season == 2026) & (d.date >= cut)).to_numpy()
    base, _ = walk(d, [key], (300,))
    y = d.move_actual.to_numpy(float).copy()
    y[inside] = 9.
    same, _ = walk(d.assign(move_actual=y), [key], (300,))
    y[past[-1]] = 9.            # the newest label outside the embargo must matter
    moved, _ = walk(d.assign(move_actual=y), [key], (300,))
    for k in ('E0', 'E1', ('Sb', 300)):
        assert np.array_equal(base[k][new], same[k][new])
        assert np.abs(base[k][new]-moved[k][new]).max() > 0


def test_altered_future_leaves_earlier_output_unchanged(d, out):
    t = protocol.altered_future(d[d.season.ne(2025)].reset_index(drop=True), protocol.pipeline(d[d.season.ne(2025)].reset_index(drop=True)))
    assert len(t) == 4 and t.filter(like='largest_change').to_numpy().max() == 0


def test_probabilities_are_coherent(out):
    for k, p in out['pmf'].items():
        p = p[np.isfinite(p[:, 0])]
        e = {n: p[:, m].sum(1) for n, m in EVENTS.items()}
        assert p.min() >= 0 and np.allclose(p.sum(1), 1)
        assert (e['abs3'] <= e['abs2']+1e-12).all() and (e['abs2'] <= e['abs1']+1e-12).all() and (e['abs1'] <= e['moved']+1e-12).all()
        for j in (1, 2, 3):
            assert np.allclose(e[f'up{j}']+e[f'down{j}'], e[f'abs{j}'])


def test_logistic_update_matches_a_general_optimizer():
    rng = np.random.default_rng(4)
    x = np.column_stack([np.ones(400), rng.normal(size=(400, 2))])
    y = (rng.random(400) < 1/(1+np.exp(-x@[.3, 1., -.5]))).astype(float)
    b0, prec = np.array([0., .5, 0.]), np.diag([5., 20., 1.])

    def loss(b):
        z = x@b
        return np.logaddexp(0, z).sum()-y@z+.5*(b-b0)@prec@(b-b0)
    assert np.allclose(logit_map(x, y, b0, prec), minimize(loss, b0, tol=1e-12).x, atol=1e-5)
    assert np.allclose(logit_map(x, y, b0, prec*1e9), b0, atol=1e-6)


def test_median_and_live_cutoff(d, out):
    p = np.zeros((2, len(GRID)))
    p[0, 30:33], p[1, [28, 40]] = [.4, .2, .4], [.5, .5]
    assert median(p).tolist() == [.5, -1.]
    ready = d.season >= 2019
    q = d[ready].reset_index(drop=True)
    own = live_sides(q, q.V4.to_numpy())            # V4 matched to itself must give nearly its own picks
    for y in (2024, 2026):
        m = ((q.book == 'DraftKings') & (q.season == y)).to_numpy()
        n = (q.V4.abs()[m] >= 1).sum()
        assert abs((own[m] != 0).sum()-n) < .03*n


def test_paired_interval(d):
    f = Frame(d[(d.book == 'DraftKings') & (d.season == 2024)])
    r = paired([f], lambda f: np.full(len(f.d), .2))
    assert abs(r['diff']-.2) < 1e-12 and abs(r['lo']-.2) < 1e-9 and r['n'] == len(f.d)
    noise = np.random.default_rng(1).normal(size=len(f.d))
    r = paired([f], lambda f: noise)
    assert r['lo'] < r['diff'] < r['hi'] and .1 < (r['hi']-r['lo'])/(3.92/len(noise)**.5) < 2


def test_results_hold_aggregates_only():
    files = list(RESULTS.glob('*.csv'))
    assert len(files) >= 15
    for f in files:
        t = pd.read_csv(f)
        assert not {'rowid', 'muid', 'espn_id', 'game_id', 'team1', 'team2', 'date'} & set(t.columns), f
        if 'n' in t:
            small = t[t.n.between(1, 4)]
            assert small[[c for c in ('value', 'observed', 'predicted', 'diff', 'roi', 'clv') if c in t]].isna().all().all(), f
