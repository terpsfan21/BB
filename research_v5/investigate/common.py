"""Loading, scoring and week-block resampling shared by every table. Read-only on all inputs."""
from pathlib import Path
import numpy as np
import pandas as pd
from research_v3.panel import payout, vigfree

OUT = Path('research_v5/investigate/results')
SCRATCH = Path('work5/investigate')
F = Path('data/processed')
KEY = ['book', 'season', 'rowid']
DRAWS = 4000
SETS = [('DraftKings', 2024), ('DraftKings', 2026), ('ESPN BET', 2024), ('ESPN BET', 2025), ('ESPN BET', 2026)]


def everything():
    """All fitted rows (mixed warmup and explicit) with V3 as G. Row order matches research_v4.cutoff.panel."""
    return pd.read_parquet('work4/candidates.parquet')


def load():
    """One row per explicit book quote: V3, V4 and their mean, plus week and tier labels."""
    c = everything()
    c = c[c.source.eq('explicit')]
    r = pd.read_parquet('work4/regime.parquet')[KEY + ['team', 'weekly']]
    d = c.merge(r, on=KEY, validate='1:1').rename(columns={'G': 'V3', 'team': 'V4'})
    p = pd.read_parquet(F/'p2_games.parquet', columns=['season', 'muid', 'majors', 'tip_utc', 'h1_total'])
    g = pd.read_parquet(F/'games.parquet', columns=['season', 'muid', 'neutral', 'game_type'])
    d = d.merge(p, on=['season', 'muid'], how='left', validate='m:1')
    d = d.merge(g, on=['season', 'muid'], how='left', validate='m:1')
    d['V5'] = (d.V3 + d.V4)/2
    d['F'] = d.C + d.open_total
    d['y'] = d.move_actual
    d['week'] = d.date.dt.to_period('W').dt.start_time
    d['half_open'] = d.open_total % 1 != 0
    d['skew'] = vigfree(d.open_over, d.open_under) - .5
    if len(d) != len(r) or d.duplicated(KEY).any():
        raise ValueError('explicit rows do not match the V4 table')
    # Keep the archive row order: V4's 1,100-game cap breaks same-day ties by it.
    return d.reset_index(drop=True)


def hits(y, p):
    """1, 0 or .5 (no call) on changed lines. NaN when the line did not change."""
    s = np.sign(np.asarray(p, float))*np.sign(np.asarray(y, float))
    return np.where(np.asarray(y) == 0, np.nan, np.where(s > 0, 1., np.where(s < 0, 0., .5)))


def profit(d, side):
    """One unit on `side` at the archived opening total and price. Pushes refund."""
    res = np.sign((d.total - d.open_total).to_numpy(float))*np.asarray(side)
    price = np.where(np.asarray(side) > 0, d.open_over, d.open_under)
    return np.where(np.asarray(side) == 0, np.nan, np.where(res > 0, payout(price), res))


def draws(week, columns, n=DRAWS, seed=5150):
    """Resample whole weeks. Returns n rows of summed columns."""
    a = pd.DataFrame(np.column_stack(columns)).groupby(np.asarray(week)).sum().to_numpy()
    k = len(a)
    w = np.random.default_rng(seed).multinomial(k, np.full(k, 1/k), size=n)
    return w@a


def ratio(week, num, den=None, n=DRAWS, seed=5150):
    """Estimate, 95% week-block interval (none below four weeks) and draws of sum(num)/sum(den)."""
    num = np.asarray(num, float)
    den = np.isfinite(num).astype(float) if den is None else np.asarray(den, float)
    num = np.nan_to_num(num)
    if den.sum() == 0:
        return np.nan, np.nan, np.nan, np.full(n, np.nan)
    b = draws(week, [num, den], n, seed)
    v = b[:, 0]/np.where(b[:, 1] == 0, np.nan, b[:, 1])
    lo, hi = np.nanquantile(v, [.025, .975]) if pd.Series(np.asarray(week)).nunique() >= 4 else (np.nan, np.nan)
    return num.sum()/den.sum(), lo, hi, v


