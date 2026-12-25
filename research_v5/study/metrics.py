"""Grading, week-block bootstrap and paired tests. Settlement and CLV come from research_v4.economics.

Weeks are Monday-Sunday blocks resampled with replacement inside each book-season; pooled results
resample each season separately and add the pieces. The same weekly draws are used for every rule in a
book-season, so differences between rules are paired.
"""
import zlib
import numpy as np
import pandas as pd
from scipy.stats import t as student
from research_v3.panel import fair, probs, vigfree
from research_v4.economics import grade

DRAWS = 4000
MIN_PICKS = 30       # per rule and season before a difference is tested
MIN_WEEKS = 8        # weeks with at least one pick before any interval or p-value is shown
COLS = ['n', 'changed', 'right', 'clv', 'clv1', 'clv2', 'clv3', 'priced', 'ev17', 'nv', 'roi', 'up', 'up_right',
        'down', 'down_right', 'games', 'ae', 'move', 'v3', 'v4', 'roi_half', 'roi_one']
I = {k: i for i, k in enumerate(COLS)}
RATIO = {'accuracy': ('right', 'changed'), 'hit_all': ('right', 'n'), 'clv': ('clv', 'n'), 'clv_ge1': ('clv1', 'n'),
         'clv_ge2': ('clv2', 'n'), 'clv_ge3': ('clv3', 'n'), 'price_clv': ('ev17', 'priced'),
         'novig_clv': ('nv', 'priced'), 'roi': ('roi', 'n'), 'mae': ('ae', 'games'), 'mean_move': ('move', 'n'),
         'mean_v3': ('v3', 'n'), 'mean_v4': ('v4', 'n'), 'roi_lose_half': ('roi_half', 'n'),
         'roi_lose_one': ('roi_one', 'n')}
METRICS = list(RATIO)+['balanced']


def settle(d, side, drift=0.):
    """One unit at the archived opening price with the number moved `drift` points against the pick."""
    price = np.where(side > 0, d.open_over, d.open_under)
    pay = np.where(price > 0, price/100, -100/price)
    margin = (d.total-d.open_total-side*drift).to_numpy()*side
    return np.where(side == 0, 0., np.select([margin > 0, margin < 0], [pay, -1.], default=0.))


class Frame:
    """One book-season with both sides of every game graded once."""

    def __init__(self, d):
        self.d = d.sort_values(['date', 'rowid']).reset_index(drop=True)
        d = self.d
        self.book, self.season = d.book.iloc[0], int(d.season.iloc[0])
        over, under = (grade(d.assign(pick=s), 'pick') for s in (1., -1.))
        self.roi = np.stack([under.roi, over.roi])
        self.ev = np.stack([under.ev17, over.ev17])
        self.half = np.stack([settle(d, np.full(len(d), s), .5) for s in (-1, 1)])
        self.one = np.stack([settle(d, np.full(len(d), s), 1.) for s in (-1, 1)])
        mu = fair(d.close_total, d.over_odds, d.under_odds, 17)
        o, u = probs(mu, d.open_total, 17)
        nv = np.asarray(o/(o+u)-vigfree(d.open_over, d.open_under))
        self.nv = np.stack([-nv, nv])
        self.y = d.move_actual.to_numpy(float)
        self.week, self.weeks = pd.factorize(d.date.dt.to_period('W'), sort=True)
        self.W = len(self.weeks)
        self.span = ((d.date.max()-d.date.min()).days+1)/7      # same convention as research_v4
        self.dates = d.date.nunique()
        seed = zlib.crc32(f'{self.book}{self.season}'.encode())
        self.draws = np.random.default_rng(seed).multinomial(self.W, np.full(self.W, 1/self.W), size=DRAWS)

    def rows(self, side, point=None):
        """Per-game contribution of a rule. side is -1, 0 or 1; point is its full-slate forecast."""
        y, s = self.y, np.asarray(side, float)
        pick = s != 0
        j = (s > 0).astype(int)
        k = np.arange(len(y))
        ev = self.ev[j, k]
        priced = pick & np.isfinite(ev)
        clv = y*s
        ae = np.abs(np.asarray(point)-y) if point is not None else np.zeros(len(y))
        z = np.zeros((len(y), len(COLS)))
        z[:, I['games']], z[:, I['ae']] = 1, ae
        for name, v, m in [
                ('n', 1., pick), ('changed', 1., pick & (y != 0)), ('right', 1., pick & (clv > 0)), ('clv', clv, pick),
                ('clv1', 1., pick & (clv >= 1)), ('clv2', 1., pick & (clv >= 2)), ('clv3', 1., pick & (clv >= 3)),
                ('priced', 1., priced), ('ev17', ev, priced), ('nv', self.nv[j, k], priced),
                ('roi', self.roi[j, k], pick), ('up', 1., pick & (y > 0)), ('up_right', 1., pick & (y > 0) & (s > 0)),
                ('down', 1., pick & (y < 0)), ('down_right', 1., pick & (y < 0) & (s < 0)), ('move', y, pick),
                ('v3', self.d.V3.to_numpy(), pick), ('v4', self.d.V4.to_numpy(), pick),
                ('roi_half', self.half[j, k], pick), ('roi_one', self.one[j, k], pick)]:
            z[m, I[name]] = np.broadcast_to(v, len(y))[m]
        return z

    def weekly(self, side, point=None):
        z = self.rows(side, point)
        out = np.zeros((self.W, len(COLS)))
        np.add.at(out, self.week, z)
        return out


