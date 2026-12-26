"""The V4 that runs live, applied to the archived DraftKings seasons with the live code itself."""
import datetime as dt

import numpy as np

from research_v3.openers.data import raw
from research_v5.ops.v4_weekly import EMBARGO, fit, monday
from research_v5.study.data import load, replay


def panel():
    """DraftKings 2024 and 2026 with ESPN game ids, which the live rule uses to break ties, and the historical V4."""
    d = load()
    d = d[(d.book == 'DraftKings') & (d.source == 'explicit')].copy()
    x = raw().iloc[d.rowid].reset_index(drop=True)      # rowid is a position in this table
    for c in ('season', 'date', 'team1', 'team2'):
        assert (x[c].to_numpy() == d[c].to_numpy()).all()
    d['game_id'] = x.espn_id.astype('int64').astype(str).to_numpy()
    assert len(d) == 9012 and d.game_id.is_unique and d.game_id.str.len().eq(9).all()
    d['V3'] = d.G
    for _, ix in d.groupby('season').groups.items():
        d.loc[ix, 'V4'] = replay(d.loc[ix].reset_index(drop=True))[1]
    return d.reset_index(drop=True)


def weeks(b, start=None, order=None):
    """One coefficient set per game week, from fit() in research_v5/ops/v4_weekly.py. order: other tie-break keys than the game id."""
    keys = b.game_id if order is None else order
    rows = [dict(date=a.date(), game_id=k, team1=x, team2=y, v3=v, move=m)
            for a, k, x, y, v, m in zip(b.date, keys, b.team1, b.team2, b.V3, b.move_actual) if start is None or a >= start]
    return {w: fit(rows, w) for w in sorted({monday(a.date()) for a in b.date})}


def forecast(b, coefficients):
    """Weekly.score() of research_v5/ops/engine.py, one game at a time."""
    out = []
    for a, x, y, v in zip(b.date, b.team1, b.team2, b.V3):
        w = monday(a.date())
        c = coefficients[w]
        assert not c['trained_through'] or dt.date.fromisoformat(c['trained_through']) < w - dt.timedelta(days=EMBARGO)
        out.append(c['intercept'] + (1 + c['slope'])*v + c['teams'].get(x, 0.) + c['teams'].get(y, 0.))
    return np.array(out)


def replay_live(b, **k):
    return forecast(b, weeks(b, **k))
