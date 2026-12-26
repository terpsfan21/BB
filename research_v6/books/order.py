"""Question 2: which book posts first, who moves toward whom, and what an undated peer opener leaks."""
from itertools import permutations
import numpy as np
import pandas as pd
from .feed import BOOKS
from .stats import mean, save, slope, test

PEERS = BOOKS[1:]


def relation(feed, first, a, b):
    """Order of two books in one game: 'before', 'after', 'same poll', 'unknown' or 'never' (b not seen)."""
    x, y = first.get(a), first.get(b)
    if x is None or y is None:
        return 'never'
    if x[0] == y[0]:
        return 'same poll' if x[1] and y[1] else 'unknown'
    early, late, book = (x, y, b) if x[0] < y[0] else (y, x, a)
    if early[0] == 0 or feed.out[book][early[0]]:           # already listed at the first poll, or the later book was out
        return 'unknown'
    return 'before' if x[0] < y[0] else 'after'


def order(feed):
    o = feed.openers
    first = {g: dict(zip(q.book, zip(q.poll, q.exact))) for g, q in o.groupby('game')}
    day = o.sort_values('poll').drop_duplicates('game').set_index('game').day
    rows, share = [], []
    for g, f in first.items():
        i = min(p for p, _ in f.values())
        lead = [b for b in BOOKS if b in f and f[b][0] == i]
        if i == 0 or (len(lead) > 1 and not all(f[b][1] for b in lead)):
            continue                                        # first poll of the archive, or several books behind one gap
        share.append(dict(day=day[g], **{b: (b in lead)/len(lead) for b in BOOKS}))
    s = pd.DataFrame(share)
    r = {b: mean(s.day, s[b]) for b in BOOKS}
    save('first_book', [dict(book=b, n=len(s), first_share=v['est'], lo=v['lo'], hi=v['hi'], days=v['blocks']) for b, v in r.items()])
    for a, b in permutations(BOOKS, 2):
        r = pd.Series({g: relation(feed, f, a, b) for g, f in first.items()})
        sec = [(feed.sec[f[b][0]]-feed.sec[f[a][0]])/3600 for g, f in first.items() if r[g] == 'before' and f[a][1] and f[b][1]]
        c = r.value_counts().reindex(['before', 'same poll', 'after', 'unknown', 'never'], fill_value=0)
        dated = r.isin(['before', 'same poll', 'after'])
        m = mean(day[r[dated].index], r[dated].eq('before'))
        rows.append(dict(book=a, other=b, n=int(dated.sum()), **c.rename(lambda k: k.replace(' ', '_')).to_dict(), share_before=m['est'], lo=m['lo'], hi=m['hi'],
                         days=m['blocks'], dated_leads=len(sec), lead_h_p25=np.quantile(sec, .25), lead_h_median=np.median(sec), lead_h_p75=np.quantile(sec, .75)))
    save('order', rows, ('n', 'dated_leads'))


def available(feed, dk):
    """What another book already showed when DraftKings opened: in the same poll, and in the poll before."""
    rows = []
    for b in PEERS+['any']:
        now = [any(np.isfinite(feed.at(g, x, i)) for x in (PEERS if b == 'any' else [b])) for g, i in zip(dk.game, dk.poll)]
        old = [any(np.isfinite(feed.at(g, x, i-1)) for x in (PEERS if b == 'any' else [b])) for g, i in zip(dk.game, dk.poll)]
        r, s = mean(dk.day, np.array(now, float)), mean(dk.day, np.array(old, float))
        rows.append(dict(book=b, n=len(dk), shown_in_same_poll=r['est'], lo=r['lo'], hi=r['hi'], shown_in_poll_before=s['est'], before_lo=s['lo'], before_hi=s['hi'], days=r['blocks']))
    save('available', rows)


def pairs(feed):
    """One row per game and ordered pair where the later book's launch is exact and the earlier opener is exact too."""
    o = feed.openers
    info = {(r.game, r.book): r for r in o.itertuples()}
    rows = []
    for (g, b), r in info.items():
        for a in BOOKS:
            e = info.get((g, a))
            if a == b or e is None or not (r.exact and e.exact) or e.poll >= r.poll:
                continue
            cur = feed.at(g, a, r.poll)
            if np.isfinite(cur):
                rows.append(dict(game=g, day=r.day, early=a, late=b, early_open=e.open, early_now=cur, late_open=r.open, early_close=e.close, late_close=r.close))
    return pd.DataFrame(rows)