def ratio(total, metric):
    with np.errstate(invalid='ignore', divide='ignore'):
        if metric == 'balanced':
            return .5*(total[..., I['up_right']]/total[..., I['up']]+total[..., I['down_right']]/total[..., I['down']])
        a, b = RATIO[metric]
        return total[..., I[a]]/total[..., I[b]]


def influence(weekly, total, metric):
    """Weekly linearised contribution to a ratio, centred on the overall value."""
    if metric == 'balanced':
        pairs = [('up_right', 'up', .5), ('down_right', 'down', .5)]
    else:
        pairs = [(*RATIO[metric], 1.)]
    out = np.zeros(len(weekly))
    for a, b, c in pairs:
        n = total[I[b]]
        out += c*(weekly[:, I[a]]-total[I[a]]/n*weekly[:, I[b]])/n
    return out


def boot(frames, weeklies):
    """Resampled totals: draws x columns, seasons resampled separately then added."""
    return sum(f.draws@w for f, w in zip(frames, weeklies))


def interval(x):
    x = x[np.isfinite(x)]
    return tuple(np.quantile(x, [.025, .975])) if len(x) > DRAWS/2 else (np.nan, np.nan)


def drawdown(frames, sides):
    """Largest peak-to-trough fall in units, settling each day as one block, seasons in order."""
    daily = []
    for f, s in sorted(zip(frames, sides), key=lambda q: q[0].season):
        z = f.rows(s)[:, I['roi']]
        daily.append(pd.Series(z).groupby(f.d.date.to_numpy()).sum().to_numpy())
    c = np.r_[0., np.concatenate(daily).cumsum()]
    return float((np.maximum.accumulate(c)-c).max())


