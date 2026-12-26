"""Rules of the ingestion package.  Small invented games, temporary folders, no network."""
import datetime as dt
import gzip
import json

import pandas as pd
import pytest

from research_v4.pregame.pricing import MODEL_SHA, PRE_SHA, VERSION, digest, seal

from . import bundle, load_states, match, run, schedule, sources as S, tables as T
from .retrospective import simulate

IDS = {"1": "Alpha", "2": "Beta", "3": "Gamma", "4": "Delta"}
SKED = "2026-12-20T09:00:00.000000Z"
CHECKED = dict(torvik="2026-12-25T11:00:00.000000Z", espn={"2026-12-24": "2026-12-25T11:00:01.000000Z"})
STATS = dict(fgm=25., fga=60., tpm=8., tpa=24., ftm=12., fta=16., oreb=10., dreb=25., reb=35., ast=12., stl=6., blk=3., to=12., pf=17., pts=70.)


def game(muid="g1", date="2026-12-10", a="Alpha", h="Beta", played=1, home=None, **k):
    row = dict(season=2027, muid=muid, date=pd.Timestamp(date), game_type="nonconf", neutral=0, team1=a, team2=h, played=played, poss=70., overtimes=0)
    row.update({f"t1_{c}": v for c, v in STATS.items()}, **{f"t2_{c}": v for c, v in dict(STATS, **(home or dict(fgm=26., pts=72.))).items()})
    return {**row, **k}


def event(i="100", tip="2026-12-11T00:00Z", a="1", h="2", status="STATUS_FINAL", score=("70", "72"), **k):
    t = pd.Timestamp(tip)
    return {**dict(id=i, date_utc=tip, time_valid=True, status=status, completed=status == "STATUS_FINAL", period=2, neutral=0, venue_city="Akron", venue_state="OH",
                   note="", away_id=a, home_id=h, away_name=IDS.get(a, "Small College") + " Lions", home_name=IDS.get(h, "Small College") + " Bears",
                   away_score=score[0], home_score=score[1], away_halves=[30., 40.], home_halves=[32., 40.], seen_utc="2026-12-20T09:00:01.000000Z", tip=t,
                   date=t.tz_convert(S.EAST).tz_localize(None).normalize()), **k}


SUMMARY = {"100": dict(completed=True, first_wallclock="2026-12-11T00:08:00Z", last_wallclock="2026-12-11T02:10:00Z", received_utc="2026-12-20T09:00:02.000000Z", box={})}


def make_boxes(g, e, summary=SUMMARY, receipts=None, plays=None, tmp=None):
    return T.boxes(pd.DataFrame(g), SKED, pd.DataFrame(e), summary, IDS, receipts or T.Receipts(tmp), plays=plays or (lambda i: ({}, SKED)))


@pytest.fixture
def ops(tmp_path, monkeypatch):
    from . import lookup
    for m in (S, T, bundle, run, lookup):
        monkeypatch.setattr(m, "OPS", tmp_path)
    monkeypatch.setattr(S, "RAW", tmp_path / "raw")
    return tmp_path


# ----------------------------------------------------------------------------- boxes and receipts
def test_box_row_and_final_clock(tmp_path):
    b, side, report = make_boxes([game()], [event()], tmp=tmp_path / "r.csv")
    r = b.iloc[0]
    assert (r.h1_total, r.h2_total, r.venue_city, r.final_utc) == (62., 80., "Akron", "2026-12-11T02:10:00.000000Z")
    assert r.received_utc == "2026-12-20T09:00:02.000000Z"            # the last download that contributed
    assert side.final_source[0] == "espn_last_play_wallclock" and T.coverage(report, "2026-12-16") == (1, [])


def test_final_clock_fallbacks():
    date, tip = pd.Timestamp("2026-12-10"), T.ts("2026-12-11T00:00Z")
    clock = lambda s, got: T.final_clock(s, date, T.ts(got), tip)
    assert clock(None, "2026-12-11T09:00Z") == ("2026-12-11T09:00:00.000000Z", "first_seen_final_here")
    late = clock(None, "2026-12-20T09:00Z")
    assert late == ("2026-12-12T04:59:59.000000Z", "bound_end_of_next_day")
    wild = dict(first_wallclock="2026-12-10T19:00:00Z", last_wallclock="2026-12-11T19:59:00Z")
    assert clock(wild, "2026-12-20T09:00Z") == late                   # a clock that starts five hours before the tip is not believed


