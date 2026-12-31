"""The audit must pass honest runs, catch every kind of tampering, and never show a line or a direction."""
import datetime as dt
import json
import random

import pytest

from research_v4.pregame import pricing
from research_v5.ops import audit_openers as A, engine as E, test_engine as T
from research_v5.ops.journal import Journal, iso, read

HOUR = dt.timedelta(hours=1)


def sealed(game="1", offset=2.0, received=T.T0 - 6 * HOUR, rated="2027-01-12", cutoff="2027-01-12", simulation=False):
    s = T.state(game, offset=offset)
    s.pop("state_sha256")
    asof = dt.datetime.fromisoformat(s["asof"].replace("Z", "+00:00"))
    m = dict(simulation=simulation, sealed_utc=iso(asof - HOUR / 60), files={k: dict(received_utc=iso(received)) for k in ("schedule", "boxes", "ratings")})
    return pricing.seal(dict(s, manifest=m, manifest_sha256=pricing.digest(m), cutoff=cutoff, ratings=[dict(team=t, rated=rated, received_utc=iso(received)) for t in ("a", "b")]))


def world(tmp, *states):
    w = T.World(tmp)
    Journal(w.ops / "journal/v5", lambda: T.T0 - HOUR).add("registration", activated_utc=iso(T.T0 - HOUR))
    w.write_state(*(states or (sealed(),)))
    return w


def start(w):
    if w.engine:
        w.engine.lock.close()
    v5 = lambda a, b, c: dict(movement=(a + b) / 2, qualifies=min(abs(a), abs(b)) >= 1 and a * b > 0)
    w.engine = E.Engine(w.ops, w.file, match=lambda a, h, t: T.GAMES.get((a, h)), schedule=lambda: list(T.GAMES.values()), clock=lambda: w.t, v5=v5)
    w.engine.opp.add("engine_start")
    w.t += dt.timedelta(seconds=1)
    w.engine.step()


def check(w, **k):
    return A.audit(w.ops, w.file, match=lambda a, h, t: T.GAMES.get((a, h)), games=list(T.GAMES.values()), clock=lambda: w.t, **k)


def names(out):
    return {f["check"] for f in out["faults"]}


@pytest.fixture
def w(tmp_path):
    """An opener, its price check and its close, recorded by the real engine."""
    w = world(tmp_path)
    w.poll()
    start(w)
    w.poll()
    w.poll([{}])
    w.poll([{}])
    w.t = dt.datetime.fromisoformat(T.TIP.replace("Z", "+00:00")) - dt.timedelta(seconds=242)
    w.poll([dict(point=143.5)])
    w.poll([dict(point=99.5, valid=0)])
    w.poll(after=1200)
    w.poll(after=7 * 3600)
    return w


def rewrite(w, stream, change):
    """Forge a stream with a valid chain, which only someone with the files could do."""
    folder = w.ops / "journal" / stream
    old = read(folder)
    for p in folder.glob("*.jsonl"):
        p.unlink()
    when = [T.T0]
    j = Journal(folder, lambda: when[0])
    for e in old:
        when[0] = dt.datetime.fromisoformat(e["recorded_utc"].replace("Z", "+00:00"))
        for body in change(e["kind"], dict(e["body"])):
            j.add(e["kind"], **body)


def test_an_honest_run_passes_and_is_settled(w):
    out = check(w)
    assert out["ok"], out["faults"]
    assert out["draftkings"] == dict(first_quotes=2, eligible=1, reasons=dict(no_listing_by_tip=1))
    assert out["books"]["closes_captured"] == 1 and out["books"]["raw_checked"] == 1 and out["settled"] == ["1|DraftKings"]
    assert all(out["models"][m] == dict(openers=1, eligible_forecasts=1, price_checks_due=1, price_checks_done=1, price_checks_unresolved=0) for m in ("v3", "v4", "v5"))
    w.db.execute("DELETE FROM quotes")                      # what the supervisor does after four days
    w.db.commit()
    later = check(w, settled=out["settled"])
    assert later["ok"] and later["books"]["raw_checked"] == 1 and later["settled"] == out["settled"]


