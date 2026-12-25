"""Engine rules on synthetic polls with a controlled clock. No network and no real journal."""
import datetime as dt
import json
import sqlite3

import pytest

from research_v4.collector.telemetry import SCHEMA
from research_v4.pregame import pricing
from research_v5.ops import engine as E
from research_v5.ops.journal import Journal, Damaged, iso, read

T0 = dt.datetime(2027, 1, 15, 18, 0, 0, tzinfo=dt.timezone.utc)
TIP = "2027-01-17T00:00:00Z"
GAMES = {("away u", "home u"): dict(game_id="1", date="2027-01-16", tip_utc=TIP, team1="Away", team2="Home", flipped=False),
         ("lost u", "found u"): dict(game_id="2", date="2027-01-16", tip_utc=TIP, team1="Lost", team2="Found", flipped=False)}


def state(game="1", asof=T0 - dt.timedelta(hours=5), offset=2.0):
    manifest = {"simulation": False}
    team1, team2 = [(g["team1"], g["team2"]) for g in GAMES.values() if g["game_id"] == game][0]
    a = iso(asof)
    return pricing.seal(dict(game_id=game, season=2027, date="2027-01-16", team1=team1, team2=team2, tip_utc=TIP, simulation=False, status="ready", reason="",
                             asof=a, last_receipt=iso(asof - dt.timedelta(minutes=1)), model_sha256=pricing.MODEL_SHA, pre_model_sha256=pricing.PRE_SHA,
                             model_version=pricing.VERSION, manifest=manifest, manifest_sha256=pricing.digest(manifest),
                             curve=dict(asof=a, offset=offset, terms=[[0.1, -14.0, -0.5]] + [[0., 0., 0.]] * 2)))


class World:
    def __init__(self, tmp):
        self.ops, self.file, self.t = tmp / "ops", tmp / "c.sqlite3", T0
        self.db = sqlite3.connect(self.file)
        self.db.executescript(SCHEMA)
        for m in ("v3", "v4"):
            Journal(self.ops / "journal" / m, lambda: T0 - dt.timedelta(hours=1)).add("registration", activated_utc=iso(T0 - dt.timedelta(hours=1)))
        self.write_state(state())
        (self.ops / "v4").mkdir()
        (self.ops / "v4/2027-01-11.json").write_text(json.dumps(dict(week="2027-01-11", intercept=0.2, slope=-0.1, teams={"Away": 0.3}, n=500, trained_through="2027-01-03")))
        self.n = 0
        self.engine = None

    def write_state(self, *states, name="a"):
        p = self.ops / f"states/2027-01-16/{name}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(s) + "\n" for s in states))

    def start(self):
        if self.engine:
            self.engine.lock.close()
        self.engine = E.Engine(self.ops, self.file, match=lambda a, h, t: GAMES.get((a, h)), schedule=lambda: list(GAMES.values()), clock=lambda: self.t)
        self.engine.step()
        return self.engine

    def poll(self, quotes=(), after=120, delay=1, status="ok", age=30, warning=0):
        self.n += 1
        self.t += dt.timedelta(seconds=after)
        r, pid = iso(self.t), f"p{self.n}"
        self.db.execute("INSERT INTO polls(poll_id,job,slot,request_utc,receipt_utc,completed_utc,status,clock_warning) VALUES(?,'odds',?,?,?,?,?,?)",
                        (pid, self.n, r, r, r, status, warning))
        for q in quotes:
            q = dict(dict(pl_event="e1", away="away u", home="home u", book="DraftKings", point=140.5, price1=-110, price2=-110, suspended=0, valid=1, tip=TIP), **q)
            self.db.execute("INSERT INTO quotes VALUES(?,?,?,?,?,?,?,'total',?,?,?,?,?,?,?,?)",
                            (pid, r, q["pl_event"], q["away"], q["home"], q["tip"], q["book"], q["point"], q["price1"], q["price2"],
                             iso(self.t - dt.timedelta(seconds=q.get("age", age))), q.get("point2", q["point"]), q["suspended"], "pass", q["valid"]))
        self.db.commit()
        self.t += dt.timedelta(seconds=delay)
        if self.engine:
            self.engine.step()
            self.engine.finish()

    def entries(self, stream, kind):
        return [e["body"] for e in read(self.ops / "journal" / stream) if e["kind"] == kind]


@pytest.fixture
def w(tmp_path):
    w = World(tmp_path)
    w.poll()
    w.start()
    w.poll()
    return w


