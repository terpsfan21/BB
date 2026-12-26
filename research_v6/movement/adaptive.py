"""Regime tables and versions of the V4 formula that adapt faster. Rules R1 to R4 are defined in PLAN.md."""
import numpy as np
import pandas as pd
from research_v5.study.data import EMBARGO
from research_v5.study.metrics import interval

CAP, KAPPA, TEAM = 1100, 300, 25
STRENGTHS = (75, 150, 300, 600, 1200)
DAY = np.timedelta64(1, 'D')


def line(x, y, w, kappa):
    """Weighted intercept and slope of the move on V3, shrunk to 0 and 1."""
    a = np.array([[w.sum()+kappa, w@x], [w@x, w@(x*x)+kappa]])
    return np.linalg.solve(a, [w@y, w@(x*y)+kappa])


def replay(b, rule=None, line_rule=None):
    """V4's weekly update for one book-season. `rule(cut, x, y, dates)` returns game weights and shrinkage strength.

    With no rule this is V4 itself, including the unstable same-day sort of the archived code.
    """
    out = np.full(len(b), np.nan)
    team = pd.factorize(np.r_[b.team1, b.team2])[0].reshape(2, -1)
    pos = pd.Series(range(len(b)), index=b.index)
    monday, g = b.monday.to_numpy(), b.G.to_numpy(float)
    for w in np.unique(monday):
        cut = pd.Timestamp(w)-EMBARGO
        h = pos[b[b.date < cut].sort_values('date').tail(CAP).index].to_numpy()
        x, y, dates = g[h], b.move_actual.to_numpy(float)[h], b.date.to_numpy()[h]
        weight, kappa = rule(np.datetime64(cut), x, y, dates) if rule else (np.ones(len(h)), KAPPA)
        b0, b1 = line(x, y, weight, kappa) if line_rule is None else line_rule
        e = weight*(y-b0-b1*x)
        n = team.max()+1
        total = np.bincount(team[0, h], e, n)+np.bincount(team[1, h], e, n)
        games = np.bincount(team[0, h], weight, n)+np.bincount(team[1, h], weight, n)
        effect = total/(games+TEAM)
        new = np.flatnonzero(monday == w)
        out[new] = b0+b1*g[new]+effect[team[0, new]]+effect[team[1, new]]
    return out


def decay(cut, x, y, dates, half_life=28):
    return .5**((cut-dates)/DAY/half_life), KAPPA


def reset(cut, x, y, dates, days=21):
    """Keep only the latest three weeks if their slope clearly differs from the older games."""
    late = dates >= cut-days*DAY
    if min(late.sum(), (~late).sum()) >= 100:
        (s1, v1), (s0, v0) = (slope(x[m], y[m]) for m in (late, ~late))
        if abs(s1-s0) > 2*np.sqrt(v1+v0):
            return late.astype(float), KAPPA
    return np.ones(len(x)), KAPPA


def slope(x, y):
    """Least-squares slope and its heteroscedasticity-robust variance."""
    z = x-x.mean()
    s = z@y/(z@z)
    e = y-y.mean()-s*z
    return s, (z*z)@(e*e)/(z@z)**2


def equal_juice(q):
    return (q.open_over == q.open_under).mean() if q.sk.notna().any() else np.nan


def format_change(d, b, cut_monday):
    """True when this season's earlier openers differ in format from the book's earlier seasons. No labels used."""
    seen = b[b.date < cut_monday]
    old = d[d.season < b.season.iloc[0]]
    same = old[old.book == b.book.iloc[0]]
    old = same if len(same) else old
    if len(seen) < 100:
        return False
    half = abs((seen.open_total % 1 != 0).mean()-(old.open_total % 1 != 0).mean())
    juice = abs(equal_juice(seen)-equal_juice(old))
    return bool(half > .25 or juice > .25)


def rules(d):
    """R1 to R4 for every book-season, plus the hindsight bound."""
    out = {k: np.full(len(d), np.nan) for k in ('R1', 'R2', 'R3', 'R4', 'oracle')}
    fired, chosen = [], []
    for (book, year), ix in d.groupby(['book', 'season']).groups.items():
        b = d.loc[ix]
        fixed = np.stack([replay(b, lambda c, x, y, t, k=k: (np.ones(len(x)), k)) for k in STRENGTHS])
        assert np.allclose(fixed[STRENGTHS.index(KAPPA)], b.V4, atol=1e-9, rtol=0)
        error = np.abs(fixed-b.move_actual.to_numpy())
        r1 = np.empty(len(b))
        for w in np.unique(b.monday):
            past = (b.date < pd.Timestamp(w)-EMBARGO).to_numpy()
            new = (b.monday == w).to_numpy()
            j = np.argmin(error[:, past][:, -CAP:].sum(1)) if past.sum() >= 200 else STRENGTHS.index(KAPPA)
            r1[new] = fixed[j, new]
            chosen.append(dict(book=book, season=year, week=w, strength=STRENGTHS[j]))
        trigger = {w: format_change(d, b, w) for w in b.monday.unique()}
        fired += [dict(book=book, season=year, week=w, fired=f) for w, f in trigger.items()]
        out['R1'][ix] = r1
        out['R2'][ix] = replay(b, decay)
        out['R3'][ix] = replay(b, lambda c, x, y, t: (np.ones(len(x)), 75 if trigger[pd.Timestamp(c)+EMBARGO] else KAPPA))
        out['R4'][ix] = replay(b, reset)
        x, y = b.G.to_numpy(float), b.move_actual.to_numpy(float)
        out['oracle'][ix] = replay(b, line_rule=line(x, y, np.ones(len(x)), 0))
    return out, pd.DataFrame(fired), pd.DataFrame(chosen)