def test_receipts_keep_the_first_time_and_renew_on_change(tmp_path):
    r = T.Receipts(tmp_path / "r.csv")
    assert r.get("box", "a", dict(x=1), "t1") == "t1" and r.get("box", "a", dict(x=1), "t2") == "t1"
    r.save()
    r = T.Receipts(tmp_path / "r.csv")
    assert r.get("box", "a", dict(x=1), "t3") == "t1" and r.get("box", "a", dict(x=2), "t4") == "t4" and r.get("box", "a", dict(x=1), "t5") == "t5"


def test_missing_game_closes_the_day(tmp_path):
    e = [event(), event("200", a="3", h="4")]
    _, _, report = make_boxes([game()], e, tmp=tmp_path / "r.csv")
    expected, bad = T.coverage(report, "2026-12-10")
    assert expected == 2 and "missing_in_torvik" in bad[0]
    assert T.coverage(report, "2026-12-09") == (0, [])                 # an earlier cutoff is not affected
    _, _, report = make_boxes([game(), game("g2", a="Gamma", h="Delta")], [event(), event("200", a="3", h="4", status="STATUS_IN_PROGRESS")], tmp=tmp_path / "r.csv")
    assert any("pending" in x for x in T.coverage(report, "2026-12-10")[1])
    _, _, report = make_boxes([game()], [event(score=("70", "73"))], tmp=tmp_path / "r.csv")
    assert "score_conflicts" in T.coverage(report, "2026-12-10")[1][0]


def lines(**home):
    good = {k: int(STATS[k]) for k in ("fgm", "fga", "tpm", "tpa", "ftm", "fta", "pts")}
    return {"1": good, "2": {**good, "fgm": 26, "fga": 61, "pts": 72, **home}}


def test_play_by_play_correction_is_narrow(tmp_path):
    short = [game(home=dict(pts=72.))]                                # box says 25 made, the score needs 26
    def report(plays, g=short):
        b, _, r = make_boxes(g, [event()], plays=lambda i: (plays, "2026-12-20T10:00:00.000000Z"), tmp=tmp_path / "none.csv")
        return b, r
    b, r = report(lines())
    assert (b.t2_fgm[0], b.t2_fga[0], b.t1_fgm[0]) == (26., 61., 25.) and T.coverage(r, "2026-12-10") == (1, [])
    assert [(c["field"], c["old"], c["new"]) for c in r["corrected"]] == [("t2_fgm", 25., 26.), ("t2_fga", 60., 61.)]
    assert b.received_utc[0] == "2026-12-20T10:00:00.000000Z"
    for plays in (lines(pts=71), lines(ftm=11), lines(fga=60), lines(fgm=27, fga=62, pts=74), {"2": lines()["2"]}, {}):
        b, r = report(plays)
        assert not r["corrected"] and b.t2_fgm[0] == 25. and "does not add up" in T.coverage(r, "2026-12-10")[1][0]
    b, r = report(lines(), [game(home=dict(fgm=26., fga=61., pts=72., dreb=80.))])     # invalid for another reason: never touched
    assert not r["corrected"] and T.coverage(r, "2026-12-10")[1]
    assert not report(lines(fgm=27, fga=62), [game()])[1]["incoherent"]                # a coherent box is never compared
    path = tmp_path / "c.jsonl"
    fixed = report(lines())[1]["corrected"]
    assert T.log_corrections(fixed, path) == 2 and T.log_corrections(fixed, path) == 0 and len(path.read_text().splitlines()) == 2


