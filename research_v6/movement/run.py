"""Rebuild every table: python -m research_v6.movement.run"""
import time
from pathlib import Path
import numpy as np
import pandas as pd
from research_v3.evaluate import holm
from research_v4.distribution import calibrate
from research_v5.study.data import attach_v4, check_v4, load
from research_v5.study.metrics import Frame, describe
from research_v5.study.movement import crps
from .adaptive import regime_tables
from .models import EVENTS, GRID, KAPPAS, PLANNED, STAGED, median, up_given_moved
from .protocol import ADAPTIVE, DISTRIBUTIONS, altered_future, embargo_check, pipeline, shuffled
from .score import live_sides, log_loss, paired, pick_tests

RESULTS, PRIVATE = Path('research_v6/movement/results'), Path('work6/movement')
GATE = {2024: (1.697, 1138), 2026: (1.637, 1815)}       # published DraftKings V4 error and signal count


def publish(t, name, counts=('n',), keep=('bin', 'month')):
    """Aggregates only. Cells resting on one to four games are blanked."""
    t = t.copy()
    small = t[list(counts)].apply(lambda c: c.between(1, 4)).any(axis=1)
    t.loc[small, [c for c in t if t[c].dtype.kind == 'f' and c not in keep]] = np.nan
    t.to_csv(RESULTS/f'{name}.csv', index=False, float_format='%.5g')
    return t


def gate(d):
    """Published V4 numbers must reproduce or nothing else runs."""
    check_v4(d)
    rows = []
    for year, (mae, n) in GATE.items():
        b = d[(d.book == 'DraftKings') & (d.season == year)]
        got = (b.V4-b.move_actual).abs().mean(), int((b.V4.abs() >= 1).sum())
        if abs(got[0]-mae) > .00055 or got[1] != n:
            raise SystemExit(f'gate failed: V4 DraftKings {year} gives {got}, published {(mae, n)}')
        rows.append(dict(season=year, games=len(b), v4_mae=got[0], published_mae=mae, v4_signals=got[1], published_signals=n))
    return pd.DataFrame(rows)


def scopes(frames):
    for book in ('DraftKings', 'ESPN BET'):
        v = [f for f in frames if f.book == book]
        for f in v:
            yield book, str(f.season), [f]
        yield book, 'pooled', v


def at(x):
    """Values of a full-length array on the games of one frame."""
    return lambda f: x[f.d.pos.to_numpy()]


def ranked(p, y):
    """CRPS per game, NaN where there is no forecast."""
    out, ok = np.full(len(y), np.nan), np.isfinite(p[:, 0])
    out[ok] = crps(p[ok], np.clip(y, -15, 15)[ok])
    return out


def point_tests(frames, out, d):
    """Q1: closing error, squared error, and picks at the same count."""
    v4, v3, y = d.V4.to_numpy(), d.V3.to_numpy(), d.move_actual.to_numpy(float)
    rows = []
    for book, season, v in scopes(frames):
        meta = dict(question='Q1', book=book, season=season)
        for k, p in {**out['point'], 'V3': v3}.items():
            for base, b in (('V4', v4), ('V3', v3)):
                if k == base:
                    continue
                for metric, loss in (('mae', lambda e: abs(e)), ('squared error', lambda e: e*e)):
                    if metric == 'squared error' and base == 'V3':
                        continue
                    r = paired(v, at(loss(b-y)-loss(p-y)))
                    val, ref = (np.concatenate([at(loss(z-y))(f) for f in v]).mean() for z in (p, b))
                    rows.append(dict(**meta, candidate=k, baseline=base, metric=metric, value=val, baseline_value=ref, **r))
        for k, s in out['side'].items():
            if k not in ('V4', 'V3'):
                rows += [dict(**meta, candidate=k, baseline='V4', **r) for r in pick_tests(v, s, out['side']['V4'])]
    t = pd.DataFrame(rows)
    t.loc[t.candidate.isin(ADAPTIVE), 'question'] = 'Q3'
    return t