def test_an_opener_is_forecast_by_both_models_and_price_is_checked(w):
    w.poll([{}])
    o, = w.entries("opportunities", "first")
    assert o["eligible"] and o["reason"] is None and o["stake"] == 0
    a, = w.entries("v3", "forecast")
    # offset + b * clip(k * line + c) = 2 - 0.5 * (14.05 - 14)
    assert a["expected_movement"] == pytest.approx(1.975) and a["signal"] and a["side"] == "over"
    assert a["estimated_close"] == pytest.approx(142.475)
    b, = w.entries("v4", "forecast")
    assert b["expected_movement"] == pytest.approx(0.2 + 0.9 * 1.975 + 0.3) and b["v3_movement"] == a["expected_movement"]
    w.poll([{}])
    assert [x["status"] for x in w.entries("v3", "price_check")] == ["retained"]
    assert all(x["stake"] == 0 for m in ("v3", "v4") for x in w.entries(m, "price_check") + w.entries(m, "forecast"))
    w.poll([{"point": 142.5}])
    assert len(w.entries("v3", "forecast")) == len(w.entries("opportunities", "first")) == 1       # never a second opener


@pytest.mark.parametrize("change,status", [({"point": 141.5}, "changed"), ({"price1": -115}, "changed"), ({"price2": -115}, "retained"), ({"suspended": 1}, "suspended"), ({"age": 400}, "unresolved")])
def test_two_minute_check(w, change, status):
    w.poll([{}])
    w.poll([change])
    assert w.entries("v3", "price_check")[0]["status"] == status
    assert w.entries("v3", "price_check")[0]["paper_units"] == int(status == "retained")


@pytest.mark.parametrize("case,reason", [
    (dict(quotes=[dict(age=200)]), "stale_quote"), (dict(quotes=[dict(suspended=1)]), "suspended"), (dict(quotes=[dict(valid=0)]), "rejected_quote"),
    (dict(quotes=[dict(point2=141)]), "invalid_terms"), (dict(quotes=[dict(price1=None)]), "invalid_terms"), (dict(quotes=[{}], after=240), "gap_before_first_quote"),
    (dict(quotes=[{}], delay=45), "late_decision"), (dict(quotes=[{}, {}]), "two_listings_for_one_game"), (dict(quotes=[dict(tip="2027-01-17T03:00:00Z")]), "tip_mismatch"),
    (dict(quotes=[{}], warning=1), "poll_not_clean")])
def test_every_failure_is_recorded_with_its_reason_and_is_not_a_signal(w, case, reason):
    w.poll(**case)
    w.poll([{}])                                            # a clean quote later cannot repair it
    o, = w.entries("opportunities", "first")
    assert not o["eligible"] and o["reason"] == reason
    assert not any(f["signal"] for m in ("v3", "v4") for f in w.entries(m, "forecast"))


def test_failed_poll_breaks_the_bracket(w):
    w.poll(status="timeout")
    w.poll([{}])
    assert w.entries("opportunities", "first")[0]["reason"] == "gap_before_first_quote"


def test_restart_does_not_turn_a_missed_opener_into_a_new_one(w):
    engine, w.engine = w.engine, None
    w.poll([{}])
    w.poll([{}])
    w.engine = engine
    w.start()
    o, = w.entries("opportunities", "first")
    assert o["reason"] == "late_decision" and o["eligible"] is False
    w.start()
    assert len(w.entries("opportunities", "first")) == 1


def test_a_state_must_be_registered_before_the_quote(tmp_path):
    w = World(tmp_path)
    (w.ops / "states/2027-01-16/a.jsonl").unlink()
    w.poll()
    w.start()
    w.poll()
    w.write_state(state())                                  # arrives between two polls, registered only when the next one is handled
    w.poll([{}])
    assert w.entries("opportunities", "first")[0]["reason"] == "no_state_before_quote"
    assert w.entries("v3", "abstain")[0]["reason"] == "no_state_before_quote"


def test_a_changed_state_file_is_never_used(w):
    w.write_state(state(offset=9.))
    w.start()
    w.poll()
    w.poll([{}])
    assert w.entries("v3", "states_changed") and w.entries("opportunities", "first")[0]["reason"] == "no_state_before_quote"


def test_a_newer_state_is_used_only_after_it_is_registered(w):
    w.write_state(state(offset=5., asof=w.t), name="b")
    w.poll()
    w.poll([{}])
    assert w.entries("v3", "forecast")[0]["expected_movement"] == pytest.approx(4.975)