def describe(frames, sides, points=None, ci=('accuracy', 'clv', 'roi')):
    """All metrics for one rule over one or several book-seasons of the same book."""
    points = points or [None]*len(frames)
    wk = [f.weekly(s, p) for f, s, p in zip(frames, sides, points)]
    tot = sum(w.sum(0) for w in wk)
    n = int(tot[I['n']])
    clv = np.concatenate([(f.y*s)[s != 0] for f, s in zip(frames, sides)])
    out = dict(n=n, changed=int(tot[I['changed']]), over=int(sum((s > 0).sum() for s in sides)),
               under=int(sum((s < 0).sum() for s in sides)), weeks=sum(f.W for f in frames),
               per_day=n/sum(f.dates for f in frames), per_week=n/sum(f.span for f in frames))
    for m in METRICS:
        if m == 'mae' and points[0] is None:
            continue
        out[m] = float(ratio(tot, m))
    out['median_clv'] = float(np.median(clv)) if n else np.nan
    out['units'] = float(tot[I['roi']])
    out['max_drawdown'] = drawdown(frames, sides)
    if n:       # treats picks as independent; shown because ~20 weekly blocks can understate uncertainty
        r = np.concatenate([f.rows(s)[s != 0, I['roi']] for f, s in zip(frames, sides)])
        se = r.std(ddof=1)/np.sqrt(n) if n > 1 else np.nan
        out['roi_iid_lo'], out['roi_iid_hi'] = out['roi']-1.96*se, out['roi']+1.96*se
    if ci and sum((w[:, I['n']] > 0).sum() for w in wk) >= MIN_WEEKS:
        b = boot(frames, wk)
        for m in ci:
            out[m+'_lo'], out[m+'_hi'] = interval(ratio(b, m))
    return out


def contrast(frames, cand, base, metrics=('accuracy', 'clv', 'price_clv', 'roi'), pc=None, pb=None):
    """Candidate minus baseline on the same weeks. For MAE a positive number means the candidate is better.

    Over several seasons the tested difference is the average of the within-season differences, weighted by
    slate size. Subtracting pooled averages instead (`diff_raw_pooled`) mixes in season effects whenever two
    rules spread their picks differently across seasons, so it is shown but never tested. Seasons where
    either rule has fewer than MIN_PICKS picks are left out of the difference and `seasons_used` says so.
    """
    pc, pb = pc or [None]*len(frames), pb or [None]*len(frames)
    a = [f.weekly(s, p) for f, s, p in zip(frames, cand, pc)]
    b = [f.weekly(s, p) for f, s, p in zip(frames, base, pb)]
    rows = []
    for m in metrics:
        sign = -1 if m == 'mae' else 1
        va, vb = (float(ratio(sum(w.sum(0) for w in x), m)) for x in (a, b))
        gap, var, df, draws, weight, used, active = 0., 0., 0, 0., 0., [], np.zeros(2, int)
        for f, wa, wb in zip(frames, a, b):
            ta, tb = wa.sum(0), wb.sum(0)
            d = sign*(ratio(ta, m)-ratio(tb, m))
            if not np.isfinite(d) or min(ta[I['n']], tb[I['n']]) < MIN_PICKS:
                continue
            g = len(f.d)
            used.append(str(f.season))
            active += [(wa[:, I['n']] > 0).sum(), (wb[:, I['n']] > 0).sum()]
            u = influence(wa, ta, m)-influence(wb, tb, m)
            gap, weight, df = gap+g*d, weight+g, df+f.W-1
            var += g*g*f.W/(f.W-1)*((u-u.mean())**2).sum()
            draws = draws+g*sign*(ratio(f.draws@wa, m)-ratio(f.draws@wb, m))
        rec = dict(metric=m, candidate_value=va, baseline_value=vb, diff_raw_pooled=sign*(va-vb))
        rec['seasons_used'] = ' '.join(used)
        if weight:
            rec['diff'] = gap/weight
        if weight and active.min() >= MIN_WEEKS:
            se = np.sqrt(var)/weight
            rec['lo'], rec['hi'] = interval(draws/weight)
            rec['se'] = se
            rec['p'] = float(2*student.sf(abs(rec['diff'])/se, df)) if se > 1e-12 else 1.
        rows.append(rec)
    return rows


def top(score, n):
    """Retrospective: keep the n largest |score| of the season. Ties broken by row order."""
    order = np.argsort(-np.abs(score), kind='stable')[:n]
    out = np.zeros(len(score))
    out[order] = np.sign(score[order])
    return out
