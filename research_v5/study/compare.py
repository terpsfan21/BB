"""Part 2. Every candidate against V3 and V4, by book, season and threshold."""
import numpy as np
import pandas as pd
from research_v3.evaluate import holm
from .agreement import scopes
from .candidates import NAMES
from .data import publish
from .metrics import contrast, describe, top

THRESHOLDS = (0, .5, 1, 1.5, 2, 3)
MODELS = ('V3', 'V4', *NAMES)


def pick(f, m, t):
    s = f.d[m+'_sig'].to_numpy(float)
    return np.where(np.abs(s) >= t, np.sign(s), 0.)


def run(frames):
    rows, tests, matched = [], [], []
    for book, season, v in scopes(frames):
        meta = dict(book=book, season=season)
        pts = {m: [f.d[m].to_numpy(float) for f in v] for m in MODELS}
        for t in THRESHOLDS:
            s = {m: [pick(f, m, t) for f in v] for m in MODELS}
            for m in MODELS:
                r = describe(v, s[m], pts[m])
                r['coverage'] = r['n']/sum(len(f.d) for f in v)
                rows.append(dict(**meta, model=m, name=NAMES.get(m, 'Benchmark'), threshold=t, **r))
            size = {m: int(sum((x != 0).sum() for x in s[m])) for m in MODELS}
            for m in ('V3', *MODELS[2:]):
                for base in ('V3', 'V4'):
                    if m == base:
                        continue
                    # Point error and full-slate direction belong to threshold zero only.
                    ms = ('mae', 'accuracy', 'balanced', 'clv', 'roi') if t == 0 else (
                        'accuracy', 'balanced', 'clv', 'price_clv', 'roi', 'roi_lose_half', 'roi_lose_one')
                    for r in contrast(v, s[m], s[base], ms, pts[m], pts[base]):
                        tests.append(dict(**meta, model=m, baseline=base, threshold=t, n_candidate=size[m],
                                          n_baseline=size[base], **r))
            if t == 1:
                for m in MODELS[2:]:
                    for base in ('V3', 'V4'):
                        n = [int((x != 0).sum()) for x in s[base]]
                        a = [top(f.d[m+'_sig'].to_numpy(float), k) for f, k in zip(v, n)]
                        for r in contrast(v, a, s[base], ('accuracy', 'clv', 'price_clv', 'roi')):
                            matched.append(dict(**meta, model=m, baseline=base, n_baseline=sum(n),
                                                n_candidate=int(sum((x != 0).sum() for x in a)),
                                                retrospective=True, **r))
    a, t, m = pd.DataFrame(rows), pd.DataFrame(tests), pd.DataFrame(matched)
    # Primary family: pooled DraftKings, all candidates, both benchmarks, one test per endpoint.
    primary = (t.book == 'DraftKings') & (t.season == 'pooled') & (t.model != 'V3') & (
        ((t.threshold == 0) & t.metric.isin(['mae', 'accuracy'])) | ((t.threshold == 1) & t.metric.isin(['clv', 'roi'])))
    t['primary_family'] = primary
    t.loc[primary, 'holm_primary'] = holm(t.loc[primary, 'p'])
    # The harsher correction: every test in this file at once.
    t['holm_all'] = holm(t.p)
    m['holm_all'] = holm(m.p)
    a = publish(a, 'comparison', keep=('threshold', 'mae', 'coverage', 'per_day', 'per_week'))
    t = publish(t, 'comparison_tests', ('n_candidate', 'n_baseline'), keep=('threshold',))
    m = publish(m, 'comparison_matched', ('n_candidate', 'n_baseline'))
    return a, t, m
