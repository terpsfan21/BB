"""The April evaluator on an invented season with a known answer. No real journal is opened."""
import datetime as dt

import numpy as np
import pytest

from research_v5.ops import evaluate as V
from research_v5.ops.journal import Journal, heads, iso


LATER = lambda: dt.datetime(2027, 4, 16, tzinfo=dt.timezone.utc)


def test_refuses_before_the_release(monkeypatch):
    monkeypatch.setattr(V, "now", lambda: dt.datetime(2027, 4, 15, 4, 59, tzinfo=dt.timezone.utc))
    monkeypatch.setattr(V, "read", lambda *_: pytest.fail("read a journal"))
    assert not V.released(lambda: dt.datetime(2027, 4, 15, 4, 59, 59, tzinfo=dt.timezone.utc))
    assert V.released(lambda: dt.datetime(2027, 4, 15, 5, 0, tzinfo=dt.timezone.utc))
    monkeypatch.setattr(V, "released", lambda: False)
    with pytest.raises(SystemExit, match="blinded"):
        V.main()


def season(folder, n=300):
    g = np.random.default_rng(1)
    J = {k: Journal(folder / k) for k in ("opportunities", "closes", "v3", "v4", "v5")}
    for m in ("v3", "v4", "v5"):
        J[m].add("registration", activated_utc="2026-12-26T00:00:00Z")
    finals, want = {}, dict(gain=[], clv=[], profit=[])
    for i in range(n):
        gid, tip = str(i), iso(dt.datetime(2027, 1, 4, 0, tzinfo=dt.timezone.utc) + dt.timedelta(hours=8 * i))
        eligible, has_close = i % 10 != 0, i % 7 != 0
        J["opportunities"].add("first", game_id=gid, book="DraftKings", eligible=eligible, reason=None if eligible else "stale_quote", tip_utc=tip)
        pred, move = float(g.normal(0, 2)), float(round(g.normal(0, 2)))
        signal, kept = eligible and abs(pred) >= 1, i % 3 != 0
        for m in ("v3", "v4", "v5"):
            J[m].add("forecast", game_id=gid, book="DraftKings", eligible=eligible, expected_movement=pred, open=140., price_over=-110, price_under=120, signal=signal and (m != "v5" or i % 2 == 0))
            if signal:
                J[m].add("price_check", game_id=gid, status="retained" if kept else "changed")
        J["closes"].add("close", game_id=gid, book="DraftKings", status="proxy" if has_close else "missing", quote=dict(point=140. + move) if has_close else None)
        finals[gid] = 140. + float(g.integers(-20, 21))
        if eligible and has_close:
            s = np.sign(pred)
            want["gain"].append(abs(move) - abs(move - pred))
            if signal:
                want["clv"].append(s * move)
        if signal and kept:                                 # graded with or without a close
            d = np.sign(pred) * (finals[gid] - 140)
            want["profit"].append((100 / 110 if pred > 0 else 1.2) if d > 0 else -1 if d < 0 else 0)
    return finals, want


def test_known_answers_and_missing_closes_reported(tmp_path):
    finals, want = season(tmp_path)
    r = V.evaluate(tmp_path, finals, LATER)
    m = r["models"]["v3"]
    assert r["coverage"]["outcomes"]["stale_quote"] == 30 and r["coverage"]["eligible"] == 270
    assert r["coverage"]["eligible_without_close"] == 270 - len(want["gain"]) > 0
    assert m["primary_error_reduction_vs_unchanged"]["mean"] == pytest.approx(np.mean(want["gain"])) and m["primary_error_reduction_vs_unchanged"]["n"] == len(want["gain"])
    assert m["signals_closing_value_points"]["mean"] == pytest.approx(np.mean(want["clv"]))
    assert m["retained_paper_return_per_unit"]["mean"] == pytest.approx(np.mean(want["profit"]))
    t = r["v5_agreement"]
    assert set(t) == {"agreed_minus_largest_v3", "agreed_minus_largest_v4"}
    assert all(x["n_agreed"] == x["n_other"] > 50 and x["p"] <= x["holm_p"] <= 1 for x in t.values())
    assert set(r["v5_agreement_secondary"]) == {"agreed_minus_rest_of_v3", "agreed_minus_rest_of_v4"}


def small(folder, rows):
    J, finals = {k: Journal(folder / k) for k in ("opportunities", "closes", "v3")}, {}
    J["v3"].add("registration", activated_utc="2026-12-26T00:00:00Z")
    for i, r in enumerate(rows):
        g, tip = str(i), r.get("tip", iso(dt.datetime(2027, 1, 4, tzinfo=dt.timezone.utc) + dt.timedelta(hours=8 * i)))
        J["opportunities"].add("first", game_id=g, book="DraftKings", eligible=r.get("eligible", True), reason=r.get("reason"), tip_utc=tip)
        if r.get("eligible", True):
            J["v3"].add("forecast", game_id=g, book="DraftKings", eligible=True, expected_movement=2., open=140., price_over=-110, price_under=-110, signal=True)
            J["v3"].add("price_check", game_id=g, status="retained")
        J["closes"].add("close", game_id=g, book="DraftKings", status="proxy" if r.get("close") else "missing", quote=dict(point=r["close"]) if r.get("close") else None, tip_utc=r.get("close_tip", tip))
        if r.get("final"):
            finals[g] = r["final"]
    return finals


def test_paper_results_do_not_need_a_close(tmp_path):
    f = small(tmp_path, [dict(close=141., final=150.)] * 50 + [dict(final=130.)] * 50 + [dict(close=141.)] * 5)
    m = V.evaluate(tmp_path, f, LATER)["models"]["v3"]
    assert m["signals"] == 105 and m["signals_without_close"] == 50 and m["retained_without_final_score"] == 5
    assert m["retained_paper_return_per_unit"]["n"] == 100 and m["retained_paper_return_per_unit"]["mean"] == pytest.approx((50 * 100 / 110 - 50) / 100)


def test_a_coin_is_not_significant(tmp_path):
    g = np.random.default_rng(0)
    m = V.evaluate(tmp_path, small(tmp_path, [dict(close=140. + g.choice([-1, 1])) for _ in range(300)]), LATER)["models"]["v3"]
    assert m["direction_right_when_line_moved"]["p"] > .05


def test_coverage_keeps_games_without_a_tip_and_drops_games_moved_out(tmp_path):
    f = small(tmp_path, [dict(close=141.)] * 5 + [dict(eligible=False, reason="tip_mismatch", tip=None)] * 5 + [dict(close=141., tip="2027-04-15T01:00:00Z", close_tip="2027-04-16T01:00:00Z")])
    assert V.evaluate(tmp_path, f, LATER)["coverage"]["scheduled_or_listed"] == 10


def test_blinded_and_anchored(tmp_path):
    f = small(tmp_path, [dict(close=141., final=150.)] * 6)
    with pytest.raises(SystemExit, match="blinded"):
        V.evaluate(tmp_path, f)
    published = [(k, str(n), h) for k, (n, h) in heads(tmp_path).items()]
    assert V.evaluate(tmp_path, f, LATER, published)["coverage"]["eligible"] == 6
    p, = (tmp_path / "v3").glob("*.jsonl")
    p.write_bytes(b"".join(p.read_bytes().splitlines(True)[:-3]))
    with pytest.raises(SystemExit, match="published journal hashes"):
        V.evaluate(tmp_path, f, LATER, published)
