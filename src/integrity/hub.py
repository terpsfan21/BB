"""The hub's Audit view: everything in one block, built from the logs, the quote archive and the published audit results.

  python3 src/integrity/hub.py            writes data/raw/hub_export/audit.json (the page can load it beside data.json)
src/export_hub.py calls build() and puts the same block into the bundle as `audit`."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrity import clv as CLV, grading as G, health, live as L, quotes as IQ, records as R, store  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FROZEN_ON = {"spread_v1": "2026-12-09", "totals_v1": "2026-11-19"}
NAMES = {"spread_v1": "Spread v1", "totals_v1": "Totals v1"}
FINAL_COLS = ["gid", "date", "away", "home", "neutral", "away_pts", "home_pts", "source"]
WAGER_COLS = ["wager_id", "event_id", "gid", "model", "side", "line", "price", "stake", "accepted_utc", "sportsbook", "evidence", "note"]


def update_finals(path, results, source):
    """Add new finals; a changed score is replaced in the table and the old one kept in finals_corrections.csv."""
    path = Path(path)
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=FINAL_COLS)
    have = {r.gid: (r.away_pts, r.home_pts) for r in old.itertuples()}
    fresh, changed = [], []
    for r in results:
        new = (r["away_pts"], r["home_pts"])
        if r["gid"] not in have:
            fresh.append({**{k: r.get(k) for k in FINAL_COLS}, "source": source})
        elif tuple(have[r["gid"]]) != new:
            changed.append({"gid": r["gid"], "old_away": have[r["gid"]][0], "old_home": have[r["gid"]][1], "new_away": new[0], "new_home": new[1], "noticed": source})
            old.loc[old.gid == r["gid"], ["away_pts", "home_pts", "source"]] = [*new, source]
    if fresh or changed:
        pd.concat([old, pd.DataFrame(fresh, columns=FINAL_COLS)], ignore_index=True).to_csv(path, index=False)
    if changed:
        p = path.with_name("finals_corrections.csv")
        pd.DataFrame(changed).to_csv(p, mode="a", header=not p.exists(), index=False)
    return len(fresh), len(changed)


def closing_values(bets, v):
    """Point and price-adjusted value of each verified entry against the last verified number at a reference book:
    Pinnacle for spreads, the DraftKings close for totals."""
    pin = {k[0]: g for k, g in R.by_game(v, "spread").items() if k[1] == "Pinnacle"}
    out = {}
    for r in bets["spread_v1"].itertuples():
        q = pin.get(r.gid)
        c = IQ.select_close(q, r.logged_utc, r.tip_utc) if q is not None else None
        if c is not None and r.entry_line == r.entry_line and r.home_pts == r.home_pts and r.home_pts is not None:
            out[("spread_v1", r.record, r.gid)] = ("Pinnacle", R.own_line("spread", r.side, c.point), R.own_price("spread", r.side, c), c.obs_ts_utc,
                                                  CLV.value("spread", "favorite" if r.entry_line <= 0 else "underdog", r.entry_line, r.entry_price, R.own_line("spread", r.side, c.point), R.own_price("spread", r.side, c), float(c.price2 if r.side == "home" else c.price1)))
    for r in bets["totals_v1"].itertuples():
        if r.entry_line == r.entry_line and r.dk_close_line == r.dk_close_line and r.home_pts == r.home_pts and r.home_pts is not None:
            out[("totals_v1", r.record, r.gid)] = ("DraftKings", r.dk_close_line, r.dk_close_price, None, CLV.value("total", r.side, r.entry_line, r.entry_price, r.dk_close_line, r.dk_close_price, r.dk_close_other_price))
    return out


def american(dec):
    return None if dec is None else round((dec - 1) * 100) if dec >= 2 else round(-100 / (dec - 1))


def n(v, d=2):
    if v is None or (isinstance(v, (float, np.floating)) and not np.isfinite(v)):
        return None
    return round(float(v), d) if isinstance(v, (float, np.floating)) else int(v) if isinstance(v, np.integer) else v


def accepted_wagers(path):
    """Only bets documented by hand with evidence.  Nothing here is inferred from a model pick."""
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns=WAGER_COLS).to_csv(path, index=False)
    return pd.read_csv(path)


def judge(root=ROOT):
    """Every archived quote with its verdict, and the feed-to-schedule matches."""
    raw = Path(root) / "data/raw"
    pp = raw / "leans/my_projection.csv"
    proj = pd.read_csv(pp).drop_duplicates("gid").set_index("gid").torvik_spread if pp.exists() else None
    return IQ.run(raw / "propline", Path(root) / "data/forward/predictions.csv", proj)


def build(root=ROOT, now=None, track=None, research=None, judged=None):
    root = Path(root)
    fwd, raw = root / "data/forward", root / "data/raw"
    now = now or pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    f = pd.read_csv(fwd / "finals_2027.csv")
    fin = {r.gid: (int(r.away_pts), int(r.home_pts)) for r in f.itertuples()}
    v, matches = judged or judge(root)
    bets, logs, _ = L.build_bets(fwd, v, fin)
    for m in ("spread_v1", "totals_v1"):                                  # corrected ledgers, always beside the originals
        bets[m].to_csv(raw / f"leans/corrected_ledger_{m}.csv", index=False)
    s, cv = L.summaries(bets), closing_values(bets, v)
    led = raw / "leans/spread_v1_ledger.csv"
    rec = L.reconcile(bets, pd.read_csv(led), track) if led.exists() else pd.DataFrame()
    hashes = {m: R.folder_hash(root / c["folder"])[0] for m, c in R.MODELS.items()}
    out = {"built_utc": now, "models": {}, "execution": {}, "bets": [], "rules": IQ.RULES_VERSION}
    label = {"entry": "First verified entry", "delay5": "5 minutes later", "delay15": "15 minutes later", "delay30": "30 minutes later", "delay60": "60 minutes later", "close": "Last line before tip", "dk_open": "DraftKings opener", "dk_close": "DraftKings close"}
    pack = lambda z: {k: n(z.get(k)) for k in ("bets", "wins", "losses", "pushes", "voids", "no_line", "no_price", "win_pct", "win_lo", "win_hi", "units", "roi_pct", "roi_lo", "roi_hi", "break_even_pct", "max_drawdown")} | {"average_price": american(z.get("average_decimal"))}
    for m in ("spread_v1", "totals_v1"):
        val = {r: [x[4] for k, x in cv.items() if k[0] == m and k[1] == r and x[4]] for r in ("original", "gameday")}
        pick = lambda r: {"clv_points": n(np.mean([x["points"] for x in val[r]])) if val[r] else None, "value_vs_close_pct": n(100 * np.mean([x["ev"] for x in val[r]])) if val[r] else None, "clv_bets": len(val[r])}
        out["models"][m] = {"name": NAMES[m], "version": "v1", "frozen": FROZEN_ON[m], "hash": hashes[m][:12], "threshold": R.MODELS[m]["threshold"], "book": R.MODELS[m]["book"], "clv_book": "Pinnacle" if m == "spread_v1" else "DraftKings",
                            **{r: {**pack(s[m][r]["entry"]), **pick(r), "qualified": s[m][r]["qualified"], "played": s[m][r]["played"]} for r in ("original", "gameday")}}
        rows = [{"record": r, "line": label[k], **pack(s[m][r][k])} for r in ("original", "gameday") for k in L.KEYS[m]]
        if m == "totals_v1":
            rows += [{"record": r, "line": label[k] + " (FanDuel, from Dec 9)", **pack(s["totals_v1_fanduel"][r][k])} for r in ("original", "gameday") for k in ("entry", "delay5", "delay15", "delay30", "delay60", "close")]
        out["execution"][m] = rows
    w = accepted_wagers(raw / "wagers/accepted_wagers.csv")
    out["accepted_wagers"] = {"count": len(w), "note": "Only bets written down with evidence count here. None have been recorded." if w.empty else ""}
    # ---- data health
    q = v[v.status != IQ.VALID].assign(date=lambda d: d.feed_tip.dt.tz_convert("America/New_York").dt.date.astype(str)).groupby(["date", "status"]).size().rename("n").reset_index()
    fd = {r.gid: {"date": r.date} for r in f.itertuples()}
    both = pd.concat([bets["spread_v1"], bets["totals_v1"]])
    day = health.daily(logs["totals_v1"], logs["spread_v1"], fd, both[both.record == "original"], q, through=str(pd.Timestamp(now).tz_convert("America/New_York").date()))
    inc = IQ.incident_log(v)
    bad = inc[inc.reasons.str.contains("SIGN|PERIOD|EXTREME|CONFLICTING|OPPOSING|IMPOSSIBLE")] if len(inc) else inc
    polls = v.obs_ts_utc.max()
    out["health"] = {"alerts": health.alerts(logs["totals_v1"], now, polls), "store_problems": store.verify(fwd), "days": json.loads(day.to_json(orient="records")),
                     "quotes": {"checked": len(v), **{k: int((v.status == k).sum()) for k in ("VALID", "QUARANTINED", "INVALID")}}, "reasons": {k: int(c) for k, c in v[v.status != "VALID"].reasons.value_counts().items()},
                     "unmatched_events": int((matches["match"] != "exact").sum()), "last_quote_utc": polls, "last_prediction_utc": logs["totals_v1"].run_ts_utc.max(),
                     "missing_prices": int(sum(s[m]["original"]["entry"]["no_price"] for m in s)), "missing_lines": int(sum(s[m]["original"]["entry"]["no_line"] for m in ("spread_v1", "totals_v1"))),
                     "incidents": [{"game": f"{r.feed_away} at {r.feed_home}", "gid": r.gid, "book": r.book, "market": r.market, "status": r.status, "reason": r.reasons, "line": n(r.raw_point, 1), "others": n(r.consensus, 1), "first": r.first_seen_utc, "last": r.last_seen_utc, "polls": int(r.polls)} for r in bad.itertuples()]}
    if len(rec):
        c = rec[rec.dashboard_needs_correction | rec.discrepancy_source.str.contains("SCORE")]
        out["health"]["corrections"] = [{"model": r.model, "record": r.record, "at": r.graded_at, "date": r.game_date, "game": f"{r.away} at {r.home}", "pick": r.pick, "old": r.original_grade if isinstance(r.original_grade, str) else None, "new": r.independent_grade,
                                         "old_units": n(r.original_profit), "new_units": n(r.corrected_profit), "why": r.discrepancy_source, "evidence": r.evidence} for r in c.itertuples()]
    # ---- every bet
    old = {}
    if led.exists():
        for r in pd.read_csv(led).itertuples():
            if r.qualifies == 1 and r.record in ("original", "gameday"):
                old[("spread_v1", r.record, r.gid)] = {"result": r.first_result if isinstance(r.first_result, str) else None, "units": n(r.first_units)}
    for m in ("spread_v1", "totals_v1"):
        for r in bets[m][bets[m].record.isin(["original", "gameday"])].sort_values(["game_date", "gid"], ascending=False).itertuples():
            fresh, lag = health.freshness(r.logged_utc, r.ratings_snapshot)
            c = cv.get((m, r.record, r.gid))
            o = old.get((m, r.record, r.gid))
            graded = r.entry_outcome
            out["bets"].append({"m": m, "r": r.record, "id": r.event_id, "d": r.game_date, "g": f"{r.away} {'vs' if float(r.neutral) else 'at'} {r.home}", "pick": r.pick, "side": r.side, "sig": n(r.signal), "log": r.logged_utc, "tip": r.tip_utc,
                                "fresh": fresh, "lag": lag, "book": r.book, "ol": n(r.first_seen_line, 1), "op": n(r.first_seen_price, 0), "os": r.first_seen_status, "or": r.first_seen_reasons or None, "ot": r.first_seen_seen_utc,
                                "vl": n(r.entry_line, 1), "vp": n(r.entry_price, 0), "vt": r.entry_seen_utc, "basis": r.entry_basis, "cl": n(r.close_line, 1), "cp": n(r.close_price, 0), "ct": r.close_seen_utc,
                                "rl": n(c[1], 1) if c else None, "rb": c[0] if c else None, "clv": n(c[4]["points"], 1) if c and c[4] else None, "ev": n(100 * c[4]["ev"], 1) if c and c[4] else None,
                                "score": f"{int(r.away_pts)}–{int(r.home_pts)}" if r.home_pts == r.home_pts and r.home_pts is not None else None, "res": graded, "u": n(r.entry_profit), "chg": r.later_change,
                                "old": o if o and (o["result"] and (o["result"] != graded or abs((o["units"] or 0) - (n(r.entry_profit) or 0)) > .01)) else None})
    clean = lambda o: {k: clean(x) for k, x in o.items()} if isinstance(o, dict) else [clean(x) for x in o] if isinstance(o, list) else (None if isinstance(o, float) and o != o else n(o, 4) if isinstance(o, (np.floating, np.integer)) else o)
    # ---- published research results (aggregates)
    p = Path(research) if research else root / "reports/independent_audit/results.json"
    if p.exists():
        a = json.loads(p.read_text())
        h = a.get("historical", {}).get("runs", {})
        out["research"] = {"generated_from": str(p.relative_to(root)) if p.is_relative_to(root) else p.name, "seasons": {k: [{x: y[x] for x in ("season", "wins", "losses", "pushes", "win_pct", "roi_pct")} for y in h[k]["seasons"]] for k in h}, "backtests": {k: h[k]["all"] for k in h},
                           "phases": a.get("diagnosis_2025_26", {}).get("phase_by_season"), "phase_test": a.get("diagnosis_2025_26", {}).get("phase_test"), "controls": a.get("controls"), "totals_buckets": a.get("totals_calibration", {}).get("buckets"),
                           "totals_calibration": a.get("totals_calibration", {}).get("calibration"), "drift": a.get("totals_calibration", {}).get("input_drift", {}).get("compared_with_past_decembers"), "spread_drift": a.get("diagnosis_2025_26", {}).get("drift_max_psi_by_season"),
                           "selection": {k: a.get("selection", {}).get(k) for k in ("nested_all_choices", "p_frozen_recipe_allowing_for_all_recipes", "selection_adjusted_lower_bound_roi_pct", "recipes")}, "protocol": a.get("protocol")}
    # signal distribution, all scored games
    out["signals"] = {}
    for m in ("spread_v1", "totals_v1"):
        e = R.select(m, logs[m])
        e = e[e.record == "original"]
        step = .5
        k = (e.signal / step).apply(np.floor) * step
        out["signals"][m] = [{"from": float(x), "games": int(c)} for x, c in k.value_counts().sort_index().items()]
    return clean(out)


if __name__ == "__main__":
    t = ROOT / "data/raw/independent_audit/hub_track_record.json"
    a = build(track=json.loads(t.read_text())["v1"] if t.exists() else None)
    p = ROOT / "data/raw/hub_export"
    p.mkdir(parents=True, exist_ok=True)
    (p / "audit.json").write_text(json.dumps(a, separators=(",", ":"), ensure_ascii=False))
    print(f"audit block: {len(a['bets'])} bet rows, {len(a['health']['days'])} days, {(p / 'audit.json').stat().st_size // 1024} KB")