def distribution_tests(frames, out, d):
    """Q1 log loss of direction, Q2 event probabilities, CRPS."""
    y = d.move_actual.to_numpy(float)
    obs = {'moved': y != 0, **{f'abs{k}': abs(y) >= k for k in (1, 2, 3)},
           **{f'{n}{k}': g*y >= k for n, g in (('up', 1), ('down', -1)) for k in (1, 2, 3)}}
    prob = {k: {**{e: p[:, m].sum(1) for e, m in EVENTS.items()}, 'up given moved': up_given_moved(p)} for k, p in out['pmf'].items()}
    obs['up given moved'] = y > 0
    ranks = {k: ranked(p, y) for k, p in out['pmf'].items()}
    tests, table = [], []
    for book, season, v in scopes(frames):
        meta = dict(book=book, season=season)
        ids = np.concatenate([f.d.pos.to_numpy() for f in v])
        for k in ('base', *DISTRIBUTIONS):
            against = [] if k == 'base' else [b for b in ('E0', 'E2', 'base') if b != k and (b != 'E2' or k in STAGED)]
            for base in against:
                tests.append(dict(**meta, question='Q1', candidate=k, baseline=base, metric='crps', value=ranks[k][ids].mean(),
                                  baseline_value=ranks[base][ids].mean(), **paired(v, at(ranks[base]-ranks[k]))))
            for e, o in obs.items():
                keep = y != 0 if e == 'up given moved' else np.ones(len(y), bool)
                t = o.astype(float)
                m = ids[keep[ids]]
                p = prob[k][e]
                cal = calibrate(t[m], p[m])
                table.append(dict(**meta, model=k, event=e, n=len(m), observed=t[m].mean(), predicted=p[m].mean(),
                                  brier=((p-t)[m]**2).mean(), log_loss=log_loss(t[m], p[m]).mean(),
                                  calibration_intercept=cal[0], calibration_slope=cal[1]))
                for base in against:
                    for metric, loss in (('brier', lambda t, p: (p-t)**2), ('log loss', log_loss)):
                        a, b = loss(t, prob[base][e]), loss(t, p)
                        tests.append(dict(**meta, question='Q1' if e == 'up given moved' else 'Q2', candidate=k, baseline=base,
                                          metric=f'{metric}: {e}', value=b[m].mean(), baseline_value=a[m].mean(),
                                          **paired(v, at(a-b), at(keep))))
    rel, month = [], []
    for book, season, v in scopes(frames):
        for k in ('E0', *DISTRIBUTIONS[1:]):
            for e in ('abs1', 'abs2', 'abs3', 'up1', 'down1', 'up given moved'):
                keep = y != 0 if e == 'up given moved' else np.ones(len(y), bool)
                p, o = prob[k][e], obs[e].astype(float)
                for j in range(10):
                    band = keep & (np.minimum((np.nan_to_num(p)*10).astype(int), 9) == j)
                    if sum(at(band)(f).sum() for f in v):
                        r = paired([f for f in v if at(band)(f).any()], at(o-p), at(band))
                        ids = np.concatenate([f.d.pos.to_numpy() for f in v])
                        ids = ids[band[ids]]
                        rel.append(dict(book=book, season=season, model=k, event=e, bin=j/10, n=r['n'], predicted=p[ids].mean(),
                                        observed=o[ids].mean(), gap=r['diff'], lo=r.get('lo', np.nan), hi=r.get('hi', np.nan)))
                if season != 'pooled':
                    q = v[0].d
                    q = q[at(keep)(v[0])]
                    for mth, g in q.groupby('month'):
                        month.append(dict(book=book, season=season, month=mth, model=k, event=e, n=len(g),
                                          predicted=p[g.pos].mean(), observed=o[g.pos].mean()))
    return pd.DataFrame(tests), pd.DataFrame(table), pd.DataFrame(rel), pd.DataFrame(month)


