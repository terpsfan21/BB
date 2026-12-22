"""Capture of real results from ESPN and grading without the hub."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import actual_results as A  # noqa: E402

GAME = dict(gid="G", espn_id="9", game_date="2026-12-22", away="Butler", home="Georgia Tech", tip_utc="2026-12-22T23:00:00Z")
IDS = {"Butler": "2086", "Georgia Tech": "59"}


def game(**x):
    return pd.DataFrame([{**GAME, **x}]).itertuples().__next__()


def event(home="59", away="2086", hs="68", as_="76", name="STATUS_FINAL", done=True):
    return {"id": "9", "date": "2026-12-22T23:00Z", "competitions": [{"status": {"period": 2, "type": {"name": name, "completed": done}},
            "competitors": [{"homeAway": "home", "team": {"id": home}, "score": hs}, {"homeAway": "away", "team": {"id": away}, "score": as_}]}]}


def odds(home=-7.5, hp="-112", ap="-108"):
    one = lambda pt, pr: {"pointSpread": {"american": f"{pt:+g}"}, "spread": {"american": pr}}
    side = lambda pt, pr, d: {"spreadOdds": float(pr), "open": one(pt + d, "-110"), "current": one(pt, pr), "close": one(pt, pr)}
    return {"provider": {"name": "DraftKings"}, "spread": home, "homeTeamOdds": side(home, hp, -1), "awayTeamOdds": side(-home, ap, 1)}


def test_final_score_in_either_orientation():
    assert [A.final_row(event(), game(), IDS, "t")[k] for k in ("away_pts", "home_pts")] == [76, 68]
    swapped = event(home="2086", away="59", hs="76", as_="68")                                          # neutral site, ESPN lists Butler at home
    assert [A.final_row(swapped, game(), IDS, "t")[k] for k in ("away_pts", "home_pts")] == [76, 68]
    only_one_known = {"Butler": "2086"}
    assert [A.final_row(swapped, game(), only_one_known, "t")[k] for k in ("away_pts", "home_pts")] == [76, 68]
    assert A.final_row(event(), game(), {}, "t") is None                                                # neither team known: never guessed


def test_unfinished_postponed_and_cancelled():
    assert A.final_row(event(done=False, name="STATUS_IN_PROGRESS"), game(), IDS, "t") is None
    assert A.final_row(event(name="STATUS_POSTPONED"), game(), IDS, "t") is None
    assert A.final_row(event(hs="0", as_="0"), game(), IDS, "t") is None
    r = A.final_row(event(name="STATUS_CANCELED"), game(), IDS, "t")
    assert r["status"] == "STATUS_CANCELED" and r["home_pts"] is None


def test_spread_is_turned_to_the_schedule():
    r = A.spread_row(odds(), game(), False, True, "t")
    assert (r["home_point"], r["home_price"], r["away_point"], r["away_price"], r["feed_spread"], r["open_home_point"]) == (-7.5, -112, 7.5, -108, -7.5, -8.5)
    r = A.spread_row(odds(), game(), True, True, "t")
    assert (r["home_point"], r["home_price"], r["away_point"], r["away_price"], r["feed_spread"]) == (7.5, -108, -7.5, -112, 7.5)


def test_a_revised_score_is_added_and_the_old_row_kept(tmp_path):
    p = tmp_path / "f.csv"
    row = A.final_row(event(), game(), IDS, "t1")
    assert A.add(p, [row], A.FINAL_COLS, ["espn_id"]) == 1 and A.add(p, [{**row, "obs_ts_utc": "t2"}], A.FINAL_COLS, ["espn_id"]) == 0
    assert A.add(p, [{**row, "obs_ts_utc": "t3", "home_pts": 69}], A.FINAL_COLS, ["espn_id"]) == 1
    assert pd.read_csv(p).home_pts.tolist() == [68, 69]


@pytest.fixture
def season(tmp_path):
    """One spread bet on Butler and one Under, predicted before tip."""
    base = dict(kind="prospective", season="2027", muid="G", game_date="2026-12-22", team1_away="Butler", team2_home="Georgia Tech", neutral="1", espn_id="9", tip_utc="2026-12-22T23:00:00Z",
                ratings_snapshot="2026-12-21", run_ts_utc="2026-12-22T10:23:00Z")
    pd.DataFrame([{**base, "model": "frozen_spread_v1", "signal": "-1.4", "side": "Butler"}]).to_csv(tmp_path / "spread_predictions.csv", index=False)
    pd.DataFrame([{**base, "model": "frozen_v1", "signal": "-2.0", "direction": "UNDER"}]).to_csv(tmp_path / "predictions.csv", index=False)
    cols = "obs_ts_utc,source,espn_id,observed,provider,total,over_odds,under_odds,open_total,open_over,open_under,close_total,close_over,close_under,book_last_update"
    (tmp_path / "lines.csv").write_text(cols + "\n2026-12-22T14:00:00Z,espn,9,pre_tip,DraftKings,150.5,-110,-110,,,,,,,\n2026-12-23T03:00:00Z,espn,9,post_game,DraftKings,143.5,-110,-110,150.5,-110,-110,143.5,-110,-110,\n")
    (tmp_path / "finals_2027.csv").write_text("gid,date,away,home,neutral,away_pts,home_pts,source\n")
    return tmp_path


def feed(monkeypatch, state):
    def fetch(url):
        if "scoreboard" in url:
            return {"events": [state["event"]] if "20261222" in url else []}
        return {"items": [state["odds"]]}
    monkeypatch.setattr(A.E2, "fetch", fetch)


def test_capture_then_judge_end_to_end(season, monkeypatch):
    state = {"event": event(home="2086", away="59", name="STATUS_SCHEDULED", done=False), "odds": odds(-8.5)}      # ESPN's home team is Butler
    feed(monkeypatch, state)
    A.capture(season, "2026-12-22T14:00:00Z")
    d, _ = A.judge(season, season / "r.md", "2026-12-22T14:01:00Z")
    b = d[(d.model == "spread_v1") & (d.record == "original")].iloc[0]
    assert (b.pick, b.entry_line, b.entry_price, b.entry_outcome) == ("Butler", -8.5, -112, "UNRESOLVED")
    state.update(event=event(home="2086", away="59", hs="76", as_="68"), odds=odds(-7.5))
    A.capture(season, "2026-12-23T03:00:00Z")
    A.capture(season, "2026-12-23T04:00:00Z")
    assert len(pd.read_csv(season / "finals_espn.csv")) == 1 and len(pd.read_csv(season / "spread_lines.csv")) == 2      # repeats add nothing
    d, info = A.judge(season, season / "r.md", "2026-12-23T04:01:00Z")
    b = d[(d.model == "spread_v1") & (d.record == "original")].iloc[0]
    assert (b.entry_outcome, b.dk_open_line, b.dk_open_outcome, b.dk_close_line, b.dk_close_outcome) == ("L", -8.5, "L", -7.5, "W")      # Butler won by 8
    t = d[(d.model == "totals_v1") & (d.record == "original")].iloc[0]
    assert (t.entry_outcome, t.dk_open_outcome, t.dk_close_outcome) == ("W", "W", "L") and t.entry_line == 150.5                        # 144 points
    assert "Butler vs Georgia Tech" in (season / "r.md").read_text()


def test_flipped_or_mismatched_espn_spreads_are_not_used(season, monkeypatch):
    bad = odds(-8.5)
    bad["spread"] = 8.5
    feed(monkeypatch, {"event": event(name="STATUS_SCHEDULED", done=False), "odds": bad})
    A.capture(season, "2026-12-22T14:00:00Z")
    _, q = A.dk_spreads(season, {"G": GAME["tip_utc"]})
    assert q.status.tolist() == ["QUARANTINED"]


def test_cancelled_game_is_void_and_disagreeing_scores_are_listed(season, monkeypatch):
    feed(monkeypatch, {"event": event(name="STATUS_CANCELED", done=True), "odds": odds()})
    A.capture(season, "2026-12-23T03:00:00Z")
    d, _ = A.judge(season, season / "r.md", "2026-12-23T04:00:00Z")
    assert set(d.entry_outcome) == {"VOID"}
    feed(monkeypatch, {"event": event(), "odds": odds()})
    A.capture(season, "2026-12-23T05:00:00Z")
    (season / "finals_2027.csv").write_text("gid,date,away,home,neutral,away_pts,home_pts,source\nG,2026-12-22,Butler,Georgia Tech,1,75,68,Torvik\n")
    d, info = A.judge(season, season / "r.md", "2026-12-23T06:00:00Z")
    assert info["differ"] == ["G"] and "ESPN 76-68, Torvik 75-68" in (season / "r.md").read_text()


def test_the_workflow_captures_and_commits_results():
    y = (ROOT / ".github/workflows/forward-log.yml").read_text()
    assert "python src/actual_results.py" in y and "git add data/forward reports/actual_results.md" in y


def test_reversed_opening_spread_is_not_graded(season, monkeypatch):
    """Butler-Georgia Tech, December 19: ESPN's opening line was +9.5 for the team that closed at -8.5."""
    o = odds(8.5)                                                                                       # Georgia Tech, home, closed +8.5
    for t, v in (("homeTeamOdds", "-9.5"), ("awayTeamOdds", "+9.5")):
        o[t]["open"]["pointSpread"]["american"] = v
    feed(monkeypatch, {"event": event(), "odds": o})
    A.capture(season, "2026-12-23T03:00:00Z")
    d, info = A.judge(season, season / "r.md", "2026-12-23T04:00:00Z")
    b = d[(d.model == "spread_v1") & (d.record == "original")].iloc[0]
    assert info["reversed_open"] == ["G"] and b.dk_open_outcome == "UNGRADABLE_NO_LINE" and (b.dk_close_line, b.dk_close_outcome) == (-8.5, "L")