def slope_corr(week, x, y, n=DRAWS, seed=5150):
    """OLS slope of y on x and their correlation, each with week-block draws."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    few = pd.Series(np.asarray(week)).nunique() < 4
    b = draws(week, [np.ones_like(x), x, y, x*y, x*x, y*y], n, seed)
    b = np.vstack([[len(x), x.sum(), y.sum(), x@y, x@x, y@y], b])
    k = b[:, 0]
    sxy = b[:, 3] - b[:, 1]*b[:, 2]/k
    sxx = b[:, 4] - b[:, 1]**2/k
    syy = b[:, 5] - b[:, 2]**2/k
    slope, r = sxy/sxx, sxy/np.sqrt(sxx*syy)
    if few:
        slope[1:] = r[1:] = np.nan
    return slope, r


def est(prefix, v):
    """First element is the point estimate, the rest are bootstrap draws."""
    lo, hi = (np.nan, np.nan) if np.isnan(v[1:]).all() else np.nanquantile(v[1:], [.025, .975])
    return {prefix: v[0], prefix+'_lo': lo, prefix+'_hi': hi}


def day_rho(d, a, b, given=None, least=8):
    """Within-day Spearman correlation, averaged with game weights. Removes any shift common to a day.

    `given` partials a third column out of the within-day ranks.
    """
    rows = []
    for (w, _), q in d.groupby(['week', 'date']):
        if len(q) < least or q[a].nunique() < 2 or q[b].nunique() < 2:
            continue
        r = q[[a, b]].rank()
        c = r[a].corr(r[b])
        if given:
            z = q[given].rank()
            if z.nunique() < 2:
                continue
            u, v = r[a].corr(z), r[b].corr(z)
            c = (c - u*v)/np.sqrt((1-u*u)*(1-v*v))
        rows.append((w, len(q), c))
    t = pd.DataFrame(rows, columns=['week', 'n', 'rho']).dropna()
    m, lo, hi, v = ratio(t.week, t.rho*t.n, t.n)
    return m, lo, hi, v, int(t.n.sum())


def save(name, table, digits=5):
    OUT.mkdir(parents=True, exist_ok=True)
    t = table if isinstance(table, pd.DataFrame) else pd.DataFrame(table)
    banned = {'rowid', 'muid', 'espn_id', 'team1', 'team2'} & set(t.columns)
    if banned:
        raise ValueError(f'per-game columns cannot be published: {banned}')
    t.round(digits).to_csv(OUT/(name + '.csv'), index=False)
    return t


def sets(d):
    for book, season in SETS:
        yield dict(book=book, season=season), d[d.book.eq(book) & d.season.eq(season)].reset_index(drop=True)


def fold(season):
    """Refit V3 on earlier seasons exactly as archived. Returns a scorer for any frame with rowid and open_total."""
    from sklearn.linear_model import Ridge
    from research_v4.models import features, panel, SRC
    d = panel()
    x = features(d)
    tr = d.season.lt(season).to_numpy()
    mu, sd = x[tr].mean(), x[tr].std().replace(0, 1)
    pen = pd.read_csv(SRC/'choices.csv').set_index('year').alpha.loc[season]
    z = ((x[tr] - mu)/sd).clip(-5, 5).to_numpy()
    y = d.move_actual.to_numpy()[tr]
    model = Ridge(alpha=pen*len(z)).fit(z, y)

    def score(q, m=model):
        return m.predict(((features(q) - mu)/sd).clip(-5, 5).to_numpy())

    def refit(labels):
        return Ridge(alpha=pen*len(z)).fit(z, labels)
    score.refit, score.labels, score.seasons, score.weeks = refit, y, d.season.to_numpy()[tr], d.date[tr].dt.to_period('W').to_numpy()
    return score