def sums(b):
    """Weekly totals from which every regime feature is a ratio."""
    x, y, s, priced = b.V3, b.move_actual, b.sk.fillna(0), b.sk.notna()
    t = pd.DataFrame(dict(n=1., x=x, y=y, xx=x*x, xy=x*y, yy=y*y, half_open=b.open_total % 1 != 0, half_move=abs(y) == .5,
                          changed=y != 0, size=abs(y), big=abs(y) >= 3, equal=priced & (b.open_over == b.open_under),
                          priced=priced, s=s, ss=s*s)).astype(float)
    return t.groupby(b.monday).sum()


def features(t):
    """Regime features from totals; works on one row or on many bootstrap draws."""
    vx, vy = t.xx-t.x**2/t.n, t.yy-t.y**2/t.n
    cov = t.xy-t.x*t.y/t.n
    return {'slope on V3': cov/vx, 'correlation with V3': cov/np.sqrt(vx*vy), 'move SD': np.sqrt(vy/t.n),
            'mean absolute move': t['size']/t.n, 'moves of 3 or more': t.big/t.n, 'unchanged': 1-t.changed/t.n,
            'half-point openers': t.half_open/t.n, 'half-point share of changed lines': t.half_move/t.changed,
            'equal opening juice': t.equal/t.priced, 'SD of opening price skew': np.sqrt(t.ss/t.priced-(t.s/t.priced)**2)}


def drawn(t, seed, n=4000):
    w = np.random.default_rng(seed).multinomial(len(t), np.full(len(t), 1/len(t)), size=n)
    return features(pd.DataFrame(w@t.to_numpy(), columns=t.columns))


def regime_tables(d):
    """Features by season, their change, and how early embargoed data could have shown it."""
    level, change, timing, weekly = [], [], [], []
    keep = {}
    for i, ((book, year), b) in enumerate(d[d.source == 'explicit'].groupby(['book', 'season'])):
        t = sums(b)
        before = b.date < f'{year-1}-11-24'             # DraftKings 2026 starts on this date
        parts = {'season': t, 'first six weeks': t[:6], 'after week six': t[6:], 'before Nov 24': sums(b[before]), 'Nov 24 on': sums(b[~before])}
        for j, (name, q) in enumerate(parts.items()):
            if len(q):
                value, draws = features(q.sum()), drawn(q, 10*i+j)
                keep[book, year, name] = value, draws
                for f in value:
                    lo, hi = interval(np.asarray(draws[f])) if len(q) >= 6 else (np.nan, np.nan)
                    level.append(dict(book=book, season=year, part=name, feature=f, n=int(q.n.sum()), value=value[f], lo=lo, hi=hi))
        first = {}
        for k, w in enumerate(sorted(b.monday.unique()), 1):
            past = b[b.date < w-EMBARGO].tail(CAP)
            rec = dict(book=book, season=year, week=k, n=len(past), share_played_before=(b.date < w).mean())
            if len(past) >= 100:
                s, v = slope(past.V3.to_numpy(float), past.move_actual.to_numpy(float))
                rec.update(slope=s, lo=s-1.96*v**.5, hi=s+1.96*v**.5)
                rec['excludes_one'] = rec['lo'] > 1 or rec['hi'] < 1
                if rec['excludes_one'] and not first:
                    first = rec
            weekly.append(rec)
        timing.append(dict(book=book, season=year, first_week_slope_excludes_one=first.get('week', np.nan),
                           share_of_games_already_played=first.get('share_played_before', np.nan), slope_seen_then=first.get('slope', np.nan)))
    for book, a, b in (('DraftKings', 2024, 2026), ('ESPN BET', 2024, 2025)):
        for part in ('season', 'first six weeks', 'after week six', 'Nov 24 on'):
            (v0, d0), (v1, d1) = keep[book, a, part], keep[book, b, part]
            for f in v0:
                lo, hi = interval(np.asarray(d1[f])-np.asarray(d0[f]))
                change.append(dict(book=book, seasons=f'{b} minus {a}', part=part, feature=f, change=v1[f]-v0[f], lo=lo, hi=hi))
        for y in (a, b):
            (v0, d0), (v1, d1) = keep[book, y, 'first six weeks'], keep[book, y, 'after week six']
            for f in v0:
                lo, hi = interval(np.asarray(d1[f])-np.asarray(d0[f]))        # different weeks, separate seeds
                change.append(dict(book=book, seasons=str(y), part='later minus first six weeks', feature=f, change=v1[f]-v0[f], lo=lo, hi=hi))
    return pd.DataFrame(level), pd.DataFrame(change), pd.DataFrame(timing), pd.DataFrame(weekly)