def adaptive_parts(frames, out, d):
    """Q3: is the gain of faster adaptation where it is needed, early in the season?"""
    y, v4, rows = d.move_actual.to_numpy(float), d.V4.to_numpy(), []
    forecasts = {**{k: out['point'][k] for k in ADAPTIVE}, 'oracle': out['oracle'], 'V3': d.V3.to_numpy()}
    for book, season, v in scopes(frames):
        for part, keep in (('season', lambda f: f.week >= 0), ('first six weeks', lambda f: f.week < 6), ('after week six', lambda f: f.week >= 6)):
            use = [f for f in v if keep(f).any()]
            for k, p in forecasts.items() if use else ():
                rows.append(dict(book=book, season=season, part=part, forecast=k, **paired(use, at(abs(v4-y)-abs(p-y)), keep)))
    return pd.DataFrame(rows)


def transfer(frames, out, d):
    """Q4: pick the best setting on one DraftKings season, score it on the other."""
    y = d.move_actual.to_numpy(float)
    raw, one = out['raw'], {f.season: f for f in frames if f.book == 'DraftKings'}
    dist = {'E0': raw['E0'], 'E1': raw['E1'], **{f'{k} kappa {c}': raw[k, c] for k in PLANNED for c in KAPPAS}}
    mae = {**{k+' median': median(p) for k, p in dist.items()}, **{f'L kappa {c}': raw['L', c] for c in KAPPAS},
           **{k: out['point'][k] for k in ADAPTIVE}, 'V3': d.V3.to_numpy()}
    loss = {'crps': ('E0', {k: ranked(p, y) for k, p in dist.items()}),
            'mae': ('V4', {**{k: abs(p-y) for k, p in mae.items()}, 'V4': abs(d.V4.to_numpy()-y)})}
    rows = []
    for metric, (base, table) in loss.items():
        for a, b in ((2024, 2026), (2026, 2024)):
            on = {k: at(v)(one[a]).mean() for k, v in table.items()}
            there = {k: at(v)(one[b]).mean() for k, v in table.items()}
            best = min(on, key=on.get)
            r = paired([one[b]], at(table[base]-table[best]))
            rows.append(dict(metric=metric, chosen_on=a, tested_on=b, status='test' if b > a else 'descriptive only', settings=len(table),
                             chosen=best, gain_where_chosen=on[base]-on[best], baseline=base, rank_where_tested=1+sum(x < there[best] for x in there.values()),
                             best_where_tested=min(there, key=there.get), **r))
    side = {k: s for k, s in out['side'].items() if k != 'V3' and not k.startswith(('Sd', 'E2'))}
    for a, b in ((2024, 2026), (2026, 2024)):
        on, there = ({k: describe([one[z]], [at(s)(one[z])], ci=())['clv'] for k, s in side.items()} for z in (a, b))
        best = max(on, key=on.get)
        r = {} if best == 'V4' else pick_tests([one[b]], side[best], side['V4'], ('clv',))[0]
        rows.append(dict(metric='clv at same count', chosen_on=a, tested_on=b, status='test' if b > a else 'descriptive only', settings=len(side),
                         chosen=best, gain_where_chosen=on[best]-on['V4'], baseline='V4', rank_where_tested=1+sum(x > there[best] for x in there.values()),
                         best_where_tested=max(there, key=there.get), **{k: r[k] for k in ('n', 'diff', 'lo', 'hi', 'p') if k in r}))
    return pd.DataFrame(rows)


def settings(frames, out, d):
    """Every kappa of the staged models with the setting fixed in hindsight. Shows sensitivity, not performance."""
    y, v4, rows = d.move_actual.to_numpy(float), d.V4.to_numpy(), []
    ok = np.isfinite(out['raw']['E0'][:, 0])
    usable, base = d[ok].reset_index(drop=True), ranked(out['raw']['E0'], y)
    for k in STAGED:
        for c in KAPPAS:
            p = out['raw'][k, c]
            side = np.zeros(len(d))
            side[ok] = live_sides(usable, (p@GRID)[ok])
            for book, season, v in scopes(frames):
                rec = dict(book=book, season=season, model=k, kappa=c)
                for name, r in (('mae_gain_vs_V4', paired(v, at(abs(v4-y)-abs(median(p)-y)))), ('crps_gain_vs_E0', paired(v, at(base-ranked(p, y)))),
                                *[(m+'_vs_V4', q) for m, q in zip(('clv', 'price_clv'), pick_tests(v, side, out['side']['V4'], ('clv', 'price_clv')))]):
                    rec.update({name: r['diff'], name+'_lo': r.get('lo', np.nan), name+'_hi': r.get('hi', np.nan), 'n': r['n']})
                rows.append(rec)
    return pd.DataFrame(rows)


