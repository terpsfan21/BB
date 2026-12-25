"""Build the private offline V4 desk only from the pinned development outputs."""
from pathlib import Path
import base64
import json
import numpy as np
import pandas as pd

from ..pregame.pricing import digest, score_state, stamp

HERE = Path(__file__).parent
V3 = Path("work3")
V4 = Path("work4")
TARGET = V4 / "desk/CBB-V4-Desk.html"
BOOKS = ["DraftKings", "FanDuel", "BetMGM", "Pinnacle"]
QUALITY = ["pass", "age", "board_dispersion", "clock_reversal", "clock_tie_change", "range_or_hold"]
START = pd.Timestamp("2026-12-09T00:00Z")
END = pd.Timestamp("2026-12-21T22:48:01Z")
LAST_TIP = pd.Timestamp("2026-12-23T02:00Z")
COUNTS = ("fixture", "state", "poll", "first", "unmapped", "follow", "pending", "abstained")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def slate():
    result = []
    for line in (V4 / "pregame/example_states.jsonl").read_text().splitlines():
        s = json.loads(line)
        require(s["simulation"] is True and s["season"] == 2026 and
                s["date"] == "2026-02-07" and s["status"] in {"ready", "abstain"} and
                s["state_sha256"] == digest({k:v for k,v in s.items() if k != "state_sha256"}),
                "only sealed February simulation states are supported")
        if s["status"] == "ready":
            score_state(s, "2026-02-06T14:01:00Z", 145, simulation=True)
        else:
            require(s["curve"] is None and s["pre_model"] is None, "unexpected abstention")
        row = {k:s.get(k) for k in ("game_id team1 team2 tip_utc status reason asof last_receipt pre_model "
                                   "model_version pre_version curve cutoff boxes_used boxes_rejected venue_city "
                                   "venue_state ratings model_sha256 state_sha256 manifest_sha256").split()}
        row["complete"] = s["manifest"]["complete_through"]
        result.append(row)
    require(len(result) == len({r["game_id"] for r in result}) == 155, "wrong simulation")
    return result


def records(df):
    return json.loads(df.to_json(orient="records", double_precision=9, date_format="iso"))


def games():
    fields = ("observed pl_event away home book market opening price1 price2 book_ts_utc espn_id status tip "
              "age quality valid asof pre_model prev bracket expected_move p_up p_flat p_down p_60").split()
    s = pd.read_csv(V3 / "speed/predictions.csv", usecols=fields)
    for c in ("observed", "tip", "asof", "book_ts_utc", "prev"):
        s[c] = pd.to_datetime(s[c], format="mixed", utc=True)
    require(len(s) == s.pl_event.nunique() == s.espn_id.nunique() == 436 and
            (s.book.eq(BOOKS[0]) & s.market.eq("total") & s.valid & s.quality.eq("pass") &
             s.age.between(0,180) & s.observed.between(START,END) & s.tip.le(LAST_TIP) &
             s["asof"].lt(s.observed) & s.observed.lt(s.tip) &
             s.book_ts_utc.le(s.observed) & (s.prev.isna() | s.prev.lt(s.observed))).all(),
            "unexpected development panel or chronology")
    p = s[["p_up","p_flat","p_down","p_60"]]
    require((p.notna().all(axis=1) == s.expected_move.notna()).all() and
            (p.isna().all(axis=1) == s.expected_move.isna()).all() and
            p.dropna().ge(0).all().all() and p.dropna().le(1).all().all() and
            np.allclose(p.dropna().iloc[:,:3].sum(axis=1),1), "invalid probability")
    cols = ("obs_ts_utc pl_event espn_id tip commence_utc book point price1 price2 age quality valid").split()
    t = pd.read_parquet(V3 / "totals.parquet", columns=cols)
    require(t.obs_ts_utc.between(START,END).all(), "out-of-window receipt")
    t = t.merge(s[["pl_event","espn_id","tip"]], on=["pl_event","espn_id","tip"], validate="m:1")
    t = t[(t.obs_ts_utc < t.tip) & (t.commence_utc == t.tip)].copy()
    require(t.book.isin(BOOKS).all() and t.quality.isin(QUALITY).all() and
            (t.valid == t.quality.eq("pass")).all() and t.age[t.valid].between(0,180).all() and
            not t.duplicated(["pl_event","obs_ts_utc","book"]).any(), "ambiguous timeline")
    t["sec"] = (t.obs_ts_utc - START).dt.total_seconds().astype("int64")
    t["column"] = t.book.map({b:i for i,b in enumerate(BOOKS)})
    t["issue"] = t.quality.map({q:i for i,q in enumerate(QUALITY)})
    timelines = {}
    for event, d in t.sort_values(["sec","column"]).groupby("pl_event"):
        # 12 bytes per poll. Four little-endian time bytes then a quote index
        # and rounded age per book. Index 0 is absent, 251–255 are rejected.
        seconds, idx = np.unique(d.sec.to_numpy(), return_inverse=True)
        terms = pd.MultiIndex.from_frame(d[["point","price1","price2"]])
        code, values = pd.factorize(terms)
        require(len(values) < 250, "quote dictionary overflow")
        buf = np.zeros((len(seconds),12), dtype=np.uint8)
        buf[:,:4] = seconds.astype("<u4").view(np.uint8).reshape(-1,4)
        c = 4+2*d.column.to_numpy()
        buf[idx,c] = np.where(d.valid,code+1,250+d.issue)
        buf[idx,c+1] = np.where(d.valid,d.age.round(),0)
        timelines[event] = [values.tolist(),base64.b64encode(buf.tobytes()).decode("ascii")]
    dk = t[t.book == BOOKS[0]].sort_values("sec").drop_duplicates("pl_event").set_index("pl_event")
    for c1,c2 in (("observed","obs_ts_utc"),("opening","point"),("price1","price1"),("price2","price2")):
        require(s[c1].eq(s.pl_event.map(dk[c2])).all(), "first quote mismatch")
    rows = records(s.sort_values(["observed","espn_id"]))
    for r in rows:
        r["tape"] = timelines[r["pl_event"]]
    return rows


