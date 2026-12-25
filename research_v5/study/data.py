"""Load the V4 panel and attach honest V3 (column G) and V4 (team) forecasts to every season."""
from pathlib import Path
import numpy as np
import pandas as pd
from research_v4.team_check import replay

SRC = Path('work4')
OUT = Path('work5')
RESULTS = Path('research_v5/study/results')
FIRST_PRIOR = 2018          # first mixed-source season used as tuning history
EMBARGO = pd.Timedelta(days=7)
KEEP = ['season', 'book', 'source', 'rowid', 'date', 'monday', 'team1', 'team2', 'month', 'open_total',
        'close_total', 'open_over', 'open_under', 'over_odds', 'under_odds', 'total', 'move_actual', 'sk',
        'p_two', 'G']


def load():
    d = pd.read_parquet(SRC/'candidates.parquet').rename(columns={'skew': 'sk'})
    d = d[d.G.notna() & (d.season >= FIRST_PRIOR)].copy()
    d['monday'] = d.date-pd.to_timedelta(d.date.dt.weekday, unit='D')
    assert np.allclose(d.move_actual, d.close_total-d.open_total)
    assert not d.duplicated(['season', 'book', 'rowid']).any()
    return d[KEEP].sort_values(['season', 'book', 'date', 'rowid']).reset_index(drop=True)


def attach_v4(d):
    """V4 weekly recalibration plus team residuals, replayed inside each book-season."""
    d = d.copy()
    d['V3'] = d.G
    d['V4'] = np.nan
    for _, ix in d.groupby(['book', 'season']).groups.items():
        d.loc[ix, 'V4'] = replay(d.loc[ix].reset_index(drop=True))[1]
    return d


def check_v4(d):
    """The replay must equal the stored V4 forecast on every explicit row."""
    r = pd.read_parquet(SRC/'regime.parquet')[['book', 'season', 'rowid', 'team']]
    e = d[d.source == 'explicit']
    m = e.merge(r, on=['book', 'season', 'rowid'], validate='1:1')
    assert len(m) == len(r) == len(e) == 20131
    gap = float((m.V4-m.team).abs().max())
    assert gap < 1e-11
    return gap


def publish(t, name, counts=('n',), keep=()):
    """Write an aggregate table. Cells resting on one to four games are blanked: they would describe single games."""
    t = t.copy()
    small = np.zeros(len(t), bool)
    for c in counts:
        small |= t[c].between(1, 4).to_numpy()
    cols = [c for c in t.columns if t[c].dtype.kind == 'f' and c not in keep]
    t.loc[small, cols] = np.nan
    t.to_csv(RESULTS/f'{name}.csv', index=False, float_format='%.6g')
    return t
