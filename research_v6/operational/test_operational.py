"""The replay is the live rule, uses no later game, and reproduces the published numbers."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from research_v5.ops.engine import Weekly
from research_v5.ops.journal import Journal
from research_v6.operational import rule, run

pytestmark = pytest.mark.skipif(not Path("work4/candidates.parquet").exists(), reason="needs the private archive")


@pytest.fixture(scope="module")
def d():
    d = rule.panel()
    return d.assign(old=d.V4)


@pytest.fixture(scope="module")
def b(d):
    return d[d.season == 2026].reset_index(drop=True)


def test_the_archive_is_the_published_one(d):
    e = (d.old - d.move_actual).abs().groupby(d.season).mean()
    assert e.round(3).to_dict() == {2024: 1.697, 2026: 1.637}


def test_forty_two_decisions_change(d):
    new = pd.concat([pd.Series(rule.replay_live(x), x.index) for _, x in d.groupby("season")])
    c = run.signal(new) != run.signal(d.old)
    assert c.sum() == 42 and d[c].groupby("season").size().to_dict() == {2024: 30, 2026: 12}
    assert (np.sign(new[c]) == np.sign(d.old[c])).all()


def test_the_running_engine_gives_the_same_forecast(b, tmp_path):
    import json
    w = rule.weeks(b)
    for k, c in w.items():
        (tmp_path / f"{k}.json").write_text(json.dumps(c))
    live = Weekly(tmp_path, Journal(tmp_path / "journal"))
    live.refresh()
    p = rule.forecast(b, w)
    for i in range(0, len(b), 97):
        x = b.iloc[i]
        assert live.score(x.date.date(), x.team1, x.team2, x.V3, "2099-01-01T00:00:00Z")[0] == p[i]


def test_later_games_do_not_change_earlier_forecasts(b):
    cut = pd.Timestamp("2026-01-12")
    z = b.copy()
    late = z.date >= cut - pd.Timedelta(days=7)
    z.loc[late, "move_actual"] = np.random.default_rng(1).normal(0, 20, late.sum())
    now = (b.date < cut + pd.Timedelta(days=7)).to_numpy()
    a, c = rule.replay_live(b), rule.replay_live(z)
    assert np.array_equal(a[now], c[now]) and not np.allclose(a[~now], c[~now])


def test_the_threshold_uses_the_past_only(b):
    f = run.Frame(b)
    t = run.past_threshold(f)
    g = run.Frame(b)
    late = (g.d.date >= pd.Timestamp("2026-01-05")).to_numpy()
    g.d.loc[late, "V4"] = 50.
    now = (g.d.date < pd.Timestamp("2026-01-19")).to_numpy() & (g.d.monday < pd.Timestamp("2026-01-12")).to_numpy()
    assert np.array_equal(t[now], run.past_threshold(g)[now], equal_nan=True) and np.isfinite(t[now]).any()


def test_equal_counts(b):
    f = run.Frame(b)
    a, s = run.agree(f) != 0, run.same_week_count(f, f.d.V4.to_numpy()) != 0
    assert (pd.Series(a).groupby(f.d.monday.to_numpy()).sum() == pd.Series(s).groupby(f.d.monday.to_numpy()).sum()).all()
