"""The live weekly rule must equal the historical V4 code on the same records."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from research_v5.ops import v4_weekly as W


def table(n=1500, seed=3):
    g = np.random.default_rng(seed)
    days = pd.date_range("2025-11-03", periods=100)
    teams = [f"T{i}" for i in range(60)]
    rows = []
    for i, d in enumerate(sorted(g.choice(days, n))):
        a, b = g.choice(teams, 2, replace=False)
        v = g.normal(0, 1.5)
        rows.append(dict(rowid=i, date=pd.Timestamp(d), team1=a, team2=b, G=v, move_actual=round(2 * (0.7 * v + g.normal(0, 2))) / 2))
    return pd.DataFrame(rows)


@pytest.mark.parametrize("n,cap", [(1050, 1100), (99, 40)])
def test_equals_the_historical_implementation(n, cap, monkeypatch):
    """Below the cap, and at the cap with one game a day. When the cap splits a day the old code picked by an unstable sort;
    the live rule is fixed as the highest game ids."""
    from research_v4.team_check import replay
    monkeypatch.setattr(W, "CAP", cap)
    b = table(n)
    if n < 100:
        b["date"] = pd.date_range("2025-11-03", periods=n)
    weekly, team, _, _ = replay(b, cap=cap)
    records = [dict(date=r.date.date(), game_id=f"{r.rowid:06d}", team1=r.team1, team2=r.team2, v3=r.G, move=r.move_actual) for r in b.itertuples()]
    monday = b.date - pd.to_timedelta(b.date.dt.weekday, unit="d")
    worst = 0
    for w in sorted(monday.unique())[::3]:
        c = W.fit(records, pd.Timestamp(w).date())
        for i in np.flatnonzero(monday == w):
            r = b.iloc[i]
            mine = c["intercept"] + (1 + c["slope"]) * r.G + c["teams"].get(r.team1, 0) + c["teams"].get(r.team2, 0)
            worst = max(worst, abs(mine - team[i]))
    assert worst < 1e-10


def test_embargo_and_cap():
    week = dt.date(2027, 1, 4)
    rows = [dict(date=week - dt.timedelta(days=d), game_id=str(d), team1="A", team2="B", v3=1., move=2.) for d in range(1, 30)]
    c = W.fit(rows, week)
    assert c["trained_through"] == "2026-12-27" and c["n"] == 22           # strictly before December 28
    poisoned = [dict(r, move=1e6) if r["date"] >= dt.date(2026, 12, 28) else r for r in rows]
    assert W.fit(poisoned, week) == c
    many = [dict(date=dt.date(2026, 11, 5), game_id=f"{i:05d}", team1="A", team2="B", v3=0., move=1.) for i in range(2000)]
    assert W.fit(many, week)["n"] == W.CAP


def test_no_records_means_no_correction():
    c = W.fit([], dt.date(2027, 1, 4))
    assert c["intercept"] == 0 and c["slope"] == 0 and c["n"] == 0


if __name__ == "__main__":
    pytest.main([__file__])
