"""The April evaluator on an invented season with a known answer. No real journal is opened."""
import datetime as dt

import numpy as np
import pytest

from research_v5.ops import evaluate as V
from research_v5.ops.journal import Journal, iso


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
                if kept:
                    d = s * (finals[gid] - 140)
                    want["profit"].append((100 / 110 if s > 0 else 1.2) if d > 0 else -1 if d < 0 else 0)
    return finals, want


def test_known_answers_and_missing_closes_reported(tmp_path):
    finals, want = season(tmp_path)
    r = V.evaluate(tmp_path, finals)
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