# ----------------------------------------------------------------------------- schedule
def test_schedule_abstentions(tmp_path):
    day = "2026-12-28"
    up = lambda m, a, h, **k: game(m, day, a, h, played=0, t1_pts=float("nan"), **k)
    tip = "2026-12-29T00:00Z"
    ev = lambda i, a, h, **k: event(i, k.pop("tip", tip), a, h, k.pop("status", "STATUS_SCHEDULED"), **k)
    def one(g, e):
        s = T.schedule(pd.DataFrame(g or [up("zz", "X", "Y", ) | dict(date=pd.Timestamp("2026-11-01"))]), SKED, pd.DataFrame(e), IDS, T.Receipts(tmp_path / "none"), day, day)
        return s
    r = one([up("g", "Alpha", "Beta")], [ev("7", "1", "2")]).iloc[0]
    assert (r.game_id, r.team1, r.tip_utc, r.game_type, r.detail) == ("7", "Alpha", "2026-12-29T00:00:00.000000Z", "nonconf", "")
    assert len(one([], [ev("7", "99", "2")])) == 0                     # not Division I
    r = one([], [ev("7", "-1", "2", away_name="TBD")]).iloc[0]
    assert r.team1 is None and "opponent not known" in r.detail
    r = one([up("g", "Alpha", "Beta")], [ev("7", "1", "2", time_valid=False)]).iloc[0]
    assert r.tip_utc is None and r.tip_known is None and "tip time not set" in r.detail
    r = one([up("g", "Alpha", "Beta")], [ev("7", "1", "2", tip="2026-12-29T04:59Z")]).iloc[0]
    assert r.tip_utc == "2026-12-29T04:59:00.000000Z" and r.detail == ""                # a midnight tip in Hawaii, as ESPN writes it
    late = T.schedule(pd.DataFrame([up("g", "Alpha", "Beta")]), SKED, pd.DataFrame([ev("7", "1", "2", tip="2026-12-29T05:30Z")]), IDS, T.Receipts(tmp_path / "none"),
                      day, "2026-12-29").iloc[0]
    assert late.tip_utc is None and late.tip_known and "date conflict" in late.detail   # after midnight: the two sources name different days
    r = one([up("g", "Alpha", "Beta")], [ev("7", "1", "2", venue_city=None)]).iloc[0]
    assert "venue not known" in r.detail
    r = one([up("g", "Alpha", "Beta")], [ev("7", "1", "2", status="STATUS_POSTPONED")])
    assert set(r.scheduled) == {True, False} and "no ESPN event" in set(r.detail)
    r = one([up("g", "Beta", "Alpha")], [ev("7", "1", "2")]).iloc[0]
    assert r.neutral != r.neutral and "home team conflict" in r.detail
    r = one([up("g", "Beta", "Alpha", neutral=1)], [ev("7", "1", "2", neutral=1)]).iloc[0]
    assert (r.team1, r.team2, r.detail) == ("Beta", "Alpha", "")       # Torvik's order is the trained one
    s = one([up("g", "Alpha", "Beta"), up("h", "Alpha", "Gamma")], [ev("7", "1", "2"), ev("8", "1", "3")])
    assert s.team1.isna().all() and s.detail.str.contains("twice").all()


# ----------------------------------------------------------------------------- identity
def write_identity(ops, games):
    names = {"alpha": "Alpha", "beta": "Beta", "gamma": "Gamma", "alf": "Alpha"}
    base = dict(muid="m", date="2026-12-28", tip_utc="2026-12-29T00:00:00Z", team1="Alpha", team2="Beta", neutral=False, scheduled=True)
    (ops / "identity.json").write_text(json.dumps(dict(names=names, games=[{**base, **g} for g in games])))


def test_match(ops):
    write_identity(ops, [dict(game_id="1")])
    m = match("Alpha", "beta", "2026-12-29T00:30:00Z")
    assert (m["game_id"], m["flipped"], m["neutral_flip"], m["team1"], m["tip_utc"]) == ("1", False, False, "Alpha", "2026-12-29T00:00:00Z")
    assert match("alf", "beta", "2026-12-28T17:00:00Z")["game_id"] == "1"          # alias, same Eastern date
    assert match("beta", "alpha", "2026-12-29T00:00:00Z")["flipped"] is True
    assert match("alpha", "beta", "2026-12-29T05:30:00Z")["game_id"] == "1"        # next Eastern date, within 6 hours
    assert match("alpha", "beta", "2026-12-29T17:00:00Z") is None
    assert match("alphas", "beta", "2026-12-29T00:00:00Z") is None                 # similar is not equal
    assert match("alpha", "gamma", "2026-12-29T00:00:00Z") is None
    assert len(schedule()) == 1