def test_a_finished_game_that_left_the_schedule_is_still_checked(w):
    """The schedule goes back two days and the raw log four."""
    off = lambda **k: A.audit(w.ops, w.file, match=lambda *a: None, clock=lambda: w.t, **k)
    on = check(w)
    for settled in ((), on["settled"]):
        out = off(settled=settled)
        assert out["ok"], out["faults"]
        assert out["books"] == on["books"] and out["models"] == on["models"] and out["settled"] == on["settled"]
    w.db.execute("UPDATE quotes SET pl_event='other' WHERE rowid=(SELECT MAX(rowid) FROM quotes)")
    w.db.commit()
    assert "unmatched_listing_without_record" in names(off())       # a listing the journal does not know is still named
    w.db.execute("UPDATE quotes SET point=point+1, point2=point2+1")
    w.db.commit()
    assert "record_differs_from_raw_log" in names(off(settled=on["settled"]))


def test_a_quote_recorded_for_the_wrong_game_is_named(w):
    """While the game is listed the schedule decides, not the journal."""
    swap = {k: dict(v, game_id="other") for k, v in T.GAMES.items()}
    out = A.audit(w.ops, w.file, match=lambda a, h, t: swap.get((a, h)), clock=lambda: w.t)
    assert names(out) >= {"eligible_but:listing_is_not_this_game", "listing_without_record"}


def test_the_output_is_blind(w):
    text = json.dumps(check(w))
    for word in ("140.5", "143.5", "142.", "-110", "over", "under", "retained", "changed", "movement", "signal"):
        assert word not in text


def edit(kind, **new):
    return lambda k, b: [dict(b, **new) if k == kind else b]


def shifted(kind, field, seconds):
    return lambda k, b: [dict(b, **{field: iso(dt.datetime.fromisoformat(b[field].replace("Z", "+00:00")) + dt.timedelta(seconds=seconds))}) if k == kind and b.get(field) else b]


@pytest.mark.parametrize("stream,change,fault", [
    ("opportunities", lambda k, b: [b, b] if k == "first" and b["quote"] else [b], "first_quote_written_twice"),
    ("opportunities", lambda k, b: [] if k == "first" and b["quote"] else [b], "listing_without_record"),
    ("opportunities", lambda k, b: [] if k == "first" and not b["quote"] else [b], "game_without_record"),
    ("opportunities", lambda k, b: [dict(b, quote=dict(b["quote"], point=141.5))] if k == "first" and b["quote"] else [b], "record_differs_from_raw_log"),
    ("opportunities", lambda k, b: [dict(b, eligible=False, reason="suspended")] if k == "first" and b["quote"] else [b], "reason_not_confirmed:suspended"),
    ("opportunities", lambda k, b: [] if k == "engine_start" else [b], "eligible_but:listed_while_engine_was_down"),
    ("opportunities", shifted("first", "decided_utc", 40), "eligible_but:late_decision"),
    ("v3", lambda k, b: [] if k == "price_check" else [b], "v3_price_check_missing"),
    ("v3", edit("price_check", status="changed"), "v3_price_check_not_confirmed"),
    ("v4", lambda k, b: [b, b] if k == "price_check" else [b], "v4_price_checks:2"),
    ("v4", lambda k, b: [] if k == "forecast" else [b], "v4_entries:0"),
    ("v3", edit("forecast", expected_movement=3.0), "v3_forecast_not_reproduced"),
    ("v5", edit("forecast", expected_movement=1.0), "v5_forecast_not_reproduced"),
    ("v3", shifted("forecast", "decided_utc", 60), "v3_late_decision"),
    ("v3", edit("forecast", open=139.5), "v3_forecast_not_on_first_quote"),
    ("v3", edit("forecast", stake=1), "stake_not_zero:v3"),
    ("closes", edit("close", status="missing", quote=None, receipt_utc=None), "close_not_confirmed"),
    ("closes", shifted("close", "receipt_utc", -3600), "close_outside_window"),
    ("closes", lambda k, b: [], "close_not_recorded"),
    ("closes", edit("close", status="missing"), "missing_close_not_explicit"),
    ("closes", edit("close", signal=True), "close_joined_to_forecast"),
])
def test_tampering_is_named(w, stream, change, fault):
    rewrite(w, stream, change)
    assert fault in names(check(w))


