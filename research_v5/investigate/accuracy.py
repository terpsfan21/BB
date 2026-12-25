"""Move size, decomposition of the 2024-26 rise, gain over market-only baselines and stability: items 6 and 10."""
from itertools import combinations
from math import factorial
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from .baselines import MARKET, update
from .common import DRAWS, day_rho, hits, ratio, save, sets

MOVE = [0, .75, 1.75, 2.75, 3.75, 5.75, np.inf]
MOVE_NAMES = ['0.5', '1-1.5', '2-2.5', '3-3.5', '4-5.5', '6+']
PRED = [0, .25, .5, 1, 1.5, 2, np.inf]
PRED_NAMES = ['<0.25', '0.25-0.5', '0.5-1', '1-1.5', '1.5-2', '2+']
MODELS = ('persist', 'V3', 'V4', 'V5')


def buckets(d):
    rows = []
    for k, b in sets(d):
        for m in MODELS:
            h = hits(b.y, b[m])
            for unit, v, edge, names in [('actual move', b.y.abs(), MOVE, MOVE_NAMES), ('forecast', b[m].abs(), PRED, PRED_NAMES)]:
                cut = pd.cut(v, edge, right=False, labels=names)
                for name in names:
                    q = (cut == name) & (b.y != 0)
                    if q.sum() >= 20:
                        a, lo, hi, _ = ratio(b.week[q], h[q])
                        rows.append(dict(**k, model=m, bucket_of=unit, bucket=name, changed=int(q.sum()),
                                         share=q.sum()/(b.y != 0).sum(), acc=a, acc_lo=lo, acc_hi=hi))
    save('buckets', rows)


def cells(q, model, factors):
    """Integer code of each changed game's cell."""
    parts = []
    for f in factors:
        if f == 'size':
            parts.append(np.digitize(q.y.abs(), MOVE))
        elif f == 'half-point':
            parts.append((q.y.abs() < .75).astype(int))
        elif f == 'forecast':
            parts.append(np.digitize(q[model].abs(), PRED))
        elif f == 'direction':
            parts.append((q.y > 0).astype(int))
        elif f == 'coverage':
            month = q.date.dt.month.map({11: 0, 12: 1, 1: 2, 2: 2, 3: 3, 4: 3})
            parts.append(month*10 + q.majors.clip(upper=1)*2 + q.neutral)
    return [tuple(t) for t in np.column_stack(parts)] if parts else [()]*len(q)


class Pair:
    """Two seasons of changed games on a shared cell grid with week-resampled counts."""

    def __init__(self, a, b, model, n=DRAWS, seed=99):
        self.model, self.sides, self.n = model, [q[q.y != 0].reset_index(drop=True) for q in (a, b)], n
        rng = np.random.default_rng(seed)
        self.w, self.weeks = [], []
        for q in self.sides:
            code, u = pd.factorize(q.week)
            k = len(u)
            self.weeks.append(code)
            self.w.append(np.vstack([np.ones(k), rng.multinomial(k, np.full(k, 1/k), size=n)]))

    def table(self, factors):
        c = [cells(q, self.model, factors) for q in self.sides]
        code = {v: i for i, v in enumerate(sorted(set(c[0]) | set(c[1])))}
        out = []
        for q, cc, wk, w in zip(self.sides, c, self.weeks, self.w):
            j = np.array([code[v] for v in cc])
            h = hits(q.y, q[self.model])
            N, H = np.zeros((w.shape[1], len(code))), np.zeros((w.shape[1], len(code)))
            np.add.at(N, (wk, j), 1.)
            np.add.at(H, (wk, j), h)
            out += [w@N, w@H]
        return out

    def composition(self, factors):
        """Kitagawa composition term. A cell seen in one season only is assumed to have an equal hit rate in both."""
        n0, h0, n1, h1 = self.table(factors)
        p0, p1 = n0/n0.sum(1, keepdims=True), n1/n1.sum(1, keepdims=True)
        with np.errstate(invalid='ignore', divide='ignore'):
            a0, a1 = h0/n0, h1/n1
        a0, a1 = np.where(np.isnan(a0), a1, a0), np.where(np.isnan(a1), a0, a1)
        a0, a1 = np.nan_to_num(a0), np.nan_to_num(a1)
        comp = ((p1-p0)*(a0+a1)/2).sum(1)
        total = h1.sum(1)/n1.sum(1) - h0.sum(1)/n0.sum(1)
        # Direct standardisation: each season's hit rates applied to the other's cell mix.
        new_on_old, old_on_new = (p0*a1).sum(1), (p1*a0).sum(1)
        return comp, total, h0.sum(1)/n0.sum(1), h1.sum(1)/n1.sum(1), new_on_old, old_on_new