def test_match_neutral_ambiguous_and_reload(ops):
    write_identity(ops, [dict(game_id="1", neutral=True)])
    m = match("beta", "alpha", "2026-12-29T00:00:00Z")
    assert m["flipped"] is False and m["neutral_flip"] is True
    write_identity(ops, [dict(game_id="1"), dict(game_id="2")])                    # also proves that a changed file is read again
    assert match("alpha", "beta", "2026-12-29T00:00:00Z") is None
    write_identity(ops, [dict(game_id="1", scheduled=False), dict(game_id="2", tip_utc=None), dict(game_id="torvik:x")])
    m = match("alpha", "beta", "2026-12-28T20:00:00Z")
    assert m["game_id"] == "2" and m["tip_utc"] is None
    assert [g["game_id"] for g in schedule()] == ["2"]


def test_every_propline_spelling_seen_so_far_has_one_team():
    seen = "american university,app state,california baptist,charlotte 49ers,east texas a m,fau,fiu,grambling,iu indianapolis,kansas city,long island university," \
           "loyola maryland,lsu new orleans,mcneese,miami fl,miami oh,mount st marys,nc state,nicholls,ole miss,omaha,queens university,saint josephs,saint marys," \
           "sam houston,se louisiana,seattle u,south carolina upstate,southern miss,st johns,st thomas,texas a m corpus christi,texas am,the citadel,ualbany,uconn,uic," \
           "ul monroe,ut martin,utrgv,west florida,west georgia,william mary".split(",")
    from src.integrity.quotes import norm_team
    ids = S.team_ids()
    names, ambiguous = run.name_map(set(ids.values()), pd.DataFrame(columns=["away_id", "home_id", "away_name", "home_name"]), ids)
    assert not ambiguous
    assert {n for n in seen if norm_team(n) not in names} == set()
    assert (names[norm_team("miami fl")], names[norm_team("miami oh")], names[norm_team("se louisiana")]) == ("Miami FL", "Miami OH", "Southeastern Louisiana")


# ----------------------------------------------------------------------------- states
def state(at, game="1", status="ready", reason="", tip="2026-12-29T00:00:00+00:00", **k):
    m = dict(simulation=False)
    return seal(dict(game_id=game, simulation=False, status=status, reason=reason, asof=at, tip_utc=tip, model_sha256=MODEL_SHA, pre_model_sha256=PRE_SHA,
                     model_version=VERSION, manifest=m, manifest_sha256=digest(m), **k))


def save(ops, name, *states, slate="2026-12-28"):
    p = ops / "states" / slate / f"{name}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(s) + "\n" for s in states))


def test_load_states_never_looks_ahead(ops):
    early, late = "2026-12-26T10:00:00+00:00", "2026-12-27T10:00:00+00:00"
    save(ops, "20261226T095900Z", state(early))
    save(ops, "20261227T095900Z", state(late))
    at = lambda t: {g: s["asof"] for g, s in load_states("2026-12-28", t).items()}
    assert at("2026-12-26T09:59:59Z") == {} and at(early) == {}          # strictly earlier
    assert at("2026-12-26T10:00:01Z") == at(late) == {"1": early}
    assert at("2026-12-27T10:00:01Z") == {"1": late}
    save(ops, "20261228T095900Z", dict(state("2026-12-28T10:00:00+00:00"), pre_model=1.))      # changed after sealing
    assert at("2026-12-28T12:00:00Z") == {"1": late}


def test_load_states_withdraws_only_for_a_reason(ops):
    save(ops, "20261226T095900Z", state("2026-12-26T10:00:00+00:00"), state("2026-12-26T10:00:00+00:00", "2"), state("2026-12-26T10:00:00+00:00", "3"))
    save(ops, "20261228T155900Z", state("2026-12-28T16:00:00+00:00", status="abstain", reason="missing team, identity or venue"),
         state("2026-12-28T16:00:00+00:00", "2"))                       # game 3 left the slate
    assert set(load_states("2026-12-28", "2026-12-28T17:00:00Z")) == {"2"}
    save(ops, "20261229T010000Z", state("2026-12-29T01:00:00+00:00", "2", "abstain", "started or tip date mismatch"))
    assert set(load_states("2026-12-28", "2026-12-29T02:00:00Z")) == {"2"}             # it had simply started


