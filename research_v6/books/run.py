"""Rebuild every table: python -m research_v6.books.run (about one minute, one core)."""
import time
from pathlib import Path
import pandas as pd
from . import history, order, speed, stats
from .feed import BLIND, Feed, load

PRIVATE = Path(__file__).resolve().parents[2]/'work6/books'


def main():
    start = time.time()
    stats.TESTS.clear()
    q, polls, counts = load()
    feed = Feed(q, polls)
    dk, life = speed.run(feed)
    order.run(feed, dk)
    history.run(dk)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    dk.join(life).to_parquet(PRIVATE/'draftkings_launches.parquet', index=False)

    t = pd.DataFrame(stats.TESTS)
    t = t.sort_values('test', key=lambda s: s.str[1:].astype(int))
    if len(t) != 23 or t.test.duplicated().any():
        raise ValueError('the plan has 23 tests')
    t['p_holm'] = stats.holm(t.p)
    t.to_csv(stats.RESULTS/'tests.csv', index=False, float_format='%.4g')

    # One variant is one row of a table after folding its time horizons together.
    n = {}
    for f in sorted(stats.RESULTS.glob('*.csv')):
        if f.stem in ('tests', 'data', 'variants', 'coverage'):
            continue
        r = pd.read_csv(f)
        keys = [c for c in r if r[c].dtype == object]
        n[f.stem] = len(r[keys].drop_duplicates())
    pd.DataFrame(dict(table=list(n), variants=list(n.values()))).to_csv(stats.RESULTS/'variants.csv', index=False)
    counts.update(first_poll=str(polls[0]), last_poll=str(polls[-1]), blind_cutoff=str(BLIND), last_quote_used=str(q.obs_ts_utc.max()), last_tip_used=str(q.commence_utc.max()),
                  draftkings_openers=int(feed.openers.book.eq('DraftKings').sum()), draftkings_launch_time_known=len(dk), launch_days=dk.day.nunique(), variants=sum(n.values()), planned_tests=len(t))
    pd.DataFrame(dict(item=list(counts), value=list(counts.values()))).to_csv(stats.RESULTS/'data.csv', index=False)
    print(t[['test', 'question', 'est', 'lo', 'hi', 'p', 'p_holm', 'blocks']].to_string(index=False))
    print(counts, f'{time.time()-start:.0f} s')


if __name__ == '__main__':
    main()