def reweight(d):
    """Accuracy with the other season's mix of move and forecast size."""
    rows = []
    for m in MODELS:
        for book in ('DraftKings', 'ESPN BET'):
            a, b = [d[d.book.eq(book) & d.season.eq(s)] for s in (2024, 2026)]
            pair = Pair(a, b, m)
            for f in (['size'], ['forecast'], ['size', 'forecast'], ['size', 'direction'], ['size', 'forecast', 'direction'], ['coverage']):
                comp, total, r0, r1, no, on = pair.composition(f)
                q = lambda v: np.nanquantile(v[1:], [.025, .975])
                share = comp[0]/total[0]
                rows.append(dict(book=book, model=m, matched_on=' x '.join(f), acc_2024=r0[0], acc_2026=r1[0], rise=total[0],
                    acc_2026_at_2024_mix=no[0], acc_2024_at_2026_mix=on[0], rise_at_2024_mix=no[0]-r0[0], rise_at_2026_mix=r1[0]-on[0],
                    explained=comp[0], explained_lo=q(comp)[0], explained_hi=q(comp)[1], share_explained=share,
                    remaining=total[0]-comp[0], remaining_lo=q(total-comp)[0], remaining_hi=q(total-comp)[1]))
    save('reweight', rows)


def decomposition(d):
    """Shapley split of the DraftKings rise over move size, direction mix and coverage. The rest is alignment."""
    names = ('size', 'direction', 'coverage')
    rows = []
    a, b = [d[d.book.eq('DraftKings') & d.season.eq(s)] for s in (2024, 2026)]
    for m in MODELS:
        pair = Pair(a, b, m)
        value = {(): 0.}
        for r in (1, 2, 3):
            for s in combinations(names, r):
                value[s], total, r0, r1, *_ = pair.composition(list(s))
        parts = {}
        for f in names:
            others = [x for x in names if x != f]
            v = 0.
            for r in range(3):
                for s in combinations(others, r):
                    w = factorial(r)*factorial(2-r)/6
                    v = v + w*(value[tuple(x for x in names if x in s + (f,))] - value[s])
            parts[f] = v
        parts['of size: 2024 half-point moves alone'] = pair.composition(['half-point'])[0]
        parts['remaining alignment'] = total - value[names]
        parts['total rise'] = total
        for f, v in parts.items():
            lo, hi = np.quantile(v[1:], [.025, .975])
            rows.append(dict(model=m, component=f, points=100*v[0], lo=100*lo, hi=100*hi, share=v[0]/total[0]))
    save('decomposition', rows)


def chance(b, cols, least=150, penalty=10.):
    """P(up | changed) from an embargoed in-season logistic fit. 0.5 until `least` changed games exist."""
    p = np.full(len(b), .5)
    X, up, ch = b[cols].to_numpy(float), (b.y > 0).to_numpy(), (b.y != 0).to_numpy()
    for w in np.unique(b.week):
        old = ((b.date < pd.Timestamp(w) - pd.Timedelta(days=7)) & ch).to_numpy()
        now = b.week.eq(w).to_numpy()
        if old.sum() >= least:
            m = LogisticRegression(C=penalty, max_iter=500).fit(X[old], up[old])
            p[now] = m.predict_proba(X[now])[:, 1]
    return p


