from .build import projections

OLD = dict(action="rejected", scheduled=11, ready=11, abstentions={}, newest_revision=dict(name="b", games=11, ready=0, refused="ValueError impossible rating vintage"))
LATER = dict(action="later", scheduled=42, ready=0, abstentions={"cannot be built before 2026-12-27": 42}, newest_revision=None)


def good(n=11, ready=11, **k):
    return dict(dict(action="sealed", scheduled=n, ready=ready, abstentions={}, newest_revision=dict(name="a", games=n, ready=ready, refused="")), **k)


def test_a_refused_newest_revision_is_shown_although_older_states_still_serve():
    _, state, text = projections({"2026-12-28": OLD, "2026-12-30": LATER})
    assert state == "bad" and "11 of 11 games ready, from an older revision" in text and "impossible rating vintage" in text and "12-30" not in text


def test_a_slate_without_any_ready_game_is_not_left_out():
    none = dict(OLD, scheduled=56, ready=0)
    _, state, text = projections({"2026-12-28": good(), "2026-12-29": none})
    assert state == "bad" and "12-29: 0 of 56 games ready" in text and "older" not in text


def test_normal_slates_and_reasons():
    assert projections({"2026-12-28": good(), "2026-12-30": LATER}) == ("Projections", "ok", "12-28: 11 of 11 games ready")
    assert "54 of 56 games ready (2: venue not known)" in projections({"2026-12-29": good(56, 54, abstentions={"venue not known": 2})})[2]
    assert projections({"2026-12-30": LATER})[1:] == ("wait", "no slate can be built yet")