def read_table(file, columns, root=V4):
    d = pd.read_csv(root / (file+".csv"), usecols=columns.split())
    for col in ("season", "year"):
        if col in d:
            require(d[col].isin([2024,2025,2026]).all(), "unexpected season")
    return d


def performance():
    side = ("season book model games over under signed_clv median_clv clv1 clv2 clv3 flat "
            "accuracy_changed correct incorrect roi roi_lo roi_hi price_clv priced pushes wins losses "
            "signals_week mean_adverse net opportunities available")
    return dict(
        matched=records(read_table("matched","book season n overlap G_clv team_clv clv_diff clv_low clv_high G_roi team_roi")),
        teams=records(read_table("team_tests","book season model baseline n mae accuracy gain week_lo week_hi holm").query("baseline=='G'")),
        teamSides=records(read_table("team_sides", "book season model threshold side games accuracy_changed signed_clv roi roi_lo roi_hi").query("model=='team'")),
        drift=records(pd.read_csv(V4/"erosion.csv")),
        latency=records(pd.read_csv(V4/"execution/latency.csv").query("axis=='threshold' and group=='1'")),
        variance=records(read_table("variance","book season observed predicted brier coverage80")),
        comp=records(read_table("comparisons","scope book season model method benchmark n mae rmse bias gain sign_accuracy base_mae lo hi week_lo week_hi holm")),
        sides=records(read_table("sides", side + " threshold side")),
        ranges=records(read_table("ranges", side + " lower upper")),
        audit=records(read_table("audit/season_sides", "book season min_move side n acc changed balanced mcc majority up_recall down_recall week_acc_lo week_acc_hi")),
        calibration=records(read_table("calibration","year book method event band n predicted observed brier logloss intercept slope")),
        importance=records(read_table("openers/ablations", "book block n contribution week_lo week_hi", V3)),
        reduced=records(read_table("observed_reduced","method n mae gain sign_accuracy week_lo week_hi")))


def health():
    source = json.loads((V4 / "collector/summary.json").read_text())
    fields = ("slots received observed missing max_gap_s gap_runs duplicate_slot_excess log_lines "
              "log_quota min_remaining max_remaining error_lines rows valid stable_mature tip_revised right_censored")
    summary = {k:source[k] for k in fields.split()}
    dates = read_table("collector/utc_date","utc_date missed expected capture")
    require(pd.to_datetime(dates.utc_date,utc=True).between(START,END).all() and
            dates.missed.sum() == summary["missing"], "collector snapshot mismatch")
    coverage = read_table("collector/coverage", "subset book market events first_valid first_with_prev_180 last_good_300 first_bounded_and_last_300")
    timing = read_table("pregame/timing", "simulation slate ready reprice_calls prepare_total_ms reprice_p95_ms")
    require(len(timing)==1 and timing.simulation.item() == True, "expected simulation benchmark")
    return dict(summary=summary, dates=records(dates),
        coverage=records(coverage.query("subset=='mature_stable' and market=='total'")),
        timing=records(timing)[0],
        availability=records(read_table("pregame/availability","rows first_box_receipt last_first_observed eligible_for_full_state"))[0])


def render():
    states, archive = slate(), games()
    dist = json.loads((V4 / "distribution.json").read_text())["DraftKings"]
    require(len(dist)==18 and all(len(a)==61 and min(a)>=0 and np.isclose(sum(a),1)
                                  for a in dist.values()),"invalid distribution")
    data = dict(states=states, games=archive, dist=dist, books=BOOKS, quality=QUALITY,
                start=START.isoformat(), end=END.isoformat(), counts=COUNTS,
                perf=performance(), health=health())
    encoded = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",",":")).replace("<","\\u003c")
    return ((HERE / "desk.html").read_text()
            .replace("/*INLINE_STYLE*/",(HERE / "desk.css").read_text())
            .replace("/*INLINE_JS*/",(HERE / "desk.js").read_text())
            .replace("/*DATA*/",encoded))


if __name__ == "__main__":
    html = render()
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    TARGET.write_text(html,encoding="utf-8")
    print(TARGET, TARGET.stat().st_size)
