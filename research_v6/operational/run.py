"""Run everything in PLAN.md. About a minute.   .venv/bin/python -m research_v6.operational.run"""
from pathlib import Path

import numpy as np
import pandas as pd

from research_v3.evaluate import holm
from research_v5.study.metrics import I, Frame, contrast, describe, top
from .rule import forecast, panel, replay_live, weeks

HERE = Path(__file__).parent
KEEP = 'n changed mae accuracy accuracy_lo accuracy_hi clv clv_lo clv_hi roi roi_lo roi_hi per_week'.split()
signal = lambda p: np.where(np.abs(p) >= 1, np.sign(p), 0.)
agree = lambda f: np.where((f.d.V3.abs() >= 1) & (f.d.V4.abs() >= 1) & (f.d.V3*f.d.V4 > 0), np.sign(f.d.V4), 0.)


def save(rows, name):
    t = pd.DataFrame(rows)
    counts = [c for c in ('n', 'n_candidate', 'n_baseline') if c in t]
    for c in counts:
        t.loc[t[c].between(1, 4), t.columns.difference(['season', 'rule', 'metric', *counts])] = np.nan
    t.to_csv(HERE/f'results/{name}.csv', index=False, float_format='%.5g')
    return t


def scopes(frames):
    return [(str(f.season), [f]) for f in frames]+[('both', frames)]


def table(frames, rules):
    out = []
    for season, v in scopes(frames):
        for name, (side, point) in rules.items():
            r = describe(v, [side(f) for f in v], [point(f) for f in v])
            out.append(dict(season=season, rule=name, **{k: r.get(k) for k in KEEP}))
    return out


def compare(frames, name, a, b, metrics=('accuracy', 'clv', 'roi'), pa=None, pb=None):
    out = []
    for season, v in scopes(frames):
        sa, sb = [a(f) for f in v], [b(f) for f in v]
        for r in contrast(v, sa, sb, metrics, pa and [pa(f) for f in v], pb and [pb(f) for f in v]):
            out.append(dict(season=season, rule=name, n_candidate=sum(int((s != 0).sum()) for s in sa), n_baseline=sum(int((s != 0).sum()) for s in sb), **r))
    return out


def past_threshold(f, least=300, span=1100):
    """A V4 threshold set each Monday from embargoed games only, giving agreement's share of picks. nan where history is short."""
    d, out = f.d, np.full(len(f.d), np.nan)
    a = agree(f) != 0
    for w in d.monday.unique():
        past = np.flatnonzero(d.date < w-pd.Timedelta(days=7))[-span:]
        if len(past) >= least:
            out[d.monday == w] = np.quantile(d.V4.abs().to_numpy()[past], 1-a[past].mean())
    return out


def same_week_count(f, score):
    """The largest forecasts of each week, as many as agreement picked that week. Hindsight within one week only."""
    out, a = np.zeros(len(f.d)), agree(f) != 0
    for w in f.d.monday.unique():
        ix = np.flatnonzero(f.d.monday == w)
        out[ix] = top(score[ix], int(a[ix].sum()))
    return out


def given_size(frames, draws=500):
    """Logistic: right direction ~ season, |V4|, V3 agrees at one point. Among V4 picks on lines that changed."""
    def fit(X, y, w):
        b = np.zeros(X.shape[1])
        for _ in range(25):
            p = 1/(1+np.exp(-X@b))
            b += np.linalg.solve((X*(w*p*(1-p))[:, None]).T@X+1e-9*np.eye(len(b)), X.T@(w*(y-p)))
        return b
    X, y, wk = [], [], []
    for i, f in enumerate(frames):
        s = signal(f.d.V4)
        m = (s != 0) & (f.y != 0)
        season = np.eye(len(frames))[np.full(m.sum(), i)]
        size = np.minimum(f.d.V4.abs().to_numpy()[m], 6)
        X.append(np.column_stack([season, season*size[:, None], (agree(f) != 0)[m]]))
        y.append((f.y*s > 0)[m]*1.)
        wk.append(f.week[m])
    b = fit(np.vstack(X), np.concatenate(y), np.ones(sum(map(len, y))))[-1]
    sims = [fit(np.vstack(X), np.concatenate(y), np.concatenate([f.draws[k][w] for f, w in zip(frames, wk)]).astype(float))[-1] for k in range(draws)]
    return dict(n=sum(map(len, y)), log_odds=b, lo=np.quantile(sims, .025), hi=np.quantile(sims, .975))


