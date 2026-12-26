"""Block resampling, jackknife tests, Holm and the only writer of results/."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import t as student

RESULTS = Path(__file__).resolve().parent/'results'
DRAWS = 4000
SEED = 20261226
TESTS = []          # planned tests in plan order, filled by the modules


def blocks(block, cols, f, null=None, draws=DRAWS, least=6):
    """f maps summed columns (last axis) to a statistic. Whole blocks are resampled.

    Returns estimate, 95% percentile interval, p against `null` and the number of blocks. The p-value uses
    the delete-one-block standard error and a t distribution with blocks minus one degrees of freedom.
    """
    M = pd.DataFrame(np.column_stack(cols).astype(float)).groupby(np.asarray(block)).sum().to_numpy()
    k, tot = len(M), M.sum(0)
    out = dict(est=np.nan, lo=np.nan, hi=np.nan, p=np.nan, blocks=k)
    with np.errstate(all='ignore'):
        out['est'] = float(f(tot))
        if k < least:
            return out
        w = np.random.default_rng(SEED).multinomial(k, np.full(k, 1/k), size=draws)
        v = f(w@M)
        if np.isfinite(v).mean() > .5:
            out['lo'], out['hi'] = np.nanquantile(v, [.025, .975])
        if null is not None:
            j = f(tot-M)
            se = np.sqrt((k-1)/k*((j-j.mean())**2).sum())
            if se > 0:
                out['p'] = float(2*student.sf(abs(out['est']-null)/se, k-1))
    return out


def mean(block, x, null=None, by=None):
    """Mean of x, or sum(x)/sum(by)."""
    by = np.ones(len(x)) if by is None else by
    return blocks(block, [x, by], lambda s: s[..., 0]/s[..., 1], null)


def gap(block, a, na, b, nb):
    """Difference of two ratios measured on the same blocks."""
    return blocks(block, [a, na, b, nb], lambda s: s[..., 0]/s[..., 1]-s[..., 2]/s[..., 3], 0.)


def slope(block, x, y, null=0., given=()):
    """OLS slope of y on x with an intercept and optional controls."""
    X = np.column_stack([np.asarray(x, float), np.ones(len(x)), *given])
    k = X.shape[1]
    cols = [X[:, i]*X[:, j] for i in range(k) for j in range(k)]+[X[:, i]*np.asarray(y, float) for i in range(k)]

    def f(s):
        A, b = s[..., :k*k].reshape(*s.shape[:-1], k, k), s[..., k*k:]
        A = A+np.eye(k)*1e-9
        return np.linalg.solve(A, b[..., None])[..., 0, 0]
    return blocks(block, cols, f, null)


def test(name, question, r, unit):
    """Register a planned test. `r` is the output of one of the functions above."""
    TESTS.append(dict(test=name, question=question, unit=unit, **r))
    return r


def holm(p):
    p = np.asarray(p, float)
    out, run, m = np.full(len(p), np.nan), 0., np.isfinite(p).sum()
    for i, j in enumerate(np.argsort(np.where(np.isfinite(p), p, np.inf))[:m]):
        run = max(run, min(1., (m-i)*p[j]))
        out[j] = run
    return out


def save(name, rows, counts=('n',), digits=4):
    """Aggregates only. Numbers resting on one to four games are blanked."""
    t = pd.DataFrame(rows)
    banned = {'game', 'pl_event', 'espn_id', 'muid', 'rowid', 'away', 'home', 'team1', 'team2'} & set(t.columns)
    if banned:
        raise ValueError(f'per-game columns cannot be published: {banned}')
    small = np.zeros(len(t), bool)
    for c in counts:
        small |= t[c].lt(5).to_numpy()
    t.loc[small, [c for c in t.columns if t[c].dtype.kind == 'f' and c not in counts]] = np.nan
    RESULTS.mkdir(exist_ok=True)
    t.round(digits).to_csv(RESULTS/f'{name}.csv', index=False)
    return t