def test_an_edit_that_breaks_the_chain_is_named(w):
    p = next((w.ops / "journal/v3").glob("*.jsonl"))
    p.write_text(p.read_text().replace('"stake":0', '"stake":1', 1))
    assert "journal_damaged:v3:Damaged" in names(check(w))


@pytest.mark.parametrize("bad,fault", [
    (dict(received=T.T0 - 4 * HOUR), "inputs_not_before_quote"), (dict(rated="2027-01-13"), "basketball_after_cutoff"),
    (dict(cutoff="2027-01-13"), "basketball_after_cutoff"), (dict(received=dt.datetime(2027, 1, 11, tzinfo=dt.timezone.utc)), "basketball_after_cutoff"),
    (dict(received=dt.datetime(2027, 1, 13, 0, 24, tzinfo=dt.timezone.utc)), "basketball_after_cutoff")])       # still the evening of the rated day in the East
def test_inputs_that_could_not_have_been_known_are_named(tmp_path, bad, fault):
    w = world(tmp_path, sealed(**bad))
    w.poll()
    start(w)
    w.poll()
    w.poll([{}])
    w.poll([{}])
    assert names(check(w)) == {fault}


def test_inputs_registered_after_the_quote_are_named(w):
    def late(k, b):
        return [dict(b, state_sha256="0" * 64)] if k == "first" and b["quote"] else [b]
    rewrite(w, "opportunities", late)
    assert "state_file_missing" in names(check(w))
    e = next(e for e in read(w.ops / "journal/v3") if e["kind"] == "states")
    s = json.loads((w.ops / "states" / e["body"]["file"]).read_text())
    quote = iso(T.T0 + dt.timedelta(seconds=300))
    assert A.state_faults(s, e["recorded_utc"], quote) == set()
    assert A.state_faults(s, quote, quote) == {"inputs_not_before_quote"}


def play(tmp, seed, polls=40):
    """Random boards with restarts, outages, lost cursors, late answers and bad quotes."""
    r = random.Random(seed)
    T.GAMES.clear()
    T.GAMES.update({(f"a{i} u", f"b{i} u"): dict(game_id=str(i), date="2027-01-16", tip_utc=T.TIP, team1=f"A{i}", team2=f"B{i}", flipped=False) for i in range(8)})
    w = world(tmp, *[sealed(str(i), offset=r.choice([-1, 1.2, 2, 3])) for i in range(8)])
    w.poll()
    start(w)
    begin, line, tip = {(i, b): r.randrange(1, 25) for i in range(8) for b in ("DraftKings", "FanDuel")}, {i: 140.5 for i in range(8)}, dt.datetime.fromisoformat(T.TIP.replace("Z", "+00:00"))
    for n in range(polls + 6):
        if n == polls:
            w.t = tip - dt.timedelta(seconds=r.choice([250, 500, 700]))
        for i in line:
            line[i] += r.choice([0] * 9 + [-1, 1, .5])
        board = [dict(away=f"a{i} u", home=f"b{i} u", pl_event=f"e{i}", book=b, point=line[i], price1=r.choice([-110] * 9 + [-115]), suspended=int(r.random() < .03),
                      valid=int(r.random() > .02), age=r.choice([30] * 20 + [190, 400])) for (i, b), at in begin.items() if n >= at and r.random() > .04]
        if r.random() < .12 and w.engine:
            w.engine.lock.close()
            w.engine = None
            if r.random() < .3:
                (w.ops / "engine_cursor.json").unlink(missing_ok=True)
        status = r.choice(["ok"] * 15 + ["timeout"])
        w.poll(board if status == "ok" else [], after=r.choice([120] * 8 + [118, 122, 240]), delay=r.choice([1] * 8 + [20, 35]), status=status, warning=int(r.random() < .02))
        if not w.engine and r.random() < .6:
            start(w)
    if not w.engine:
        start(w)
    w.poll(after=1200)
    w.poll(after=7 * 3600)
    return w


@pytest.mark.parametrize("seed", range(6))
def test_honest_runs_with_random_trouble_pass(tmp_path, seed, monkeypatch):
    games = dict(T.GAMES)
    try:
        w = play(tmp_path, seed)
        out = check(w)
        assert out["ok"], out["faults"]
        assert out["draftkings"]["first_quotes"] == 8
    finally:
        T.GAMES.clear()
        T.GAMES.update(games)
