"""Question 1: how long DraftKings' opening terms last and how fast the eventual move arrives."""
import numpy as np
import pandas as pd
from .feed import BOOKS, GAP, LOSS, STEP, follow
from .stats import DRAWS, SEED, blocks, mean, save, test

MINUTES = [2, 4, 10, 30, 60, 120, 240]
STEPS = [m*60//STEP for m in MINUTES]
LAST = STEPS[-1]
MAIN = 60


def lifetimes(feed, o, terms='number', side=None, **kw):
    """Time to the first change of `terms`, or to the first move of the number toward `side` when that is given."""
    r = []
    for j, (g, b, i) in enumerate(zip(o.game, o.book, o.poll)):
        _, a = feed.path[g, b]
        lost = (a[:, LOSS[terms]] != a[0, LOSS[terms]]).any(axis=1) if side is None else side[j]*(a[:, 0]-a[0, 0]) > 0
        r.append(follow(feed.sec[i:i+len(a)], a, lost, **kw))
    return pd.DataFrame(r, columns=['step', 'lost', 'left', 'right'], index=o.index)


def tally(z):
    """Per-game at-risk and loss indicators for steps 1..LAST."""
    s = np.arange(1, LAST+1)
    # A game censored at step k was still seen at k, so it is at risk through k.
    risk = z.step.to_numpy()[:, None] >= s
    return risk, risk & (z.step.to_numpy()[:, None] == s) & z.lost.to_numpy(bool)[:, None]


def km(s, k):
    """Survival after k steps from summed at-risk and loss columns."""
    n, d = s[..., :LAST], s[..., LAST:2*LAST]
    return np.prod(1-np.divide(d, n, out=np.zeros_like(d), where=n > 0)[..., :k], axis=-1)


def curve(day, z, **label):
    risk, loss = tally(z)
    rows = []
    for m, k in zip(MINUTES, STEPS):
        r = blocks(day, [risk, loss], lambda s: km(s, k))
        rows.append(dict(**label, minutes=m, games=len(z), at_risk=int(risk[:, k-1].sum()), survive=r['est'], lo=r['lo'], hi=r['hi'], days=r['blocks']))
    return rows


def turnbull(left, right, weight, iters=400):
    """Interval-censored survival at STEPS. weight is draws x games."""
    s = np.arange(1, LAST+2)                                # the last cell holds everything after LAST
    left = np.minimum(left, LAST)
    right = np.clip(right, left+1, LAST+1)
    A = ((s > left[:, None]) & (s <= right[:, None])).astype(float)
    p = np.full((len(weight), LAST+1), 1/(LAST+1))
    for _ in range(iters):
        p *= (weight/np.maximum(p@A.T, 1e-300))@A/weight.sum(1, keepdims=True)
    return 1-np.cumsum(p, axis=1)[:, np.array(STEPS)-1]


def interval_censored(day, z, draws=300, **label):
    code, days = pd.factorize(day)
    w = np.random.default_rng(SEED).multinomial(len(days), np.full(len(days), 1/len(days)), size=draws)
    s = turnbull(z.left.to_numpy(float), z.right.to_numpy(float), np.vstack([np.ones(len(z)), w[:, code]]))
    lo, hi = np.quantile(s[1:], [.025, .975], axis=0)
    return [dict(**label, minutes=m, games=len(z), at_risk=len(z), survive=s[0, i], lo=lo[i], hi=hi[i], days=len(days)) for i, m in enumerate(MINUTES)]


def compare(day, z, a, b, name, question):
    """Survival difference at MAIN minutes between two groups of games, days resampled together."""
    k = STEPS[MINUTES.index(MAIN)]
    risk, loss = tally(z)
    a, b = np.asarray(a)[:, None], np.asarray(b)[:, None]
    r = blocks(day, [risk & a, loss & a, risk & b, loss & b], lambda s: km(s[..., :2*LAST], k)-km(s[..., 2*LAST:], k), 0.)
    return test(name, question, r, 'survival at 60 min')


def strata(feed, dk):
    """Launch hour, juice, peers already open and the size of the disagreement with them."""
    peers = np.array([[feed.at(g, b, i) for b in BOOKS[1:]] for g, i in zip(dk.game, dk.poll)])
    prior = np.array([[feed.at(g, b, i-1) for b in BOOKS[1:]] for g, i in zip(dk.game, dk.poll)])
    dk = dk.copy()
    dk['peers'] = np.isfinite(peers).sum(1)
    dk['peers_before'] = np.isfinite(prior).sum(1)
    with np.errstate(all='ignore'):
        mid = np.array([np.nanmedian(r) if np.isfinite(r).any() else np.nan for r in peers])
    dk['gap'] = mid-dk.open
    dk['block'] = pd.cut(dk.hour, [-1, 5, 11, 17, 23], labels=['00-06', '06-12', '12-18', '18-24']).astype(str)
    dk['juice'] = np.select([dk['skew'].abs() < 1e-9, dk['skew'].abs() <= .8], ['equal', 'up to 0.8'], 'over 0.8')
    dk['peer'] = np.where(dk.peers > 0, 'another book open', 'no other book open')
    dk['size'] = np.select([dk.gap.isna(), dk.gap.abs() <= .5, dk.gap.abs() < 1.5], ['no peer', '0-0.5', '1'], '1.5+')
    return dk


def moves(feed, dk):
    """Share of the open-to-close move done by h, only on games polled between h and h + 135 s."""
    d = dk[dk.close.notna()].reset_index(drop=True)
    move, rows = (d.close-d.open).to_numpy(), []
    for m in MINUTES+[480, 720, 1200]:
        now, stale = np.full(len(d), np.nan), np.full(len(d), np.nan)
        for j, (g, i, t) in enumerate(zip(d.game, d.poll, d.tip)):
            at = feed.sec[i]+60*m
            k = np.searchsorted(feed.sec, at-1)
            if at >= t:
                continue
            if k < feed.n and feed.sec[k]-at <= GAP and feed.sec[k] < t:
                now[j] = feed.at(g, 'DraftKings', k)
            _, a = feed.path[g, 'DraftKings']               # what carrying the last quote forward would say
            c = a[:np.searchsorted(feed.sec, at, side='right')-i, 0]
            stale[j] = c[np.isfinite(c)][-1]
        for how, x in [('observed at h', now), ('last quote carried over gaps', stale)]:
            ok = np.isfinite(x)
            y, f, day = x[ok]-d.open[ok], move[ok], d.day[ok]
            r = mean(day, np.sign(f)*y, by=np.abs(f))
            rows.append(dict(method=how, minutes=m, n=int(ok.sum()), share_changed=(y != 0).mean(), mean_abs_change=y.abs().mean(),
                             final_mean_abs=np.abs(f).mean(), share_of_move_done=r['est'], lo=r['lo'], hi=r['hi'], days=r['blocks']))
    save('moves', rows)


def retention(feed, dk):
    """The registered rule: terms unchanged at the first poll at least 120 s later, no gap over 135 s."""
    rows = []
    for terms, cols in LOSS.items():
        ok, known = [], []
        for g, i in zip(dk.game, dk.poll):
            _, a = feed.path[g, 'DraftKings']
            k = np.searchsorted(feed.sec, feed.sec[i]+120)-i
            clean = k < len(a) and np.diff(feed.sec[i:i+k+1]).max() <= GAP
            known.append(clean)
            ok.append(clean and bool((a[1:k+1][:, cols] == a[0, cols]).all()))
        r = mean(dk.day[known], np.array(ok, float)[known])
        rows.append(dict(terms=terms, launches=len(dk), n=sum(known), retained=r['est'], lo=r['lo'], hi=r['hi'], days=r['blocks']))
    save('retention', rows)


def first_changes(feed, dk):
    """Which way the first change of the number goes (gaps included): toward the juice, the peers and the final number."""
    d = []
    for g, i, o in zip(dk.game, dk.poll, dk.open):
        x = feed.path[g, 'DraftKings'][1][:, 0]
        k = np.flatnonzero(np.isfinite(x) & (x != o))
        d.append(np.sign(x[k[0]]-o) if len(k) else 0.)
    d, rows = np.array(d), []
    for name, x in [('side made dearer by the opening juice', dk['skew']), ('number of the books already open', dk.gap), ('final number', dk.close-dk.open)]:
        ok = (d != 0) & x.abs().gt(1e-9).to_numpy()
        r = mean(dk.day[ok], d[ok] == np.sign(x[ok]))
        rows.append(dict(first_change_toward=name, n=int(ok.sum()), share=r['est'], lo=r['lo'], hi=r['hi'], days=r['blocks']))
    save('first_change', rows)


def coverage(feed):
    """Polls and DraftKings openers by Eastern hour. Openers behind a gap have no launch time."""
    o = feed.openers[feed.openers.book.eq('DraftKings')]
    h = feed.polls.tz_convert('America/New_York').hour
    days = (feed.polls[-1]-feed.polls[0]).total_seconds()/86400
    save('coverage', [dict(hour_eastern=k, polls=int((h == k).sum()), share_of_slots=(h == k).sum()/(30*days), dk_openers=int(o.hour.eq(k).sum()),
                           launch_time_known=int((o.hour.eq(k) & o.exact).sum())) for k in range(24)], ())


def run(feed):
    coverage(feed)
    o = feed.openers[feed.openers.exact]
    dk = strata(feed, o[o.book.eq('DraftKings')])
    rows, main = [], None
    for terms in LOSS:
        z = lifetimes(feed, dk, terms)
        main = z if terms == 'number' else main
        rows += curve(dk.day, z, book='DraftKings', terms=terms, method='Kaplan-Meier')
        rows += interval_censored(dk.day, z, book='DraftKings', terms=terms, method='Turnbull')
    rows += curve(dk.day, lifetimes(feed, dk, pull_is_loss=True), book='DraftKings', terms='number', method='KM, missing quote is a loss')
    rows += curve(dk.day, lifetimes(feed, dk, max_age=180), book='DraftKings', terms='number', method='KM, provider time under 180 s')
    for b in BOOKS[1:]:
        p = o[o.book.eq(b)]
        rows += curve(p.day, lifetimes(feed, p), book=b, terms='number', method='Kaplan-Meier')
    side = np.sign(dk.close-dk.open).to_numpy()
    up = dk[np.nan_to_num(side) != 0]
    rows += curve(up.day, lifetimes(feed, up, side=side[np.nan_to_num(side) != 0]), book='DraftKings', terms='no move yet toward the final number (hindsight)', method='Kaplan-Meier')
    save('survival', rows, ('games', 'at_risk'))

    rows = []
    for by in ('block', 'hour', 'juice', 'peer', 'size'):
        for level, ix in dk.groupby(by).groups.items():
            rows += curve(dk.day[ix], main.loc[ix], stratum=by, level=str(level))
    save('strata', rows, ('games', 'at_risk'))
    two = dk.block.value_counts().index[:2]
    compare(dk.day, main, dk.block.eq(two[0]), dk.block.eq(two[1]), 'T1', f'Launch {two[0]} against {two[1]} Eastern')
    compare(dk.day, main, dk.juice.eq('over 0.8'), dk.juice.eq('equal'), 'T2', 'Uneven against equal opening juice')
    compare(dk.day, main, dk.peers.gt(0), dk.peers.eq(0), 'T3', 'Another book open against none')
    compare(dk.day, main, dk['size'].eq('1.5+'), dk['size'].eq('0-0.5'), 'T4', 'Gap to peers 1.5+ against 0-0.5')
    first_changes(feed, dk)
    moves(feed, dk)
    retention(feed, dk)
    return dk, main