# ----------------------------------------------------------------------------- revisions
def test_no_new_revision_when_nothing_changed(ops, monkeypatch):
    clock = [dt.datetime(2026, 12, 25, 11, tzinfo=S.UTC)]
    monkeypatch.setattr(S, "now", lambda: clock[0])
    monkeypatch.setattr(bundle, "now", lambda: clock[0])
    def publish(folder, slate):
        save(ops, folder.name, state(S.iso(clock[0])), slate=slate)
        return ops / "states" / slate / f"{folder.name}.jsonl", [state(S.iso(clock[0]))], ""
    monkeypatch.setattr(bundle, "publish_states", publish)
    b, _, report = make_boxes([game()], [event()], tmp=ops / "r.csv")
    sched = T.schedule(pd.DataFrame([game("u", "2026-12-28", played=0)]), SKED, pd.DataFrame([event("7", "2026-12-29T00:00Z", status="STATUS_SCHEDULED")]), IDS,
                       T.Receipts(ops / "none"), "2026-12-28", "2026-12-28")
    rating = pd.DataFrame([(2027, t, pd.Timestamp("2026-12-23"), 100., 100., 68., "2026-12-24T10:24:00Z") for t in ("Alpha", "Beta")], columns=T.RATINGS)
    code, rows = bundle.put(pd.DataFrame(dict(x=[1])))
    hist = dict(sha256=code, rows=rows, source="h", received_utc=SKED)
    def go(sched=sched, box=b, report=report):
        clock[0] += dt.timedelta(hours=1)
        return run.build_slate("2026-12-28", sched, run.slate_inputs("2026-12-28", sched, box, rating, report, hist, CHECKED))
    assert go()["action"] == "sealed" and go()["action"] == "unchanged"
    assert go(box=b.assign(received_utc="2026-12-24T00:00:00Z"))["action"] == "unchanged"      # only a new receipt of the same facts
    assert go(sched.assign(tip_utc="2026-12-29T01:00:00Z"))["action"] == "sealed"
    assert len(bundle.revisions("2026-12-28")) == 2 and len(list((ops / "store").glob("*.parquet"))) == 5     # history, boxes, ratings once; schedule twice
    folder = bundle.revisions("2026-12-28")[0]
    (folder / "boxes.parquet").unlink()
    assert bundle.file_sha(bundle.materialise(folder) / "boxes.parquet") == json.loads((folder / "manifest.json").read_text())["files"]["boxes"]["sha256"]
    blocked = go(report=dict(report, missing_in_torvik=[dict(date="2026-12-20", game="x")]))
    assert blocked["action"] == "blocked" and len(bundle.revisions("2026-12-28")) == 2


def test_too_early_to_build(ops, monkeypatch):
    monkeypatch.setattr(S, "now", lambda: dt.datetime(2026, 12, 25, 4, 59, tzinfo=S.UTC))      # still 24 December in the East
    b, _, report = make_boxes([game()], [event()], tmp=ops / "r.csv")
    none = pd.DataFrame(columns=T.RATINGS)
    sched = pd.DataFrame(columns=T.SCHEDULE)
    bad = run.slate_inputs("2026-12-28", sched, b, none, report, dict(sha256="", rows=0, source="", received_utc=SKED), CHECKED)[2]
    assert bad == ["cannot be built before 2026-12-25", "no clean ratings copy"]


def test_a_day_without_games_must_still_be_read_after_it_ended(ops, monkeypatch):
    monkeypatch.setattr(S, "now", lambda: dt.datetime(2026, 12, 26, 11, tzinfo=S.UTC))
    b, _, report = make_boxes([game()], [event()], tmp=ops / "r.csv")
    hist = dict(sha256="", rows=0, source="", received_utc=SKED)
    rating = pd.DataFrame([(2027, "Alpha", pd.Timestamp("2026-12-23"), 100., 100., 68., "2026-12-24T10:24:00Z")], columns=T.RATINGS)
    def go(torvik, espn):
        tables, _, bad, _ = run.slate_inputs("2026-12-29", pd.DataFrame(columns=T.SCHEDULE), b, rating, report, hist, dict(torvik=torvik, espn={"2026-12-25": espn}))
        return tables["boxes"][2], bad
    before, after = "2026-12-25T22:00:00.000000Z", "2026-12-26T10:59:00.000000Z"
    assert go(after, after) == (after, [])                              # not 20 December, when the only box last changed
    assert "2026-12-25" in go(after, before)[1][0] and "Torvik" in go(before, after)[1][0]