def follow_leader(feed, dk, p):
    """Do DraftKings and the later book move toward the number that was there first?"""
    rows = []

    def line(name, d, x, y, planned=None, unit='points per point'):
        ok = np.isfinite(x) & np.isfinite(y)
        r = slope(d.day[ok], x[ok], y[ok])
        z = ok & (x != 0) & (y != 0)
        s = mean(d.day[z], np.sign(x[z]) == np.sign(y[z]))
        rows.append(dict(measure=name, n=int(ok.sum()), slope=r['est'], lo=r['lo'], hi=r['hi'], p=r['p'], correlation=x[ok].corr(y[ok]),
                         moved_and_differed=int(z.sum()), same_direction=s['est'], dir_lo=s['lo'], dir_hi=s['hi'], days=r['blocks']))
        if planned:
            test(planned, name, r, unit)
    y = dk.close-dk.open
    before = dk.peers_before > 0
    line('DraftKings move to close on gap to peers open before it', dk[before], dk.gap[before], y[before], 'T5')
    line('DraftKings move to close on gap to peers shown in the same poll or before', dk, dk.gap, y)
    for a in PEERS:
        q = p[p.early.eq(a) & p.late.eq('DraftKings')].reset_index(drop=True)
        line(f'DraftKings move to close on gap to {a}, which opened first', q, q.early_now-q.late_open, q.late_close-q.late_open)
        q = p[p.early.eq('DraftKings') & p.late.eq(a)].reset_index(drop=True)
        line(f'{a} move to close on gap to DraftKings, which opened first', q, q.early_now-q.late_open, q.late_close-q.late_open)
    q = p[p.late.eq('DraftKings')].reset_index(drop=True)
    line('Earlier book move to close on gap to a later DraftKings opener', q, q.late_open-q.early_now, q.early_close-q.early_now)
    save('toward', rows, ('n', 'moved_and_differed'))

    rows = []
    for name, q in [('all later openers', p)]+[(f'DraftKings after {a}', p[p.late.eq('DraftKings') & p.early.eq(a)]) for a in PEERS] + \
                   [(f'{a} after DraftKings', p[p.late.eq(a) & p.early.eq('DraftKings')]) for a in PEERS]:
        q = q[q.early_now.ne(q.early_open)]
        d_open, d_now = (q.late_open-q.early_open).abs(), (q.late_open-q.early_now).abs()
        r = mean(q.day, d_open-d_now, 0.)
        rows.append(dict(pair=name, n=len(q), distance_to_opening=d_open.mean(), distance_to_current=d_now.mean(), difference=r['est'], lo=r['lo'], hi=r['hi'], p=r['p'],
                         nearer_current=(d_now < d_open).mean(), tied=(d_now == d_open).mean(), exactly_current=(d_now == 0).mean(), days=r['blocks']))
        if name == 'all later openers':
            test('T6', 'Later opener nearer the earlier book\'s current than opening number', r, 'points')
    save('nearer', rows)


def leak(feed, dk):
    """How much an undated peer opener overstates what could have been known at the DraftKings opener."""
    o = feed.openers
    info = {(r.game, r.book): r for r in o.itertuples()}
    rows, per = [], []
    for r in dk.itertuples():
        for a in PEERS:
            e = info.get((r.game, a))
            if e is not None and np.isfinite(r.close) and abs(e.open-r.open) <= 8:      # wider is a listing error, as in research_v3.store
                now = feed.at(r.game, 'DraftKings', e.poll) if e.poll > r.poll else r.open
                per.append(dict(game=r.game, day=r.day, peer=a, later=e.poll > r.poll, x=e.open-r.open, full=r.close-r.open, x_now=e.open-now, before=now-r.open, after=r.close-now))
    z = pd.DataFrame(per)
    med = z.groupby('game').agg(day=('day', 'first'), x=('x', 'median'), full=('full', 'first'), any_open=('later', lambda s: (~s).any()))
    clean = z[~z.later].groupby('game').agg(day=('day', 'first'), x=('x', 'median'), full=('full', 'first'))
    late = z[z.later].dropna()
    live = dk[dk.peers.gt(0) & dk.close.notna()].assign(full=dk.close-dk.open)

    def line(name, d, x, y):
        r = slope(d.day, d[x], d[y])
        rows.append(dict(measure=name, n=len(d), slope=r['est'], lo=r['lo'], hi=r['hi'], correlation=d[x].corr(d[y]), gap_sd=d[x].std(), days=r['blocks']))
    line('all peer openers whatever their clock (what an undated archive sees)', med, 'x', 'full')
    line('peers open by the DraftKings opener, their opening number', clean, 'x', 'full')
    line('peers open by the DraftKings opener, their number at that moment (what a live user sees)', live, 'gap', 'full')
    line('games where no peer was open yet (archive value is all from later)', med[~med.any_open], 'x', 'full')
    line('later peer openers: full DraftKings move', late, 'x', 'full')
    line('later peer openers: part of the move already done when the peer opened', late, 'x', 'before')
    line('later peer openers: move left, on the gap to the DraftKings number at that moment', late, 'x_now', 'after')
    for a in PEERS:
        line(f'{a} opener whatever its clock', z[z.peer.eq(a)], 'x', 'full')
    save('leak', rows)


def run(feed, dk):
    order(feed)
    available(feed, dk)
    follow_leader(feed, dk, pairs(feed))
    leak(feed, dk)
