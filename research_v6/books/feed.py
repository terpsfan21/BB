"""December 2026 two-minute polls: blind loading, openers and per-game paths. Read-only on the private archive."""
from pathlib import Path
import numpy as np
import pandas as pd

RAW = Path('/home/user/bb-private-data/data/raw/propline')
DAYS = [f'2026-12-{d:02d}' for d in range(9, 25)]           # named one by one, never a wildcard
BLIND = pd.Timestamp('2026-12-24T12:22:00Z')
BOOKS = ['DraftKings', 'FanDuel', 'BetMGM', 'Pinnacle']
STEP, GAP = 120, 135                                        # seconds between polls, longest gap that is not a hole
SHORT = 105


def utc(x):
    return pd.to_datetime(x, utc=True, format='mixed')


def blind(q):
    """Drop late receipts and every game that ever showed a tip after the cutoff."""
    late = q.groupby('pl_event').commence_utc.transform('max') > BLIND
    q = q[(q.obs_ts_utc < BLIND) & ~late]
    if (q.obs_ts_utc >= BLIND).any() or (q.commence_utc > BLIND).any():
        raise ValueError('blinded data')
    return q


def load():
    """Pregame full-game totals and the poll clock, both cut at the blind moment."""
    files = [RAW/'quotes.csv']+[RAW/'daily'/f'{d}.csv.gz' for d in DAYS]
    q = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    q = q[q.market.eq('total')].copy()
    for c in ('obs_ts_utc', 'commence_utc', 'book_ts_utc'):
        q[c] = utc(q[c])
    q = blind(q)
    polls = utc(pd.Series((RAW/'quote_polls.txt').read_text().split()))
    polls = pd.DatetimeIndex(polls[polls < BLIND]).unique().sort_values()
    if not q.obs_ts_utc.isin(polls).all():
        raise ValueError('quotes outside the poll log')
    counts = dict(polls=len(polls), quotes_after_blind_filter=len(q), provider_events=q.pl_event.nunique())
    bad = ~q.point.between(90, 220) | (q[['price1', 'price2']].abs() < 100).any(axis=1)
    q = q[~bad & (q.obs_ts_utc < q.commence_utc)]
    counts['dropped_out_of_range_or_started'] = counts['quotes_after_blind_filter']-len(q)
    # One game may be relisted under a new event id. Teams and Eastern date identify it.
    pair = np.sort(q[['away', 'home']].astype(str).to_numpy(), axis=1)
    day = q.commence_utc.dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')
    q['game'] = pd.Series(pair[:, 0], q.index)+'|'+pd.Series(pair[:, 1], q.index)+'|'+day
    q = q.sort_values('obs_ts_utc').drop_duplicates(['game', 'book', 'obs_ts_utc'], keep='last')
    q['poll'] = polls.get_indexer(q.obs_ts_utc)
    q['age'] = (q.obs_ts_utc-q.book_ts_utc).dt.total_seconds()
    counts['games'] = q.game.nunique()
    return q, polls, counts


class Feed:
    """Dense poll-by-poll paths for every game and book, plus the openers."""

    def __init__(self, q, polls):
        self.sec = polls.as_unit('ns').asi8/1e9
        self.polls = polls
        n = len(polls)
        self.tip = q.groupby('game').commence_utc.max().dt.as_unit('ns').astype('int64')/1e9
        self.out = {b: outages(self.sec, q[q.book.eq(b)], self.tip) for b in BOOKS}
        self.path, rows = {}, []
        prev = np.r_[np.inf, np.diff(self.sec)]
        for (game, book), g in q.groupby(['game', 'book'], sort=False):
            i, end = g.poll.iloc[0], np.searchsorted(self.sec, self.tip[game])
            a = np.full((end-i, 4), np.nan)
            a[g.poll-i] = g[['point', 'price1', 'price2', 'age']]
            self.path[game, book] = (i, a)
            exact = i > 0 and SHORT <= prev[i] <= GAP and not self.out[book][i-1]
            rows.append((game, book, i, exact, self.tip[game], *a[0]))
        o = pd.DataFrame(rows, columns=['game', 'book', 'poll', 'exact', 'tip', 'open', 'over', 'under', 'age'])
        t = polls[o.poll]
        et = t.tz_convert('America/New_York')
        o['day'], o['hour'] = et.strftime('%Y-%m-%d'), et.hour
        o['lead_h'] = (o.tip-self.sec[o.poll])/3600
        p, u = implied(o.over), implied(o.under)
        o['skew'] = 100*(p/(p+u)-.5)
        z = [self.last(g, b) for g, b in zip(o.game, o.book)]
        o[['close', 'close_over', 'close_under']] = z
        self.openers = o
        self.n = n

    def last(self, game, book, window=300):
        """Last quote within five minutes before tip."""
        i, a = self.path[game, book]
        k = np.flatnonzero(np.isfinite(a[:, 0]))[-1]
        return a[k, :3] if self.tip[game]-self.sec[i+k] <= window else np.full(3, np.nan)

    def at(self, game, book, poll):
        """Quote shown in one poll, NaN when absent."""
        i, a = self.path.get((game, book), (0, np.empty((0, 4))))
        return a[poll-i, 0] if 0 <= poll-i < len(a) else np.nan


def implied(odds):
    a = np.abs(np.asarray(odds, float))
    return np.where(np.asarray(odds) > 0, 100, a)/(100+a)


def outages(sec, q, tip):
    """True where the book shows no totals although its last non-empty board had games still to tip."""
    end = np.full(len(sec), -np.inf)
    g = q.assign(tip=q.game.map(tip)).groupby('poll').tip.max()
    end[g.index] = g
    seen = end > -np.inf
    j = np.maximum.accumulate(np.where(seen, np.arange(len(sec)), -1))
    return ~seen & (j >= 0) & (end[j] > sec)


LOSS = {'number': [0], 'number and over price': [0, 1], 'number and under price': [0, 2], 'anything': [0, 1, 2]}


def follow(sec, a, lost, pull_is_loss=False, max_age=np.inf):
    """One path from its opener, with `lost` marking polls where the terms of interest are gone.

    Returns (km_step, km_lost, left, right) in two-minute steps. km: the poll of the first loss, or the last poll
    before a gap, missing quote or tip. left, right: last poll before the first loss that was seen, and the poll
    that first showed the loss (inf if never).
    """
    step = np.rint((sec-sec[0])/STEP).astype(int)
    seen = np.isfinite(a[:, 0]) & (a[:, 3] <= max_age)
    seen[0] = True
    lost = seen & lost
    first = np.flatnonzero(lost)
    left = np.flatnonzero(seen[:first[0]] if len(first) else seen)[-1]
    right = step[first[0]] if len(first) else np.inf
    gone = lost | (~seen if pull_is_loss else False)
    hole = np.r_[False, np.diff(sec) > GAP] | (~seen & ~gone)
    stop = np.flatnonzero(hole | gone)
    if not len(stop):
        return step[-1], 0, step[left], right
    k = stop[0]
    hit = bool(gone[k] and not hole[k])
    return (step[k] if hit else step[k-1]), int(hit), step[left], right