# ----------------------------------------------------------------------------- the contract itself, on real past seasons
@pytest.fixture(scope="module")
def past():
    from research_v3.openers import data
    g = data.raw()
    day = pd.Timestamp("2025-11-20")
    now = g[(g.season == 2026) & (g.date < day)]
    box = now.assign(final_utc=[f"{(d + T.DAY).date()}T03:00:00Z" for d in now.date], received_utc=None)
    k = ["adjoe", "adjde", "adjt"]
    rating = pd.concat([now[["season", f"team{i}", f"t{i}_tm_asof", *[f"t{i}_tm_{x}" for x in k]]].set_axis(["season", "team", "rated", *k], axis=1) for i in (1, 2)])
    s = g[g.date == day].head(12).copy()
    s["game_id"], s["tip_utc"] = s.muid, "2025-11-21T00:00:00Z"
    return s, box, rating, g[g.season < 2026][T.HISTORY]


def test_contract_rejects_missing_box_and_late_receipts(past, tmp_path, monkeypatch):
    s, box, rating, hist = past
    good = simulate("2025-11-20", s, box, rating, hist)
    assert any(x["status"] == "ready" for x in good) and bundle.outcome(good) == ""
    real = bundle.seal
    def tampered(change):
        monkeypatch.setattr(bundle, "seal", lambda root, tables, **k: change(root, tables, k))
        out = simulate("2025-11-20", s, box, rating, hist)
        assert all(x["status"] == "abstain" for x in out)
        return bundle.outcome(out)
    assert "coverage gap" in tampered(lambda r, t, k: real(r, {**t, "boxes": (t["boxes"][0].iloc[1:], *t["boxes"][1:])}, **k))
    after = "2025-11-19T13:50:00Z"                                    # five minutes after the seal
    assert "late snapshot" in tampered(lambda r, t, k: real(r, {**t, "boxes": (*t["boxes"][:2], after)}, **k))
    def late_row(r, t, k):
        f = t["ratings"][0].copy()
        f.iloc[0, f.columns.get_loc("received_utc")] = after
        return real(r, {**t, "ratings": (f, *t["ratings"][1:])}, **k)
    assert "rows after receipt" in tampered(late_row)
    assert "wrong manifest or clock domain" in tampered(lambda r, t, k: real(r, t, **{**k, "simulation": False}))


def test_refused_revision_does_not_displace_ready_states(ops, monkeypatch):
    import research_v4.pregame.__main__ as m
    save(ops, "20261226T000000Z", state("2026-12-26T00:01:00+00:00"))
    bad = state("2026-12-27T00:01:00+00:00", status="abstain", reason="ValueError D1 box coverage gap")
    def publish(folder, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(bad) + "\n")
    monkeypatch.setattr(m, "publish", publish)
    path, _, refused = bundle.publish_states(ops / "bundles/2026-12-28/20261227T000000Z", "2026-12-28", ops)
    assert refused and path.parent.parent.name == "rejected" and set(load_states("2026-12-28", "2026-12-28T00:00:00Z")) == {"1"}


# ----------------------------------------------------------------------------- ratings and weights
def team_file(shift=0.):
    return json.dumps([[1, f"T{i}", "", "", 100. + shift, "", 100., "", .5] + [0] * 35 + [68.] for i in range(310)]).encode()


def test_ratings_copy_only_in_the_clean_window(ops, monkeypatch):
    monkeypatch.setattr(S, "FWD", ops / "forward")
    monkeypatch.setattr(T, "FWD", ops / "forward")
    events = pd.DataFrame([event("9", "2026-12-28T17:00Z", status="STATUS_SCHEDULED"), event("8", "2026-12-28T00:00Z")])
    at = lambda h, m=0: dt.datetime(2026, 12, 28, h, m, tzinfo=S.UTC)
    calls = []
    monkeypatch.setattr(S, "http", lambda url: calls.append(url) or (200, team_file(), {}, at(10, 20)))
    assert "outside" in run.save_ratings(at(9, 59), events) and "outside" in run.save_ratings(at(17, 0), events) and not calls
    assert run.save_ratings(at(10, 19), events) == "saved today's copy"
    assert run.save_ratings(at(11, 19), events) == "today's copy is held" and len(calls) == 1
    (day, (path, receipt)), = T.rating_copies().items()
    assert (day, receipt) == (pd.Timestamp("2026-12-27"), pd.Timestamp("2026-12-28T10:20Z"))
    r = T.ratings("2026-12-28")
    assert len(r) == 310 and set(r.received_utc) == {"2026-12-28T10:20:00.000000Z"}
    tomorrow = events.assign(date=events.date + T.DAY, tip=events.tip + T.DAY)
    assert "has not moved" in run.save_ratings(at(10, 19) + dt.timedelta(1), tomorrow)
    assert T.missing_days(T.rating_copies(), "2026-12-30") == ["2026-12-29"]


