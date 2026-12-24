"""Synthetic identity regression tests."""
import pandas as pd
import pytest

from .match import alias_table, match, supplement


def fixture():
    g = pd.DataFrame([dict(season=2018, date=pd.Timestamp("2017-11-17"), team1="East Tennessee St.",
                           team2="Kentucky", neutral=0, muid="fixture")])
    ids = alias_table().query("season == 2018").set_index("team")
    e = pd.DataFrame([dict(season=2018, date=g.date[0], game_id=13,
                           tip_utc=pd.Timestamp("2017-11-18T00:00Z"),
                           home_id=ids.loc["Kentucky", "cbbd_team_id"], home="Kentucky",
                           away_id=ids.loc["East Tennessee St.", "cbbd_team_id"],
                           away="East Tennessee State", espn_id="123456789", source_check="confirmed")])
    return g, e


def test_no_score_or_market_input():
    g, e = fixture()
    a, _ = match(g, e)
    b, _ = match(g.assign(t1_pts=0, t2_pts=0, close_total=0, espn_id=1), e.assign(homeScore=99))
    pd.testing.assert_frame_equal(a, b)
    assert a.status.iloc[0] == "exact"


def test_duplicate_and_wrong_id():
    g, e = fixture()
    dup = pd.concat([e, e.assign(game_id=19)], ignore_index=True)
    assert match(g, dup)[0].status.iloc[0] == "ambiguous"
    assert match(g, e.assign(home_id=9999))[0].game_id.isna().all()


def test_early_and_midnight():
    g, e = fixture()
    next_day = e.assign(date=g.date[0] + pd.Timedelta(days=1))
    assert match(g, next_day.assign(tip_utc=pd.Timestamp("2017-11-18T06:00Z")))[0].status.iloc[0] == "midnight_review"
    assert match(g, next_day.assign(tip_utc=pd.Timestamp("2017-11-18T15:00Z")))[0].game_id.isna().all()


def test_schedule_supplement_does_not_override():
    g, e = fixture()
    with pytest.raises(ValueError):
        supplement(match(g, e)[0])
    d, _ = match(g, e.assign(home_id=9999))
    assert supplement(d.assign(verified_identity=False)).espn_id.iloc[0] == "400987177"