def main():
    start = time.time()

    def note(x):
        print(f'{time.time()-start:6.1f}s  {x}', flush=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    d = attach_v4(load())
    d['pos'] = range(len(d))
    print(publish(gate(d), 'gate', ()).to_string(index=False))
    out = pipeline(d)
    note(f"pipeline; smallest gap between last label and forecast week: {embargo_check(out['log'])} days")
    explicit = d.source == 'explicit'
    frames = [Frame(b) for _, b in d[explicit].groupby(['book', 'season'])]
    keep = pd.DataFrame({**{'forecast '+k: v for k, v in out['point'].items()}, **{'side '+k: v for k, v in out['side'].items()},
                         **{f'{k} {e}': p[:, m].sum(1) for k, p in out['pmf'].items() for e, m in EVENTS.items()}})[explicit]
    pd.concat([d.loc[explicit, ['book', 'season', 'rowid', 'date', 'move_actual', 'V3', 'V4']], keep], axis=1).to_parquet(PRIVATE/'forecasts.parquet')
    publish(out['choices'], 'tuning', ())
    publish(out['log'].assign(last_label=out['log'].last_label.dt.date, week=out['log'].week.dt.date), 'folds', ('games',))

    a = point_tests(frames, out, d)
    b, events, rel, month = distribution_tests(frames, out, d)
    tests = pd.concat([a, b], ignore_index=True)
    tests['added_later'] = tests.candidate.str.startswith(('Sd', 'E2')) | (tests.baseline == 'E2')
    main_point = tests.candidate.isin(['L', *ADAPTIVE]) | tests.candidate.str.endswith('median')
    main_picks = tests.candidate.isin(['L', *ADAPTIVE]) | tests.candidate.str.endswith(('mean', 'net P1'))
    tests['primary'] = (tests.book == 'DraftKings') & (tests.season == 'pooled') & (tests.candidate != 'V3') & ~tests.added_later & (
        ((tests.metric == 'mae') & (tests.baseline == 'V4') & main_point) | ((tests.metric == 'clv') & main_picks)
        | ((tests.baseline == 'E0') & tests.metric.isin(['crps', 'log loss: up given moved', 'brier: abs1', 'brier: abs2', 'brier: abs3'])))
    tests['holm_primary'] = holm(tests.p.where(tests.primary))
    tests['holm_all'] = holm(tests.p)
    publish(tests, 'tests')
    publish(events, 'events')
    publish(rel, 'reliability')
    publish(month, 'reliability_by_month')
    picks = [dict(book=book, season=season, rule=k, **describe(v, [at(s)(f) for f in v])) for book, season, v in scopes(frames) for k, s in out['side'].items()]
    publish(pd.DataFrame(picks), 'picks')
    note(f'{len(tests)} tests, {int(tests.primary.sum())} in the primary family')

    for name, t in zip(('regime_levels', 'regime_changes', 'regime_timing', 'regime_weekly_slope'), regime_tables(d)):
        publish(t, name, ('n',) if 'n' in t else ())
    fired = out['fired'][out['fired'].season >= 2024]
    strength = out['strength'][out['strength'].season >= 2024]
    trig = fired.groupby(['book', 'season']).fired.agg(weeks='size', weeks_fired='sum').reset_index()
    trig = trig.merge(strength.groupby(['book', 'season']).strength.agg(['min', 'median', 'max']).add_prefix('R1_strength_').reset_index())
    publish(trig, 'adaptive_settings', ())
    publish(adaptive_parts(frames, out, d), 'adaptive_by_part')
    publish(transfer(frames, out, d), 'transfer')
    publish(settings(frames, out, d), 'settings')
    note('regimes and transfer')
    print(publish(altered_future(d, out), 'altered_future', ()).to_string(index=False))
    note('altered future: earlier forecasts unchanged')
    publish(shuffled(d, out), 'shuffled_target', ())
    note('shuffled targets')


if __name__ == '__main__':
    main()