def increment(d):
    """Gain of each basketball forecast over the strongest market-only forecast, on identical games."""
    rows = []
    for k, b in sets(d):
        # The comparator is chosen with hindsight, separately per metric, which favours the baseline.
        best_acc = max(MARKET, key=lambda c: np.nanmean(hits(b.y, b[c])))
        best_mae = min(MARKET + ['unchanged'], key=lambda c: (b[c]-b.y).abs().mean())
        y, ch = b.y.to_numpy(), (b.y != 0).to_numpy()
        loss = lambda p: np.where(ch, -np.log(np.where(y > 0, p, 1-p)), np.nan)
        base = loss(chance(b, ['persist']))
        for m in ('V3', 'V4', 'V5'):
            err = lambda c: (b[c]-b.y).abs().to_numpy()
            tests = [('accuracy (points)', best_acc, 100*(hits(y, b[m]) - hits(y, b[best_acc]))),
                     ('accuracy (points)', 'persist', 100*(hits(y, b[m]) - hits(y, b.persist))),
                     ('MAE of close', best_mae, err(best_mae) - err(m)),
                     ('MAE of close', 'unchanged', np.abs(y) - err(m)),
                     ('log-loss, recalibrated', 'persist', base - loss(chance(b, [m]))),
                     ('log-loss, added to persist', 'persist', base - loss(chance(b, ['persist', m]))),
                     ('CLV (points)', best_acc, np.sign(b[m])*y - np.sign(b[best_acc])*y)]
            for metric, ref, gain in tests:
                e, lo, hi, _ = ratio(b.week, gain)
                rows.append(dict(**k, model=m, metric=metric, baseline=ref, gain=e, lo=lo, hi=hi, n=int(np.isfinite(gain).sum())))
    save('increment', pd.DataFrame(rows).drop_duplicates(['book', 'season', 'model', 'metric', 'baseline']))


def within(d):
    """Ranking inside a day and accuracy after removing weekly, daily and team averages."""
    rows, last = [], {}
    for k, b in sets(d):
        for m in ('price_wf', 'drift_team', 'persist', 'gap_v3a', 'V3', 'V4', 'V5'):
            r, lo, hi, v, n = day_rho(b, m, 'y')
            row = dict(**k, model=m, games=n, day_rho=r, day_rho_lo=lo, day_rho_hi=hi)
            if m in ('gap_v3a', 'V3', 'V4', 'V5'):
                q, lo, hi, _, _ = day_rho(b, m, 'y', given='persist')
                row.update(day_rho_given_persist=q, given_lo=lo, given_hi=hi)
            for unit in ('week', 'date'):
                dy, dp = b.y - b.groupby(unit).y.transform('mean'), b[m] - b.groupby(unit)[m].transform('mean')
                h = np.where(b.y == 0, np.nan, hits(dy, dp))
                row[f'acc_demeaned_{unit}'], row[f'{unit}_lo'], row[f'{unit}_hi'], _ = ratio(b.week, h)
            y2, p2 = _two_way(b, b.y), _two_way(b, b[m])
            row['r_raw'] = b.y.corr(b[m])
            row['r_without_week_and_team_means'] = np.corrcoef(y2, p2)[0, 1]
            rows.append(row)
            last[k['book'], k['season'], m] = v
    save('within_day', rows)
    out = []
    for m in ('persist', 'V3', 'V4', 'V5'):
        diff = last['DraftKings', 2026, m] - np.random.default_rng(3).permutation(last['DraftKings', 2024, m])
        out.append(dict(model=m, rise_in_day_rho=np.mean(diff), lo=np.quantile(diff, .025), hi=np.quantile(diff, .975)))
    save('within_day_rise', out)