def test_missing_coefficients_stop_v4_but_not_v3(tmp_path):
    w = World(tmp_path)
    (w.ops / "v4/2027-01-11.json").unlink()
    w.poll(), w.start(), w.poll(), w.poll([{}])
    assert w.entries("v3", "forecast")[0]["signal"] and w.entries("v4", "abstain")[0]["reason"] == "no_weekly_coefficients"


def test_other_books_are_observed_and_never_signal(w):
    w.poll([dict(book="FanDuel")])
    f, = w.entries("v3", "forecast")
    assert f["book"] == "FanDuel" and not f["signal"] and not w.entries("v4", "forecast")


@pytest.mark.parametrize("intercept,signal", [(0.2, True), (-1.5, False), (-5., False)])
def test_v5_signals_only_when_both_models_agree(tmp_path, intercept, signal):
    from pathlib import Path
    from research_v5.study.scorer import digest, load
    w = World(tmp_path)
    p = tmp_path / "v5.json"
    m = dict(schema="opening-totals-v5-shadow", version="t", parameters=dict(weight_v3=.5, weight_v4=.5, min_abs_each=1., require_same_direction=True, max_abs_input=25.))
    p.write_text(json.dumps(dict(m, sha256=digest(m))))
    (w.ops / "v4/2027-01-11.json").write_text(json.dumps(dict(week="2027-01-11", intercept=intercept, slope=0., teams={}, n=500, trained_through="2027-01-03")))
    Journal(w.ops / "journal/v5", lambda: T0 - dt.timedelta(hours=1)).add("registration", activated_utc=iso(T0 - dt.timedelta(hours=1)))
    w.poll(), w.start(), w.poll()
    w.engine.v5 = load(p)
    w.poll([{}])
    f, = w.entries("v5", "forecast")
    assert f["expected_movement"] == pytest.approx(1.975 + intercept / 2) and f["signal"] is signal and f["qualifies"] is signal
    w.poll([{}])
    assert len(w.entries("v5", "price_check")) == int(signal)


def test_unmapped_listing_is_recorded_once(w):
    w.poll([dict(away="nobody", pl_event="x")])
    w.poll([dict(away="nobody", pl_event="x")])
    assert len(w.entries("opportunities", "unmapped")) == 1


def test_close_is_the_last_good_quote_in_five_minutes_and_missing_is_counted(w):
    w.poll([{}])
    tip = E.stamp(TIP)
    w.poll([dict(point=143.5)], after=(tip - w.t).total_seconds() - 200)
    w.poll([dict(point=144.5, valid=0)])
    w.poll(after=300)
    c = {x["game_id"]: x for x in w.entries("closes", "close")}
    assert c["1"]["status"] == "proxy" and c["1"]["quote"]["point"] == 143.5
    unlisted = [o for o in w.entries("opportunities", "first") if o["game_id"] == "2"]
    assert unlisted[0]["reason"] == "no_listing_by_tip"
    assert "142" not in json.dumps(w.engine.counts()) and "point" not in json.dumps(w.engine.counts())


def test_no_close_in_the_window_is_missing(w):
    w.poll([{}])
    w.poll(after=(E.stamp(TIP) - w.t).total_seconds() + 200)
    assert [x["status"] for x in w.entries("closes", "close")] == ["missing"]


def test_registration_is_required(tmp_path):
    w = World(tmp_path)
    for m in ("v3", "v4"):
        for p in (w.ops / "journal" / m).glob("*"):
            p.unlink()
    with pytest.raises(SystemExit):
        w.start()


def test_journal_detects_edits_and_repairs_only_a_torn_last_line(tmp_path):
    j = Journal(tmp_path / "j", lambda: T0)
    for i in range(3):
        j.add("x", i=i)
    path, = (tmp_path / "j").glob("*.jsonl")
    good = path.read_bytes()
    path.write_bytes(good + b'{"half')
    assert Journal(tmp_path / "j", lambda: T0).seq == 3 and path.read_bytes() == good
    assert len(list((tmp_path / "j").glob("*.torn-*"))) == 1
    path.write_bytes(good.replace(b'"i":1', b'"i":7'))
    with pytest.raises(Damaged):
        read(tmp_path / "j")
    path.write_bytes(b"".join(good.splitlines(True)[1:]))
    with pytest.raises(Damaged):
        read(tmp_path / "j")


