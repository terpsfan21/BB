"""Part 1. What happens when V3 and V4 agree, disagree, or only one of them qualifies."""
import numpy as np
import pandas as pd
from .metrics import contrast, describe, top
from .data import publish

GROUPS = {
    '1': 'Both predict up', '2': 'Both predict down', '3': 'Both at least 1 point, same direction',
    '4': 'Both at least 2 points, same direction', '5': 'V3 qualifies, V4 passes', '6': 'V4 qualifies, V3 passes',
    '7a': 'Both qualify, opposite directions (V3 side)', '7b': 'Both qualify, opposite directions (V4 side)',
    '8a': 'Neither qualifies (V3 side)', '8b': 'Neither qualifies (V4 side)',
    '5s': 'V3 qualifies, V4 below 1 point but same direction', '5o': 'V3 qualifies, V4 points the other way',
    '6s': 'V4 qualifies, V3 below 1 point but same direction', '6o': 'V4 qualifies, V3 points the other way',
    'V3': 'All V3 picks (at least 1 point)', 'V4': 'All V4 picks (at least 1 point)'}


def sides(v3, v4):
    """Side taken by each group: +1 over, -1 under, 0 not in the group."""
    a, b = np.asarray(v3, float), np.asarray(v4, float)
    s, t = np.sign(a), np.sign(b)
    q3, q4, same = np.abs(a) >= 1, np.abs(b) >= 1, a*b > 0
    use = lambda m, v: np.where(m, v, 0.)
    return {'1': use((a > 0) & (b > 0), s), '2': use((a < 0) & (b < 0), s), '3': use(q3 & q4 & same, s),
            '4': use((np.abs(a) >= 2) & (np.abs(b) >= 2) & same, s), '5': use(q3 & ~q4, s), '6': use(q4 & ~q3, t),
            '7a': use(q3 & q4 & ~same, s), '7b': use(q3 & q4 & ~same, t), '8a': use(~q3 & ~q4, s),
            '8b': use(~q3 & ~q4, t), '5s': use(q3 & ~q4 & same, s), '5o': use(q3 & ~same, s),
            '6s': use(q4 & ~q3 & same, t), '6o': use(q4 & ~same, t), 'V3': use(q3, s), 'V4': use(q4, t)}


def scopes(frames):
    """Each book-season alone, then every book pooled over its own seasons."""
    for f in frames:
        yield f.book, str(f.season), [f]
    for book in sorted({f.book for f in frames}):
        v = [f for f in frames if f.book == book]
        yield book, 'pooled', v


def run(frames, log):
    groups = {id(f): sides(f.d.V3, f.d.V4) for f in frames}
    rows, tests = [], []
    for book, season, v in scopes(frames):
        for g, label in GROUPS.items():
            rows.append(dict(book=book, season=season, group=g, label=label,
                             **describe(v, [groups[id(f)][g] for f in v])))
        meta = dict(book=book, season=season)
        pick = lambda g: [groups[id(f)][g] for f in v]
        size = lambda s: int(sum((x != 0).sum() for x in s))

        def add(kind, retrospective, name_a, a, name_b, b):
            for r in contrast(v, a, b):
                tests.append(dict(**meta, comparison=kind, retrospective=retrospective, candidate_rule=name_a,
                                  baseline_rule=name_b, n_candidate=size(a), n_baseline=size(b), **r))
        for base in ('V3', 'V4'):
            add('as traded', False, 'agree >=1', pick('3'), f'{base} >=1', pick(base))
        for base, rest in (('V3', '5'), ('V4', '6')):
            add('agreed vs not agreed', False, 'agree >=1', pick('3'), f'{base} qualifies alone', pick(rest))
        add('one model alone', False, 'V4 qualifies alone', pick('6'), 'V3 qualifies alone', pick('5'))
        # Same number of picks per season, ranked with hindsight on the full season.
        low = [np.where(f.d.V3*f.d.V4 > 0, np.sign(f.d.V3)*np.minimum(f.d.V3.abs(), f.d.V4.abs()), 0) for f in v]
        n3 = [int((s != 0).sum()) for s in pick('3')]
        for base in ('V3', 'V4'):
            add('matched to agreement count', True, 'agree >=1', pick('3'), f'top {base}',
                [top(f.d[base].to_numpy(), n) for f, n in zip(v, n3)])
            k = [int((s != 0).sum()) for s in pick(base)]
            add(f'matched to {base} count', True, 'top agreement (smaller forecast)',
                [top(s, n) for s, n in zip(low, k)], f'{base} >=1', pick(base))
        # Does agreeing on direction beat simply skipping the weakest forecasts of one model?
        agree = [np.sign(s) for s in low]
        for base in ('V3', 'V4'):
            add('direction agreement, same count', True, 'same direction, any size', agree, f'largest {base}',
                [top(f.d[base].to_numpy(), int((s != 0).sum())) for f, s in zip(v, agree)])
    a = publish(pd.DataFrame(rows), 'agreement', keep=('per_day', 'per_week'))
    t = publish(pd.DataFrame(tests), 'agreement_tests', ('n_candidate', 'n_baseline'))
    # V4 starts each book-season equal to V3, so early agreement is automatic. Split by available history.
    weeks = log.set_index(['book', 'season', 'week']).trailing_rows
    early = []
    for book, season, v in scopes(frames):
        old = [weeks.loc[f.book, f.season].reindex(f.d.monday).to_numpy() >= 300 for f in v]
        for name, keep in (('fewer than 300 trailing games', False), ('300 or more trailing games', True)):
            for g in ('3', '5', '6', 'V3', 'V4'):
                pick = [np.where(m == keep, groups[id(f)][g], 0.) for f, m in zip(v, old)]
                early.append(dict(book=book, season=season, v4_history=name, group=g, label=GROUPS[g],
                                  **describe(v, pick)))
    e = publish(pd.DataFrame(early), 'agreement_by_history', keep=('per_day', 'per_week'))
    return a, t, e