def _two_way(b, v):
    """Residual after week effects and each side's team effect (hindsight, all weeks)."""
    teams = pd.factorize(pd.concat([b.team1, b.team2]))[0].reshape(2, -1)
    weeks = pd.factorize(b.week)[0]
    n = len(b)
    A = np.zeros((n, weeks.max()+1+teams.max()+1))
    A[np.arange(n), weeks] = 1
    for t in teams:
        A[np.arange(n), weeks.max()+1+t] += 1
    return v.to_numpy() - A@np.linalg.lstsq(A, v.to_numpy(), rcond=None)[0]


def stability(d):
    """V4's learned state by month, persistence of team effects and spread of accuracy over teams."""
    rows, teams = [], []
    for k, b in sets(d):
        flat = update(b, b.V3, teams=False)
        np.testing.assert_allclose(flat, b.weekly, atol=1e-9)
        eff = b.V4 - b.weekly
        for name, q in [('all', b)] + list(b.groupby(b.date.dt.to_period('M').astype(str))):
            if len(q) < 50:
                continue
            i = q.index
            s = np.polyfit(q.V3, flat[i], 1)
            h = {m: hits(q.y, q[m]) for m in ('V3', 'weekly', 'V4', 'persist')}
            a, lo, hi, _ = ratio(q.week, 100*(h['V4'] - h['V3']))
            rows.append(dict(**k, month=name, n=len(q), weekly_slope=s[0], weekly_intercept=s[1], team_effect_sd=eff[i].std(),
                r_team_effect_with_v3_error=eff[i].corr(q.y - flat[i]) if eff[i].std() > 0 else np.nan,
                **{'acc_'+m: np.nanmean(v) for m, v in h.items()}, V4_minus_V3=a, V4_minus_V3_lo=lo, V4_minus_V3_hi=hi,
                mae_gain_V4_over_V3=((q.V3-q.y).abs() - (q.V4-q.y).abs()).mean(),
                signals_V3=int((q.V3.abs() >= 1).sum()), signals_V4=int((q.V4.abs() >= 1).sum())))
        # Do a team's leftover moves repeat from the first half of the season to the second?
        mid = b.date.sort_values().iloc[len(b)//2]
        for src, e in [('raw move', b.y - b.y.mean()), ('V3 error', b.y - b.V3)]:
            t = pd.concat([pd.DataFrame(dict(team=b[c], e=e, late=b.date > mid)) for c in ('team1', 'team2')])
            g = t.groupby(['team', 'late']).e.agg(['mean', 'size']).unstack()
            g = g.dropna()
            g = g[g['size'].min(axis=1) >= 6]
            if len(g) < 30:
                continue
            r = g['mean'][False].corr(g['mean'][True])
            rng = np.random.default_rng(17)
            null = [np.corrcoef(g['mean'][False], rng.permutation(g['mean'][True]))[0, 1] for _ in range(2000)]
            teams.append(dict(**k, measure=f'half-season persistence of team mean {src}', teams=len(g), value=r, null_p95=np.quantile(null, .95)))
        t = pd.concat([pd.DataFrame(dict(team=b[c], h3=hits(b.y, b.V3), h4=hits(b.y, b.V4))) for c in ('team1', 'team2')]).dropna()
        g = t.groupby('team').agg(n=('h3', 'size'), v3=('h3', 'mean'), v4=('h4', 'mean'))
        g = g[g.n >= 8]
        if len(g) < 30:
            continue
        for m in ('v3', 'v4'):
            p = np.average(g[m], weights=g.n)
            spread = np.sqrt(max(0, g[m].var() - np.mean(p*(1-p)/g.n)))
            for name, v in [('share of teams above 50%', (g[m] > .5).mean()), ('10th percentile team accuracy', g[m].quantile(.1)),
                            ('median team accuracy', g[m].median()), ('team accuracy sd beyond sampling', spread)]:
                teams.append(dict(**k, measure=f'{m.upper()} {name}', teams=len(g), value=v))
    save('stability', rows)
    save('teams', teams)


def run(d):
    buckets(d)
    reweight(d)
    decomposition(d)
    increment(d)
    within(d)
    stability(d)