def test_afternoon_copy_counts_only_when_marked(tmp_path):
    for name in ("20261210T1700Z.json.gz", "20261211T1700Z.pretip.json.gz"):
        (tmp_path / name).write_bytes(gzip.compress(team_file(), mtime=0))
    copies = T.rating_copies([tmp_path])
    assert list(copies) == [pd.Timestamp("2026-12-10")]
    assert copies[pd.Timestamp("2026-12-10")][1] == pd.Timestamp("2026-12-11T17:05Z")          # no write time inside: five minutes after the stamp


@pytest.mark.parametrize("evening,morning", [
    ("2026-12-26T00:24Z", "2026-12-26T10:00Z"),  # holiday, EST
    ("2027-03-22T03:59Z", "2027-03-22T09:00Z"),  # EDT
])
def test_no_games_does_not_open_tomorrows_window(ops, monkeypatch, evening, morning):
    monkeypatch.setattr(S, "FWD", ops / "forward")
    monkeypatch.setattr(T, "FWD", ops / "forward")
    night, start = map(pd.Timestamp, (evening, morning))
    events = pd.DataFrame([event("7", (start + 2 * T.DAY).isoformat(), status="STATUS_SCHEDULED")])
    calls = []
    monkeypatch.setattr(S, "http", lambda url: calls.append(url) or (200, team_file(), {}, start))
    assert "outside" in run.save_ratings(night, events)
    assert "outside" in run.save_ratings(start - pd.Timedelta(minutes=1), events)
    assert calls == []
    assert run.save_ratings(start, events) == "saved today's copy"
    assert len(calls) == 1


def test_bad_copy_is_preserved_but_cannot_block_a_clean_replacement(ops, monkeypatch):
    monkeypatch.setattr(S, "FWD", ops / "forward")
    monkeypatch.setattr(T, "FWD", ops / "forward")
    folder = ops / "ratings"
    folder.mkdir()
    night = pd.Timestamp("2026-12-26T00:24:17Z")
    bad = folder / "20261226T0024Z.json.gz"
    original = gzip.compress(team_file(), mtime=int(night.timestamp()))
    bad.write_bytes(original)
    assert T.rating_copies() == {}
    start = pd.Timestamp("2026-12-26T10:10Z")
    events = pd.DataFrame([event("7", "2026-12-28T21:00Z", status="STATUS_SCHEDULED")])
    monkeypatch.setattr(S, "http", lambda url: (200, team_file(1.), {}, start))
    assert run.save_ratings(start, events) == "saved today's copy"
    assert run.save_ratings(start + pd.Timedelta(minutes=1), events) == "today's copy is held"
    assert bad.read_bytes() == original
    (day, (path, receipt)), = T.rating_copies().items()
    assert (day, receipt) == (pd.Timestamp("2026-12-25"), start)
    assert path.endswith("20261226T1010Z.json.gz")
    assert len(list(folder.glob("*.json.gz"))) == 2


def test_download_crossing_cutoff_is_not_saved(ops, monkeypatch):
    monkeypatch.setattr(T, "FWD", ops / "forward")
    events = pd.DataFrame([event("7", "2026-12-28T17:00Z", status="STATUS_SCHEDULED")])
    monkeypatch.setattr(S, "http", lambda url: (200, team_file(), {}, pd.Timestamp("2026-12-28T17:00Z")))
    assert "outside" in run.save_ratings(pd.Timestamp("2026-12-28T16:59Z"), events)
    assert T.rating_copies() == {}


