"""Quote validation, independent grading, records, store, monitoring and the hub's audit block."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from integrity import clv, grading as G, health, live, quotes as Q, records as R, store  # noqa: E402

FROZEN = {"frozen/v1": "e879407c6b231d2a920ccd5279a240c1576acd2946e03a963640d00101856412", "frozen/spread_v1": "e42513b7ce26e1a690024254f1e6ef051f12acd70709e9d188d224540dd42acb"}
FIX = Path(__file__).parent / "fixtures/december_sign_flips.csv"
SCHED = pd.DataFrame([dict(gid="ButlerGeorgia Tech12-19", date="2026-12-19", away="Butler", home="Georgia Tech", tip_utc="2026-12-19T20:00:00Z", neutral=1, espn_id="1"),
                      dict(gid="George WashingtonUtah St.12-21", date="2026-12-21", away="George Washington", home="Utah St.", tip_utc="2026-12-21T23:30:00Z", neutral=1, espn_id="2"),
                      dict(gid="AlabamaSouth Florida12-16", date="2026-12-16", away="Alabama", home="South Florida", tip_utc="2026-12-17T00:00:00Z", neutral=0, espn_id="3")])


def raw(rows):
    """rows: (minute, book, market, point, price1, price2[, extra dict]) for an invented Butler at Georgia Tech feed."""
    out = []
    t0 = pd.Timestamp("2026-12-19T10:00:00Z")
    for r in rows:
        t = (t0 + pd.Timedelta(minutes=r[0])).strftime("%Y-%m-%dT%H:%M:%SZ")
        d = dict(obs_ts_utc=t, pl_event=1, away="butler", home="georgia tech", commence_utc="2026-12-19T20:00:00Z", book=r[1], market=r[2], point=r[3], price1=r[4], price2=r[5], book_ts_utc=t)
        d.update(r[6] if len(r) > 6 else {})
        out.append(d)
    return pd.DataFrame(out)


def judge(frame, **kw):
    ev = frame.drop_duplicates("pl_event")[["pl_event", "away", "home", "commence_utc"]]
    f = frame.assign(raw_file="fixture", raw_row=range(2, len(frame) + 2))
    return Q.validate(Q.orient(f, Q.match_events(ev, SCHED)), **kw)


BOOKS = [("DraftKings", -7.5), ("BetMGM", -7.5), ("Pinnacle", -7.0)]


# ---------------------------------------------------------------- the December incidents, permanent
@pytest.fixture(scope="module")
def december():
    return judge(pd.read_csv(FIX))


def test_butler_georgia_tech_flip_is_invalid_and_entry_moves_on(december):
    q = december[(december.gid == "ButlerGeorgia Tech12-19") & (december.book == "FanDuel")]
    bad = q[q.status == "INVALID"]
    assert list(bad.obs_ts_utc) == ["2026-12-18T21:12:00Z"] and set(bad.reasons) == {"SPREAD_SIGN_REVERSED"}
    assert bad.raw_point.iloc[0] == 9.5                                    # the feed's own number is kept
    e = Q.select_entry(q, "2026-12-15T10:23:43Z", "2026-12-19T20:00:00Z")
    assert e["basis"] == "SUBSTITUTED_NEXT_VALID"
    assert R.own_line("spread", "away", e["original"].point) == 9.5 and R.own_line("spread", "away", e["verified"].point) == -9.5
    assert e["verified"].obs_ts_utc == "2026-12-18T21:18:00Z"
    assert G.grade("spread", "away", 9.5, -110, 76, 68)[0] == "W"           # what the ledger recorded
    assert G.grade("spread", "away", -9.5, -110, 76, 68) == ("L", -1.0)     # what the real line gives


def test_george_washington_utah_state_flip(december):
    q = december[(december.gid == "George WashingtonUtah St.12-21") & (december.book == "FanDuel")]
    assert list(q[q.status == "INVALID"].obs_ts_utc) == ["2026-12-20T20:50:00Z", "2026-12-20T20:52:00Z"]
    e = Q.select_entry(q, "2026-12-17T10:24:03Z", "2026-12-21T23:30:00Z")
    assert R.own_line("spread", "away", e["original"].point) == -9.5 and R.own_line("spread", "away", e["verified"].point) == 8.5


def test_live_pass_holds_a_flipped_opener_when_a_projection_disagrees():
    first = pd.read_csv(FIX).query("book == 'FanDuel'").groupby("pl_event").head(1)
    q = judge(first, retrospective=False, projections=pd.Series({"ButlerGeorgia Tech12-19": 7.9, "George WashingtonUtah St.12-21": -9.0}))
    assert set(q.status) == {"QUARANTINED"} and set(q.reasons) == {"SIGN_DISAGREES_WITH_PROJECTION"}


def test_similar_names_never_match_the_wrong_event():
    ev = pd.DataFrame([dict(pl_event=9, away="alabama state", home="west florida", commence_utc="2026-12-17T00:00:00Z")])
    assert Q.match_events(ev, SCHED)["match"].tolist() == ["unmatched"]
    ev = pd.DataFrame([dict(pl_event=9, away="alabama", home="south florida", commence_utc="2026-12-17T00:00:00Z")])
    assert Q.match_events(ev, SCHED).gid.tolist() == ["AlabamaSouth Florida12-16"]


# ---------------------------------------------------------------- validation rules
def test_neutral_site_swap_flips_spread_and_prices_but_not_totals():
    f = raw([(0, "FanDuel", "spread", -7.5, -118, -104), (0, "FanDuel", "total", 150.5, -112, -108)]).assign(away="georgia tech", home="butler")
    q = judge(f)
    s, t = q[q.market == "spread"].iloc[0], q[q.market == "total"].iloc[0]
    assert (s.point, s.price1, s.price2, bool(s.swapped)) == (7.5, -104, -118, True)          # Georgia Tech is the schedule's home team
    assert (t.point, t.price1, t.price2) == (150.5, -112, -108)
    assert R.own_line("spread", "away", s.point) == -7.5 and R.own_price("spread", "away", s) == -118


def test_contemporaneous_reversal_against_two_books_is_invalid():
    q = judge(raw([(0, b, "spread", p, -110, -110) for b, p in BOOKS] + [(0, "FanDuel", "spread", 7.5, -110, -110)]))
    assert q.set_index("book").status.to_dict() == {"DraftKings": "VALID", "BetMGM": "VALID", "Pinnacle": "VALID", "FanDuel": "INVALID"}


def test_a_genuine_outlier_stays_valid_and_is_flagged():
    q = judge(raw([(0, b, "spread", p, -110, -110) for b, p in BOOKS] + [(0, "FanDuel", "spread", -4.5, -110, -110)]))
    f = q[q.book == "FanDuel"].iloc[0]
    assert f.status == "VALID" and "MARKET_OUTLIER" in f["flags"]


def test_small_line_crossing_pickem_is_not_a_reversal():
    q = judge(raw([(0, b, "spread", -1.5, -110, -110) for b, _ in BOOKS] + [(0, "FanDuel", "spread", 1.5, -110, -110)]))
    assert set(q.status) == {"VALID"}


def test_one_book_disagreement_is_cleared_when_the_others_follow():
    q = judge(raw([(0, "DraftKings", "spread", 1.5, -110, -110), (0, "FanDuel", "spread", -3.5, -110, -110), (30, "DraftKings", "spread", -2.5, -110, -110)]))
    f = q[q.book == "FanDuel"].iloc[0]
    assert f.status == "VALID" and "REVERSAL_CHECK_CLEARED" in f["flags"]


def test_half_total_after_tip_prices_duplicates_and_stale():
    rows = [(0, b, "total", 140.5, -110, -110) for b, _ in BOOKS] + [(0, "FanDuel", "total", 66.5, -110, -110)]
    assert judge(raw(rows)).set_index("book").reasons["FanDuel"] == "WRONG_MARKET_PERIOD"
    assert judge(raw([(601, "FanDuel", "total", 140.5, -110, -110)])).reasons.iloc[0] == "AFTER_TIP"
    assert judge(raw([(0, "FanDuel", "total", 140.5, np.nan, -110)])).reasons.iloc[0] == "PRICE_MISSING_OR_IMPOSSIBLE"
    assert judge(raw([(0, "FanDuel", "total", 140.5, -50, -110)])).status.iloc[0] == "INVALID"
    d = judge(raw([(0, "FanDuel", "total", 140.5, -110, -110)] * 2))
    assert sorted(d.status) == ["INVALID", "VALID"] and "DUPLICATE_ROW" in set(d.reasons)
    c = judge(raw([(0, "FanDuel", "total", 140.5, -110, -110), (0, "FanDuel", "total", 141.5, -110, -110)]))
    assert set(c.reasons) == {"CONFLICTING_DUPLICATE"}
    old = judge(raw([(90, "FanDuel", "total", 140.5, -110, -110, {"book_ts_utc": "2026-12-19T10:00:00Z"})])).iloc[0]
    assert (old.status, old.reasons) == ("QUARANTINED", "STALE_MARKET")


def test_opposing_prices_and_spreads_must_agree():
    assert judge(raw([(0, "FanDuel", "spread", -7.5, 150, 150)])).reasons.iloc[0] == "OPPOSING_PRICES_INCONSISTENT"
    assert judge(raw([(0, "FanDuel", "spread", -7.5, -110, -110)]).assign(away_point=-7.5)).reasons.iloc[0] == "OPPOSING_SPREADS_DISAGREE"


def test_no_valid_quote_is_reported_not_replaced():
    q = judge(raw([(0, "FanDuel", "spread", -7.5, np.nan, -110)]))
    e = Q.select_entry(q, "2026-12-19T09:00:00Z", "2026-12-19T20:00:00Z")
    assert e["basis"] == "NO_VERIFIED_QUOTE" and e["verified"] is None and e["original"] is not None
    assert Q.select_entry(q, "2026-12-19T12:00:00Z", "2026-12-19T20:00:00Z")["basis"] == "NO_QUOTE"


# ---------------------------------------------------------------- grading
@pytest.mark.parametrize("market,side,line,price,away,home,want", [
    ("spread", "home", -3.5, -110, 70, 74, ("W", 100 / 110)), ("spread", "home", -3.5, -110, 70, 73, ("L", -1.0)), ("spread", "away", 3.5, 120, 70, 73, ("W", 1.2)),
    ("spread", "home", -3, -110, 70, 73, ("P", 0.0)), ("spread", "away", 0, -105, 70, 70, ("P", 0.0)), ("total", "over", 140.5, -120, 70, 71, ("W", 100 / 120)),
    ("total", "under", 141, -110, 70, 71, ("P", 0.0)), ("total", "under", 140.5, 100, 70, 71, ("L", -1.0))])
def test_grades(market, side, line, price, away, home, want):
    r = G.grade(market, side, line, price, away, home)
    assert r[0] == want[0] and r[1] == pytest.approx(want[1], abs=1e-6)


def test_missing_things_are_never_priced():
    assert G.grade("total", "under", 152.5, None, 70, 71) == ("UNGRADABLE_NO_PRICE", None)
    assert G.grade("total", "under", 152.5, float("nan"), 70, 71) == ("UNGRADABLE_NO_PRICE", None)
    assert G.grade("total", "under", None, -110, 70, 71) == ("UNGRADABLE_NO_LINE", None)
    assert G.grade("total", "under", 152.5, -110, None, None) == ("UNRESOLVED", None)
    assert G.grade("total", "under", 152.5, -110, 70, 71, void=True) == ("VOID", 0.0)
    assert G.payout(-110) == pytest.approx(.90909, abs=1e-4) and G.payout(150) == 1.5 and G.payout(50) is None
    s = G.summary([{"outcome": "W", "profit": .9, "price": -110}, {"outcome": "UNGRADABLE_NO_PRICE", "profit": None, "price": None}, {"outcome": "L", "profit": -1.0, "price": -110}])
    assert (s["bets"], s["no_price"], s["units"], s["max_drawdown"]) == (2, 1, -.1, 1.0)


def test_pepperdine_price_comes_from_the_second_archive_or_not_at_all(tmp_path):
    cols = ["obs_ts_utc", "source", "espn_id", "observed", "provider", "total", "over_odds", "under_odds"]
    pd.DataFrame([["2026-12-12T22:24:00Z", "espn", "401920352", "pre_tip", "DraftKings", 152.5, -110.0, None]], columns=cols).to_csv(tmp_path / "lines.csv", index=False)
    pred = pd.DataFrame([dict(muid="PepperdineSacramento St.12-13", espn_id="401920352", tip_utc="2026-12-13T22:00:00Z")])
    dk = pd.DataFrame([dict(gid="PepperdineSacramento St.12-13", market="total", book="DraftKings", status="VALID", point=152.5, price1=-110.0, price2=-110.0, ts=pd.Timestamp("2026-12-12T22:22:00Z"),
                            obs_ts_utc="2026-12-12T22:22:00Z", raw_file="2026-12-12.csv.gz", raw_row=1)])
    _, q = R.espn_totals(tmp_path / "lines.csv", pred, dk)
    assert q.status.iloc[0] == "VALID" and q.price2.iloc[0] == -110 and q["flags"].iloc[0].startswith("PRICE_FROM_PROPLINE")
    _, q = R.espn_totals(tmp_path / "lines.csv", pred, dk.assign(point=153.5))            # a different number is not evidence
    assert (q.status.iloc[0], q.reasons.iloc[0]) == ("INVALID", "PRICE_MISSING_OR_IMPOSSIBLE")


# ---------------------------------------------------------------- records
def log(rows):
    base = dict(model="frozen_spread_v1", kind="prospective", season="2027", muid="G", game_date="2026-12-12", team1_away="A", team2_home="B", neutral="0", espn_id="5", tip_utc="2026-12-13T00:00:00Z", ratings_snapshot="2026-12-08")
    return pd.DataFrame([{**base, "run_ts_utc": t, "signal": str(s), **(x or {})} for t, s, x in rows])


def test_records_follow_threshold_crossings_and_side_changes():
    d = R.select("spread_v1", log([("2026-12-09T10:00:00Z", .8, None), ("2026-12-10T10:00:00Z", 1.2, None), ("2026-12-12T10:00:00Z", -1.1, None), ("2026-12-13T01:00:00Z", 3, None)])).set_index("record")
    assert d.signal.to_dict() == {"original": .8, "gameday": -1.1, "earliest_qualifying": 1.2, "latest_pretip": -1.1}         # the run after tip never counts
    assert (bool(d.qualifies["original"]), d.later_change["original"], d.later_change["earliest_qualifying"]) == (False, "NOW_QUALIFIES", "SIDE_CHANGED")
    d = R.select("spread_v1", log([("2026-12-09T10:00:00Z", 1.0, None), ("2026-12-10T10:00:00Z", .99, None)])).set_index("record")
    assert bool(d.qualifies["original"]) and d.later_change["original"] == "NO_LONGER_QUALIFIES" and "gameday" not in d.index
    assert R.side_of("totals_v1", -1.5) == "under" and R.side_of("totals_v1", 1.499) == ""


def test_reconstructions_and_unknown_tips_never_count():
    assert R.eligible("spread_v1", log([("2026-12-09T10:00:00Z", 2, {"kind": "reconstruction"}), ("2026-12-09T10:00:00Z", 2, {"muid": "H", "tip_utc": None})])).empty


def test_store_is_append_only_and_detects_edits(tmp_path):
    s = R.AppendOnly(tmp_path / "x.jsonl", "id")
    assert s.append([{"id": "a", "v": 1}, {"id": "b", "v": 2}, {"id": "a", "v": 9}]) == 2                                      # a duplicate id is ignored, not rewritten
    assert s.append([{"id": "a", "v": 5}]) == 0 and s.append([{"id": "c", "v": 3}]) == 1 and s.verify() == []
    text = s.path.read_text()
    s.path.write_text(text.replace('"v":2', '"v":7'))
    assert len(s.verify()) == 1
    s.path.write_text("\n".join(text.splitlines()[1:]) + "\n")
    assert s.verify()


def test_repository_store_is_intact_and_complete():
    assert store.verify() == []
    rows = [json.loads(x) for p in (ROOT / "data/forward/prediction_store").glob("*.jsonl") for x in p.read_text().splitlines()]
    n = sum(len(pd.read_csv(ROOT / "data/forward" / c["log"])) for c in R.MODELS.values())
    assert len(rows) <= n and len({r["prediction_id"] for r in rows}) == len(rows)
    assert any(not r["qualifies"] for r in rows) and {r["model"] for r in rows} == set(R.MODELS)
    need = {"prediction_id", "event_id", "model", "frozen_model_sha256", "predicted_utc", "scheduled_tip_utc", "ratings_snapshot", "signal", "side", "threshold", "qualifies", "data_freshness"}
    assert all(need <= set(r) for r in rows)


def test_overlapping_records_are_separate_rows():
    d = R.select("spread_v1", log([("2026-12-12T10:00:00Z", 1.5, None)]))
    assert sorted(d.record) == sorted(R.RECORDS) and d.muid.nunique() == 1


# ---------------------------------------------------------------- monitoring
def test_freshness_labels():
    assert health.freshness("2026-12-10T10:23:42Z", "2026-12-09") == ("FRESH", 1)
    assert health.freshness("2026-11-26T10:23:49Z", "2026-11-24") == ("STALE_1_DAY", 2)
    assert health.freshness("2026-12-21T17:10:08Z", "2026-12-17") == ("STALE", 4)
    assert health.freshness("2026-12-21T17:10:08Z", None)[0] == "NO_SNAPSHOT"


def test_missing_run_and_stale_alerts():
    t = pd.DataFrame([dict(kind="prospective", run_ts_utc="2026-12-18T10:24:18Z", ratings_snapshot="2026-12-17")])
    assert [a["code"] for a in health.alerts(t, "2026-12-18T15:00:00Z")] == []
    assert [a["code"] for a in health.alerts(t, "2026-12-19T12:00:00Z")] == []                                                  # not due yet
    assert [a["code"] for a in health.alerts(t, "2026-12-19T15:00:00Z")] == ["MISSING_PREDICTION_RUN"]
    assert "PREDICTIONS_STOPPED" in [a["code"] for a in health.alerts(t, "2026-12-20T15:00:00Z")]
    t = pd.DataFrame([dict(kind="prospective", run_ts_utc="2026-12-21T17:10:08Z", ratings_snapshot="2026-12-17")])
    assert [a["code"] for a in health.alerts(t, "2026-12-21T18:00:00Z")] == ["STALE_RATINGS"]


def test_december_19_and_20_show_as_missing_in_the_real_log():
    f = ROOT / "data/forward"
    d = health.daily(pd.read_csv(f / "predictions.csv", dtype=str), pd.read_csv(f / "spread_predictions.csv", dtype=str), through="2026-12-21").set_index("date")
    assert list(d.index[d.prediction_run == "MISSING"]) == ["2026-12-19", "2026-12-20"]
    assert d.freshness["2026-12-21"] == "STALE" and d.freshness["2026-12-10"] == "FRESH"
    assert set(d.loc["2026-11-20":"2026-11-25"].freshness) == {"STALE"} and set(d.loc["2026-12-02":"2026-12-09"].freshness) == {"STALE"}


def test_a_failed_prediction_run_leaves_a_trace(tmp_path, monkeypatch):
    import forward_log
    monkeypatch.setattr(forward_log, "FWD", str(tmp_path))

    def boom():
        raise RuntimeError("captcha")
    with pytest.raises(RuntimeError):
        forward_log.recorded("predict", boom)
    forward_log.recorded("predict", lambda: None)
    r = pd.read_csv(tmp_path / "run_log.csv")
    assert r.status.tolist() == ["FAILED", "OK"] and "captcha" in r.detail[0]


# ---------------------------------------------------------------- closing value
def test_price_adjusted_value():
    even = clv.value("spread", "favorite", -7.5, -110, -7.5, -110, -110)
    assert even["points"] == 0 and even["close_fair"] == .5 and even["ev"] == pytest.approx(-.04545, abs=1e-4)                # the vig, exactly
    a, b = clv.value("spread", "favorite", -6.5, -110, -7.5, -110, -110), clv.value("total", "over", 149.5, -110, 150.5, -110, -110)
    assert a["points"] == b["points"] == 1 and a["ev"] > b["ev"]                                                              # a spread point is worth more than a total point
    assert clv.value("spread", "favorite", -6.5, -110, -7.5, None, -110) is None


# ---------------------------------------------------------------- frozen models and the hub
def test_frozen_models_are_untouched():
    for folder, want in FROZEN.items():
        assert R.folder_hash(ROOT / folder)[0] == want
    assert subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "frozen"], capture_output=True, text=True).stdout == ""


def test_published_reconciliation_adds_up():
    d = pd.read_csv(ROOT / "reports/independent_audit/LIVE_LEDGER_RECONCILIATION.csv")
    res = json.loads((ROOT / "reports/independent_audit/results.json").read_text())["live_records"]
    for model, record, at, key in (("spread_v1", "original", "FanDuel first line", "entry"), ("spread_v1", "gameday", "FanDuel first line", "entry"), ("spread_v1", "original", "FanDuel last line", "close"),
                                   ("totals_v1", "original", "DraftKings close (ESPN post-game record)", "dk_close")):
        x = d[(d.model == model) & (d.record == record) & (d.graded_at == at)]
        z = res[model][record][key]
        assert (x.independent_grade == "W").sum() == z["wins"] and (x.independent_grade == "L").sum() == z["losses"]
        assert x.corrected_profit.sum() == pytest.approx(z["units"], abs=1e-3)
    flip = d[(d.away == "Butler") & (d.home == "Georgia Tech") & (d.graded_at == "FanDuel first line")].iloc[0]
    assert (flip.original_grade, flip.independent_grade, bool(flip.dashboard_needs_correction)) == ("W", "L", True)


@pytest.mark.skipif(not (ROOT / "data/raw/hub_export/audit.json").exists(), reason="needs the private archive")
def test_hub_audit_block_matches_its_own_bets():
    a = json.loads((ROOT / "data/raw/hub_export/audit.json").read_text())
    for m in ("spread_v1", "totals_v1"):
        for r in ("original", "gameday"):
            b = [x for x in a["bets"] if x["m"] == m and x["r"] == r and x["res"] in "WLP"]
            z = a["models"][m][r]
            assert (sum(x["res"] == "W" for x in b), sum(x["res"] == "L" for x in b)) == (z["wins"], z["losses"])
            assert sum(x["u"] for x in b) == pytest.approx(z["units"], abs=.35)                                               # units are rounded per bet


def test_hub_page_has_the_audit_view_and_labels_filtered_groups():
    page = (ROOT / "reports/cbb_hub/index.html").read_text()
    for text in ('href="#audit"', "function viewAudit", "Exploratory", "never add them together", "Bets you actually placed", 'fetch("audit.json")'):
        assert text in page


# ---------------------------------------------------------------- fresh ratings, every day
NOW = pd.Timestamp("2026-12-22T17:10:00Z")


def ts(*x):
    return [pd.Timestamp(v) for v in x]


def test_ratings_window_opens_after_late_games_and_closes_at_first_tip():
    import forward_log as F
    assert F.save_window(NOW, ts("2026-12-22T23:00:00Z", "2026-12-23T01:00:00Z")) == tuple(ts("2026-12-22T10:00:00Z", "2026-12-22T23:00:00Z"))
    assert F.save_window(NOW, ts("2026-12-22T15:30:00Z"))[1] == pd.Timestamp("2026-12-22T15:30:00Z")                             # an early tip closes it early
    assert F.save_window(NOW, [])[1] == pd.Timestamp("2026-12-22T16:00:00Z")                                                     # unknown slate: the old cutoff
    assert F.save_window(NOW, ts("2026-12-22T23:00:00Z", "2026-12-22T05:00:00Z"))[1] == pd.Timestamp("2026-12-22T16:00:00Z")     # a placeholder time


class Reply:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body


@pytest.fixture
def torvik(tmp_path, monkeypatch):
    import forward_log as F
    monkeypatch.setattr(F, "FWD", str(tmp_path))
    monkeypatch.setattr(F, "CUR", str(tmp_path / "ratings_current"))
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    body = {"v": json.dumps([[0] * 45] * 365).encode()}
    monkeypatch.setattr(F.urllib.request, "urlopen", lambda *a, **k: Reply(body["v"]))
    return F, body, tmp_path


def test_a_late_run_still_saves_a_clean_copy_before_the_first_tip(torvik):
    F, _, tmp = torvik
    assert F.save_current_ratings(2027, NOW.to_pydatetime(), ts("2026-12-22T23:00:00Z"))
    assert [p.name for p in (tmp / "ratings_current").iterdir()] == ["20261222T1710Z.pretip.json.gz"]
    assert list(F.current_copies()) == [pd.Timestamp("2026-12-21")]


def test_no_copy_once_games_have_started_or_late_at_night(torvik):
    F, _, tmp = torvik
    assert not F.save_current_ratings(2027, NOW.to_pydatetime(), ts("2026-12-22T17:00:00Z"))
    assert not F.save_current_ratings(2027, pd.Timestamp("2026-12-22T06:47:00Z").to_pydatetime(), ts("2026-12-22T23:00:00Z"))
    assert not list((tmp / "ratings_current").iterdir())


def test_a_captcha_page_is_never_saved_as_data(torvik):
    F, body, tmp = torvik
    good = tmp / "2027.csv"
    good.write_text("good data")
    body["v"] = b"<!doctype html>" + b"verify you are human " * 50
    assert not F.dl("https://x/y.csv", str(good), required=False) and good.read_text() == "good data"
    with pytest.raises(RuntimeError):
        F.dl("https://x/y.csv", str(good))
    assert not F.save_current_ratings(2027, NOW.to_pydatetime(), ts("2026-12-22T23:00:00Z"))


def test_ratings_are_saved_even_when_the_rest_of_the_run_fails(torvik, monkeypatch):
    F, _, tmp = torvik
    monkeypatch.setattr(F, "now_utc", lambda: pd.Timestamp("2026-12-22T10:23:00Z").to_pydatetime())
    monkeypatch.setattr(F.E2, "day_events", lambda *a, **k: [])

    def captcha(*a):
        raise RuntimeError("download failed: last season's file")
    monkeypatch.setattr(F, "refresh_torvik", captcha)
    with pytest.raises(RuntimeError):
        F.predict()
    assert len(list((tmp / "ratings_current").iterdir())) == 1                                     # this is what December 19 and 20 lost


def test_an_unchanged_file_after_a_game_day_is_not_called_new(torvik, monkeypatch):
    F, _, tmp = torvik
    tips = ts("2026-12-22T23:00:00Z")
    assert F.save_current_ratings(2027, (NOW - pd.Timedelta(days=1)).to_pydatetime(), ts("2026-12-21T23:00:00Z"))
    monkeypatch.setattr(F.E2, "day_events", lambda *a, **k: [{"id": 1}])
    assert not F.save_current_ratings(2027, NOW.to_pydatetime(), tips)
    monkeypatch.setattr(F.E2, "day_events", lambda *a, **k: [])                                   # no games yesterday: the same file is correct
    assert F.save_current_ratings(2027, NOW.to_pydatetime(), tips)


def test_ensure_retries_only_when_it_helps(torvik, monkeypatch):
    F, _, tmp = torvik
    ran = []
    monkeypatch.setattr(F, "recorded", lambda step, job: ran.append(step))
    monkeypatch.setattr(F, "now_utc", lambda: NOW.to_pydatetime())

    def last(run, snap):
        pd.DataFrame([dict(kind="prospective", run_ts_utc=run, ratings_snapshot=snap)]).to_csv(tmp / "predictions.csv", index=False)
        ran.clear()
        F.ensure()
        return list(ran)
    monkeypatch.setattr(F, "save_current_ratings", lambda *a: True)
    assert last("2026-12-22T10:23:00Z", "2026-12-21") == []                                       # fresh: nothing to do
    assert last("2026-12-22T10:23:00Z", "2026-12-17") == ["predict", "store"]                    # stale, and a clean copy now exists
    assert last("2026-12-21T10:23:00Z", "2026-12-20") == ["predict", "store"]                    # today's run is missing
    monkeypatch.setattr(F, "save_current_ratings", lambda *a: False)
    assert last("2026-12-22T10:23:00Z", "2026-12-17") == []                                       # nothing better to use


def test_a_second_row_is_logged_the_same_day_only_for_newer_ratings():
    import forward_log as F
    old = pd.DataFrame([dict(kind="prospective", run_ts_utc="2026-12-22T10:23:00Z", muid="G", ratings_snapshot="2026-12-17")])
    assert F.newer(old, "G", "2026-12-22T17:10:00Z", "2026-12-21") and not F.newer(old, "G", "2026-12-22T17:10:00Z", "2026-12-17")
    assert F.newer(old, "H", "2026-12-22T17:10:00Z", "2026-12-17") and F.newer(old, "G", "2026-12-23T10:23:00Z", "2026-12-17")


def test_one_notice_per_problem_per_day(tmp_path):
    a = [{"level": "ERROR", "code": "STALE_RATINGS", "message": "m"}]
    log = tmp_path / "alert_log.csv"
    assert health.first_today(a, pd.Timestamp("2026-12-22T14:00:00Z"), log) == []                  # 9 AM Eastern: retries still running
    assert len(health.first_today(a, NOW, log)) == 1 and health.first_today(a, NOW, log) == []
    assert len(health.first_today(a, NOW + pd.Timedelta(days=1), log)) == 1


def test_bad_quotes_and_their_moneylines_stay_off_the_page(december):
    import export_hub as X
    raw_rows = pd.read_csv(FIX)
    flip = raw_rows[raw_rows.obs_ts_utc == "2026-12-18T21:12:00Z"]
    both = pd.concat([raw_rows, flip.assign(market="moneyline")], ignore_index=True)
    kept, n = X.drop_bad(both, (december, None))
    assert n == 4 and not (kept.obs_ts_utc == "2026-12-18T21:12:00Z").any()
    assert X.drop_bad(both, None)[1] == 0