def test_one_engine_at_a_time(w):
    with pytest.raises(SystemExit):
        E.Engine(w.ops, w.file, match=lambda *a: None, clock=lambda: w.t)


def test_rules_are_fixed_at_registration_and_code_changes_are_recorded():
    from research_v4.pregame.pricing import digest
    code = E.core_code()
    reg = dict(kind="registration", body=dict(model="v3", policy_sha256=digest(E.POLICY), core_sha256=code))
    E.same_rules([reg])
    with pytest.raises(SystemExit, match="policy.json"):
        E.same_rules([reg], policy=dict(E.POLICY, signal_threshold_points=2.))
    other = dict(code, **{"research_v5/ops/engine.py": "x"})
    with pytest.raises(SystemExit, match="engine.py changed"):
        E.same_rules([reg], code=other)
    E.same_rules([reg, dict(kind="amendment", body=dict(core_sha256=other))], code=other)


LOST = dict(away="lost u", home="found u", pl_event="e2")


def reasons(w):
    return {o["game_id"]: o["reason"] for o in w.entries("opportunities", "first") if o["book"] == "DraftKings"}


def test_a_book_that_was_out_proves_no_absence(w):
    w.poll([LOST])
    w.poll([dict(LOST, book="FanDuel")])                    # DraftKings gone from the whole feed
    w.poll([LOST, {}])
    assert reasons(w)["1"] == "book_was_out"


def test_first_line_after_an_empty_night_is_a_real_opener(w):
    w.poll([], status="empty")
    w.poll([{}])
    assert reasons(w) == {"1": None}


def test_missed_polls_are_read_after_a_restart_and_never_eligible(w):
    w.poll([LOST])
    w.engine.lock.close()
    w.engine = None
    w.poll([LOST, {}])
    w.poll([LOST, {}])
    w.start()
    w.poll([LOST, {}])
    assert reasons(w)["1"] == "late_decision" and len(w.entries("opportunities", "first")) == 2


def test_restart_after_a_game_without_a_line_and_one_without_a_tip(w, monkeypatch):
    monkeypatch.setitem(GAMES, ("lost u", "found u"), dict(GAMES["lost u", "found u"], tip_utc=None))
    w.poll([{}])
    w.poll([], after=3 * 86400, status="empty")
    assert reasons(w) == {"1": None, "2": "no_listing_by_tip"}
    w.start()
    w.poll([], status="empty")
    assert len(w.entries("opportunities", "first")) == 2 and len(w.entries("closes", "close")) == 1


def test_one_bad_record_does_not_stop_the_others(w):
    real = w.engine.match
    w.engine.match = lambda a, h, t: dict(real(a, h, t), tip_utc="not a time") if a == "lost u" else real(a, h, t)
    w.poll([LOST, {}])
    assert reasons(w) == {"1": None, "2": "engine_error"} and w.engine.counts()["engine_errors"] == 1
    w.poll([dict(tip=None), dict(LOST, tip=None)])
    w.poll([], after=3 * 86400, status="empty")
    assert w.entries("closes", "close")[0]["game_id"] == "1"


def test_state_built_for_another_date_is_not_used(w):
    w.write_state(dict(state("2"), tip_utc="2027-01-15T00:00:00Z"), name="b")
    w.poll([{}])                                            # registers the state file
    w.poll([{}, LOST])
    assert reasons(w)["2"] == "state_for_another_date" and w.entries("v3", "abstain")[0]["reason"] == "state_for_another_date"


def test_a_postponed_game_gets_a_later_close(w):
    tip = dt.datetime(2027, 1, 17, tzinfo=dt.timezone.utc)
    later = iso(tip + dt.timedelta(hours=20))
    w.poll([{}])
    w.poll([dict(point=142.)], after=(tip - w.t).total_seconds() - 100)
    w.poll([], status="empty", after=300)
    w.poll([dict(pl_event="new id", tip=later, point=143.)], after=400)
    w.poll([dict(pl_event="new id", tip=later, point=146.)], after=20 * 3600 - 700)
    w.poll([], status="empty", after=600)
    c = w.entries("closes", "close")
    assert [(x["revised"], x["quote"]["point"]) for x in c] == [(False, 142.), (True, 146.)]
    assert w.engine.counts()["closes_due"] == 1