def main():
    d = panel()
    d['old'] = d.V4
    coefficients = {}
    for y, ix in d.groupby('season').groups.items():
        coefficients[y] = weeks(d.loc[ix])
        d.loc[ix, 'V4'] = forecast(d.loc[ix], coefficients[y])
    frames = [Frame(b) for _, b in d.groupby('season')]

    # 1. reconciliation
    rows = []
    for season, v in scopes(frames):
        a, b, x, z = (np.concatenate([g(f) for f in v]) for g in (lambda f: signal(f.d.old), lambda f: signal(f.d.V4), lambda f: f.d.old.to_numpy(), lambda f: f.d.V4.to_numpy()))
        c = a != b
        g3 = np.concatenate([np.where((f.d.V3.abs() >= 1) & (f.d.old.abs() >= 1) & (f.d.V3*f.d.old > 0), 1, 0) != (agree(f) != 0) for f in v])
        rows.append(dict(season=season, games=len(a), forecasts_different=int((np.abs(x-z) > 1e-9).sum()), mean_difference=np.abs(x-z).mean(), largest_difference=np.abs(x-z).max(),
                         decisions_changed=int(c.sum()), added=int(((a == 0) & c).sum()), dropped=int(((b == 0) & c).sum()), side_flipped=int((a*b < 0).sum()),
                         largest_size_among_changed=np.maximum(np.abs(x), np.abs(z))[c].max(), agreement_decisions_changed=int(g3.sum()),
                         weeks_at_cap=sum(w['n'] == 1100 for f in v for w in coefficients[f.season].values()), weeks=sum(len(coefficients[f.season]) for f in v)))
    save(rows, 'reconciliation')

    # 2. exact performance
    point = {k: (lambda f, k=k: f.d[k].to_numpy()) for k in ('V3', 'old', 'V4')}
    half = lambda f: (f.d.V3+f.d.V4).to_numpy()/2
    rules = {'all games: V3': (lambda f: np.sign(point['V3'](f)), point['V3']), 'all games: V4 historical': (lambda f: np.sign(point['old'](f)), point['old']),
             'all games: V4 operational': (lambda f: np.sign(point['V4'](f)), point['V4']), 'all games: V5 mean': (lambda f: np.sign(half(f)), half),
             'one point: V3': (lambda f: signal(point['V3'](f)), point['V3']), 'one point: V4 historical': (lambda f: signal(point['old'](f)), point['old']),
             'one point: V4 operational': (lambda f: signal(point['V4'](f)), point['V4']), 'V5 agreement, operational': (agree, half)}
    save(table(frames, rules), 'performance')
    paired = compare(frames, 'V4 operational minus historical, all games', rules['all games: V4 operational'][0], rules['all games: V4 historical'][0], ('mae', 'accuracy'), point['V4'], point['old'])
    paired += compare(frames, 'V4 operational minus historical, one point', rules['one point: V4 operational'][0], rules['one point: V4 historical'][0])
    save(paired, 'operational_vs_historical')

    # 3. random orders inside a day
    rng, rows = np.random.default_rng(2026), []
    for f in frames:
        b = f.d
        for k in range(100):
            p = replay_live(b, order=rng.permutation(len(b)))
            s = signal(p)
            rows.append(dict(season=f.season, mae=np.abs(p-f.y).mean(), picks=(s != 0).sum(), accuracy=((s*f.y)[(s != 0) & (f.y != 0)] > 0).mean(), roi=f.rows(s)[:, I['roi']].sum()/(s != 0).sum(),
                             changed_from_operational=(s != signal(b.V4)).sum()))
    r = pd.DataFrame(rows)
    q = r.groupby('season').quantile([0, .05, .5, .95, 1]).reset_index().rename(columns=dict(level_1='quantile'))
    q.to_csv(HERE/'results/random_orders.csv', index=False, float_format='%.5g')

    # 4. this season's conditions
    late = []
    for y, b in d.groupby('season'):
        b = b.copy()
        b['V4'] = replay_live(b, start=pd.Timestamp(y-1, 12, 8))
        b['old'] = d.loc[b.index, 'V4']
        late.append(Frame(b[(b.date >= pd.Timestamp(y-1, 12, 28)) & (b.date <= pd.Timestamp(y, 4, 14))]))
    names = {k.replace('historical', 'operational, full season of training').replace('operational, full season of training, operational', 'operational') if 'historical' in k else k.replace('V4 operational', 'V4 trained from December 8').replace('agreement, operational', 'agreement, trained from December 8'): v for k, v in rules.items()}
    save(table(late, names), 'season_conditions')
    save(compare(late, 'trained from December 8 minus full season, all games', names['all games: V4 trained from December 8'][0], rules['all games: V4 historical'][0], ('mae', 'accuracy'), point['V4'], point['old']), 'season_conditions_paired')

    # 5. agreement against an equally selective V4
    limit = {id(f): past_threshold(f) for f in frames}
    open_ = lambda f: np.isfinite(limit[id(f)])
    selective = lambda f: np.where(open_(f) & (f.d.V4.abs().to_numpy() >= np.nan_to_num(limit[id(f)], nan=99)), np.sign(f.d.V4), 0.)
    hindsight = lambda f: top(f.d.V4.to_numpy(), int((agree(f) != 0).sum()))
    tests = compare(frames, 'a. agreement minus the largest V4 forecasts, same count (hindsight)', agree, hindsight)
    tests += compare(frames, 'b. agreement minus V4 above a past-only threshold (feasible live)', lambda f: np.where(open_(f), agree(f), 0.), selective)
    tests += compare(frames, 'c. agreement minus the largest V4 forecasts of the same week, same count (added later)', agree, lambda f: same_week_count(f, f.d.V4.to_numpy()))
    tests += compare(frames, 'agreement minus all V4 one-point picks', agree, rules['one point: V4 operational'][0])
    tests += compare(frames, 'agreement minus the largest V3 forecasts, same count (hindsight)', agree, lambda f: top(f.d.V3.to_numpy(), int((agree(f) != 0).sum())))
    t = pd.DataFrame(tests)
    main_ = t.rule.str[:2].isin(['a.', 'b.', 'c.']) & t.season.eq('both')
    t.loc[main_, 'holm'] = holm(t.loc[main_, 'p'])
    save(t, 'agreement_tests')
    sel = {'V5 agreement': (agree, half), 'V4, same count with hindsight': (hindsight, point['V4']), 'V5 agreement, weeks with history': (lambda f: np.where(open_(f), agree(f), 0.), half),
           'V4, same count each week': (lambda f: same_week_count(f, f.d.V4.to_numpy()), point['V4']), 'V3, same count each week': (lambda f: same_week_count(f, f.d.V3.to_numpy()), point['V3']),
           'V4, past-only threshold': (selective, point['V4'])}
    for c in (1, 1.25, 1.5, 1.75, 2):
        sel[f'V4 at {c} points'] = (lambda f, c=c: np.where(f.d.V4.abs() >= c, np.sign(f.d.V4), 0.), point['V4'])
    save([dict(r, mae=np.nan) for r in table(frames, sel)], 'selectivity')
    save([dict(season=s, **given_size(v)) for s, v in scopes(frames)], 'agreement_given_size')
    d.to_parquet('work6/operational.parquet')
    pd.set_option('display.width', 250, 'display.max_columns', 40, 'display.max_colwidth', 80)
    for p in sorted((HERE/'results').glob('*.csv')):
        print(f'\n== {p.stem}')
        print(pd.read_csv(p).to_string(index=False))


if __name__ == '__main__':
    main()