def test_repeat_pass_still_reports_a_refused_revision(ops, monkeypatch):
    bad = ops / "rejected/2026-12-28/20261226T002418Z.jsonl"
    bad.parent.mkdir(parents=True)
    reason = "ValueError impossible rating vintage"
    bad.write_text(json.dumps({"status": "abstain", "reason": reason}) + "\n")
    monkeypatch.setattr(run, "newest", lambda slate: (bad.with_suffix(""), {"input_key": "same"}, bad))
    result = run.build_slate("2026-12-28", pd.DataFrame(columns=["tip_utc"]), ({}, "same", [], {}))
    assert result["action"] == "rejected" and result["refused"] == reason


def small_slate(monkeypatch, received, published):
    """build_slate with everything but its clock and its retry rule replaced."""
    monkeypatch.setattr(run, "newest", lambda slate: (None, {}, None))
    sealed = []
    monkeypatch.setattr(bundle, "seal", lambda root, tables, **k: sealed.append(S.now()) or root / "20261226T100502Z")
    def publish(folder, slate):
        path = run.OPS / "states" / slate / "x.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(published) + "\n")
        return path, [published], bundle.outcome([published])
    monkeypatch.setattr(bundle, "publish_states", publish)
    monkeypatch.setattr(bundle, "materialise", lambda folder: folder)
    tables = {k: (pd.DataFrame(dict(rated=[pd.Timestamp("2026-12-25")])), "", S.iso(received)) for k in ("schedule", "boxes", "ratings", "history")}
    return sealed, (tables, "key", [], dict(cutoff=pd.Timestamp("2026-12-25"), expected=1, corrected=[]))


def test_nothing_is_sealed_before_the_rounded_up_ratings_receipt(ops, monkeypatch):
    receipt = S.now() + dt.timedelta(seconds=.4)
    sealed, inputs = small_slate(monkeypatch, receipt, dict(status="ready", reason=""))
    assert run.build_slate("2026-12-29", pd.DataFrame(columns=["tip_utc"]), inputs)["action"] == "sealed"
    assert sealed[0] >= receipt


@pytest.mark.parametrize("reason,again", [("ValueError late snapshot", True), ("OSError disk", True), ("ValueError impossible rating vintage", False)])
def test_a_refusal_over_the_clock_is_tried_again_and_one_over_the_facts_is_not(ops, monkeypatch, reason, again):
    sealed, inputs = small_slate(monkeypatch, S.now(), dict(status="ready", reason=""))
    old = ops / "rejected/2026-12-29/20261226T100500Z.jsonl"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps(dict(status="abstain", reason=reason)) + "\n")
    monkeypatch.setattr(run, "newest", lambda slate: (old.with_suffix(""), {"input_key": "key"}, old))
    got = run.build_slate("2026-12-29", pd.DataFrame(columns=["tip_utc"]), inputs)
    assert (got["action"], bool(sealed)) == (("sealed", True) if again else ("rejected", False))


def test_copies_from_before_five_eastern_are_set_aside_in_winter_and_summer(tmp_path):
    good = gzip.compress(team_file(), mtime=int(pd.Timestamp("2027-03-21T10:00:30Z").timestamp()))
    (tmp_path / "20270321T1000Z.json.gz").write_bytes(good)
    (tmp_path / "20261227T0455Z.json.gz").write_bytes(gzip.compress(team_file(), mtime=int(pd.Timestamp("2026-12-27T05:01Z").timestamp())))
    (tmp_path / "20261227T0959Z.json.gz").write_bytes(good)                      # 4:59 AM Eastern in winter
    (tmp_path / "20270322T0859Z.json.gz").write_bytes(good)                      # 4:59 AM Eastern in summer
    aside = []
    assert list(T.rating_copies([tmp_path], excluded=aside)) == [pd.Timestamp("2027-03-20")]
    assert aside == ["20261227T0455Z.json.gz", "20261227T0959Z.json.gz", "20270322T0859Z.json.gz"]


def test_frozen_weights_come_back_only_if_intact(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "ROOT", tmp_path)
    monkeypatch.setattr(bundle, "OPS", tmp_path / "ops")
    monkeypatch.setattr(bundle, "FROZEN", {"openers/x.json": bundle.sha256(b"weights").hexdigest()})
    kept = tmp_path / "ops/frozen/x.json"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"weights")
    bundle.frozen_weights()
    assert (tmp_path / "work3/openers/x.json").read_bytes() == b"weights"
    (tmp_path / "work3/openers/x.json").write_bytes(b"other")
    with pytest.raises(RuntimeError):
        bundle.frozen_weights()