def test_even_a_one_second_restart_cannot_claim_a_missed_opener(w):
    w.engine.lock.close()
    w.engine = None
    w.poll([{}], delay=1)
    w.start()
    assert reasons(w) == {"1": "listed_while_engine_was_down"}
    assert w.engine.counts()["eligible"] == 0
    assert not any(f["signal"] for model in ("v3", "v4") for f in w.entries(model, "forecast"))
    w.poll([{}, LOST])
    assert reasons(w)["2"] == "no_state_before_quote"  # normal processing resumes
    w.start()
    assert len(w.entries("opportunities", "first")) == 2


@pytest.mark.parametrize("cursor", [None, "torn", "new_database", "past_end"])
def test_a_lost_cursor_does_not_erase_an_opener_that_disappeared(w, cursor):
    mark = w.engine.mark
    w.engine.lock.close()
    w.engine = None
    w.poll([{}])
    w.poll([], status="empty")
    if cursor is None:
        mark.unlink()
    elif cursor == "torn":
        mark.write_text("{")
    else:
        m = json.loads(mark.read_text())
        if cursor == "new_database":
            m["born"] = "another-database"
        else:
            m["rowid"] += 100
        mark.write_text(json.dumps(m))
    w.start()
    w.poll([dict(point=145.)])
    first, = w.entries("opportunities", "first")
    assert first["quote"]["point"] == 140.5 and not first["eligible"]
    assert not any(f["signal"] for model in ("v3", "v4") for f in w.entries(model, "forecast"))


@pytest.mark.parametrize("elapsed,age,reason", [(30, 40, None), (31, 40, "late_decision"), (11, 170, "stale_quote")])
def test_time_limits_apply_to_each_completed_forecast(w, monkeypatch, elapsed, age, reason):
    original = w.engine.weekly.score

    def slow(*args):
        result = original(*args)
        w.t += dt.timedelta(seconds=elapsed - 1)
        return result

    monkeypatch.setattr(w.engine.weekly, "score", slow)
    w.poll([{}], delay=1, age=age)
    assert w.engine.counts()["v3"]["eligible_forecasts"] == 1
    if reason:
        assert not w.entries("v4", "forecast")
        a, = w.entries("v4", "abstain")
        assert a["reason"] == reason and not a["eligible"]
        assert ("v4", "1") not in w.engine.pending
    else:
        f, = w.entries("v4", "forecast")
        assert f["signal"] and f["eligible"]


@pytest.mark.parametrize("lost", [False, True])
def test_restart_preserves_a_pending_check_across_a_short_intermediate_poll(w, lost):
    w.poll([{}])
    w.poll([{}], after=118)  # 119 seconds since receipt, the check is still open
    assert not w.entries("v3", "price_check")
    if lost:
        w.engine.mark.unlink()
    w.engine.lock.close()
    w.engine = None
    w.poll([{}], after=119)
    w.start()
    w.start()
    for model in ("v3", "v4"):
        check, = w.entries(model, "price_check")
        assert check["status"] == "retained" and check["poll_id"] == "p5"
        assert len(w.entries(model, "forecast")) == 1


def test_a_replacement_database_cannot_prove_retention(w):
    w.poll([{}])
    w.engine.lock.close()
    w.engine = None
    w.db.close()
    w.file = w.ops / "replacement.sqlite3"
    w.db = sqlite3.connect(w.file)
    w.db.executescript(SCHEMA)
    w.poll([{}])
    w.start()
    for model in ("v3", "v4"):
        check, = w.entries(model, "price_check")
        assert check["status"] == "unresolved" and check["paper_units"] == 0


def test_receipt_before_restart_is_ineligible_even_if_parsing_finishes_after(w):
    w.engine.lock.close()
    w.engine = None
    w.poll([{}])
    with w.db:
        w.db.execute("UPDATE polls SET completed_utc=NULL WHERE poll_id='p3'")
    w.start()
    with w.db:
        w.db.execute("UPDATE polls SET completed_utc=? WHERE poll_id='p3'", (iso(w.t),))
    w.engine.step()
    assert reasons(w)["1"] == "listed_while_engine_was_down"


def test_cursor_cannot_point_at_a_different_poll_inside_the_database(w):
    mark = w.engine.mark
    w.engine.lock.close()
    w.engine = None
    w.poll([{}])
    w.poll([], status="empty")
    mark.write_text(json.dumps(dict(json.loads(mark.read_text()), rowid=4)))
    w.start()
    assert reasons(w)["1"] == "late_decision"
    assert json.loads(mark.read_text())["poll_id"] == "p4"
