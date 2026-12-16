"""Forward testing of the frozen spread model: which logged prediction counts, which FanDuel quote it
is graded against, and a ledger that keeps each result for good.

Nothing here changes the frozen model.  The signal, side and threshold are read as logged.

Two independent records are kept for every game, plus one comparison scorecard:

  original       the EARLIEST eligible before-tip prediction.  Never replaced.
  gameday        the LATEST eligible before-tip prediction logged on the game's Eastern calendar date,
                 as of the time of evaluation; locked at tip.  Unavailable when there is none.
  first_gameday  the FIRST eligible prediction logged on the game's Eastern date whose ratings snapshot
                 is the day before the game and is listed in ratings_sources.csv.  This is the closest
                 forward match to the backtest, which scores each game once from the previous day's data.

A prediction is eligible when it is a prospective row with a readable log time, a readable tip time and
a readable signal, was logged strictly before tip, and its logged side agrees with its logged signal.
Rows that fail a check that cannot be verified are quarantined with a reason, never guessed.
The row is selected FIRST; the threshold is applied to the selected row afterwards.
"""
import csv
import datetime as dt
import difflib
import json
import math
import os
from pathlib import Path
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
ROOT = Path(__file__).resolve().parents[1]
THRESHOLD = json.load(open(ROOT / "frozen/spread_v1/model.json"))["threshold"]     # read, never changed
MODEL = "frozen_spread_v1"
RECORDS = ("original", "gameday", "first_gameday")
STALE_CLOSE_MINUTES = 30        # flag only: the last quote was seen this long or longer before tip
STALE_BOOK_MINUTES = 30         # flag only: the book's own update time is this much older than our poll


# ----------------------------------------------------------------------------- small helpers
def parse_ts(value):
    """An aware UTC datetime, or None when the text is not a complete timestamp."""
    if not isinstance(value, str) or len(value) < 19:
        return None
    try:
        t = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def eastern_date(t):
    return t.astimezone(EASTERN).date()


def number(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def expected_side(signal):
    """The side the frozen rule gives this exact logged signal.  No rounding."""
    return "team2" if signal >= THRESHOLD else "team1" if signal <= -THRESHOLD else ""


def qualifies(row):
    return row is not None and abs(row["signal_value"]) >= THRESHOLD


# ----------------------------------------------------------------------------- prediction selection
def select(predictions, as_of, verified_snapshots=None, tips=None):
    """predictions: rows (dicts) of data/forward/spread_predictions.csv, in file order.
    as_of: evaluation time (UTC datetime or ISO text); rows logged later are ignored.
    verified_snapshots: set of ratings_snapshot dates listed in ratings_sources.csv (None = unknown).
    tips: optional gid -> tip time that overrides the logged tip (a corrected schedule).

    -> (games, quarantined).  games[gid] holds the game's identity, its tip, whether it is locked, and
    the selected row (or None) for each record plus `latest` (latest eligible on any day, diagnostic)
    and `preview` (latest eligible row for a game on a future Eastern date)."""
    as_of = parse_ts(as_of) if isinstance(as_of, str) else as_of
    by_game, quarantined = {}, []
    for order, raw in enumerate(predictions):
        if raw.get("model", MODEL) != MODEL or raw.get("kind") != "prospective":
            continue                                       # reconstructions and other models never count
        run = parse_ts(raw.get("run_ts_utc"))
        if run is None:
            quarantined.append({**raw, "reason": "log time cannot be read"})
            continue
        if run > as_of:
            continue
        by_game.setdefault(raw["muid"], []).append({**raw, "_run": run, "_order": order})
    games = {}
    for gid, rows in by_game.items():
        rows.sort(key=lambda r: (r["_run"], r["_order"]))
        # a later row carries the corrected tip if the game was moved; an outside schedule overrides both
        tip = parse_ts(tips.get(gid)) if tips and isinstance(tips.get(gid), str) else (tips or {}).get(gid)
        if tip is None:
            known = [parse_ts(r.get("tip_utc")) for r in rows]
            known = [t for t in known if t is not None]
            tip = known[-1] if known else None
        if tip is None:
            quarantined += [{**r, "reason": "tip time cannot be verified"} for r in rows]
            continue
        game_day = eastern_date(tip)
        eligible = []
        for r in rows:
            signal = number(r.get("signal"))
            side = r.get("side") if isinstance(r.get("side"), str) else ""
            own_tip = parse_ts(r.get("tip_utc"))
            if signal is None:
                quarantined.append({**r, "reason": "signal cannot be read"})
            elif r["_run"] >= tip:
                continue                                   # logged at or after tip: never counts
            elif own_tip is not None and abs((eastern_date(own_tip) - game_day).days) > 0 and r.get("game_date") != str(game_day):
                # the row was written for a different playing date under the same id: cannot be trusted for this game
                quarantined.append({**r, "reason": "row belongs to a different playing date"})
            elif side.strip() != expected_side(signal):
                quarantined.append({**r, "reason": "logged side disagrees with logged signal"})
            else:
                eligible.append({**r, "signal_value": signal, "side": side.strip()})
        first = rows[0]
        game = {"gid": gid, "away": first.get("team1_away"), "home": first.get("team2_home"), "tip": tip,
                "game_date_et": str(game_day), "locked": as_of >= tip, "n_eligible": len(eligible),
                "original": None, "gameday": None, "first_gameday": None, "latest": None, "preview": None}
        if eligible:
            game["original"] = eligible[0]
            game["latest"] = eligible[-1]
            same_day = [r for r in eligible if eastern_date(r["_run"]) == game_day]
            if same_day:
                game["gameday"] = same_day[-1]
                day_before = str(game_day - dt.timedelta(days=1))
                verified = [r for r in same_day if r.get("ratings_snapshot") == day_before
                            and (verified_snapshots is None or day_before in verified_snapshots)]
                game["first_gameday"] = verified[0] if verified else None
            elif eastern_date(as_of) < game_day:
                game["preview"] = eligible[-1]
        games[gid] = game
    return games, quarantined


def changes(game):
    """How the game-day record differs from the original one (for display)."""
    a, b = game["original"], game["gameday"]
    if a is None or b is None:
        return {"changed": False, "entered": False, "left": False, "side_switched": False}
    qa, qb = qualifies(a), qualifies(b)
    return {"changed": a["run_ts_utc"] != b["run_ts_utc"] and a["signal_value"] != b["signal_value"],
            "entered": (not qa) and qb, "left": qa and not qb,
            "side_switched": qa and qb and a["side"] != b["side"]}


# ----------------------------------------------------------------------------- quotes
def payout(american):
    """Profit per unit at an American price, or None when the price is missing or impossible.
    There is deliberately no default price."""
    p = number(american)
    if p is None or abs(p) < 100 or abs(p) > 2000:
        return None
    return p / 100 if p > 0 else 100 / -p


def line_ok(q):
    pt = number(q.get("pt"))
    return pt is not None and abs(pt) <= 60 and float(pt * 2).is_integer()


def pick_quotes(observations, logged, tip, back_home):
    """observations: one game's FanDuel spread polls, each {ts (datetime), pt (HOME team's number),
    p1 (home price), p2 (away price), book_ts}, any order.  Every poll is its own row, so `ts` is a true
    poll time, not the edge of a compressed run.

    first = the first valid spread seen at or after the prediction was logged and before tip
    last  = the last valid spread seen after the prediction was logged and before tip
    -> {"first": quote|None, "last": quote|None, "reason": why a quote is missing}"""
    window = sorted((q for q in observations if logged <= q["ts"] < tip and line_ok(q)), key=lambda q: q["ts"])
    if not window:
        return {"first": None, "last": None, "reason": "no FanDuel spread seen between the prediction and tip"}
    out = {"reason": ""}
    later = [q for q in window if q["ts"] > logged]
    for key, q in (("first", window[0]), ("last", later[-1] if later else None)):
        if q is None:
            out[key] = None
            continue
        price = q.get("p1") if back_home else q.get("p2")
        flags = []
        if payout(price) is None:
            flags.append("price_missing")
        if key == "last" and (tip - q["ts"]).total_seconds() >= STALE_CLOSE_MINUTES * 60:
            flags.append("stale_close")
        book = q.get("book_ts")
        if book is not None and (q["ts"] - book).total_seconds() >= STALE_BOOK_MINUTES * 60:
            flags.append("book_stale")
        out[key] = {"ts": q["ts"], "home_spread": float(q["pt"]), "line": float(q["pt"]) if back_home else -float(q["pt"]),
                    "price": number(price), "flags": flags}
    return out


def grade(back_home, home_spread, away_pts, home_pts, price):
    """('W'|'L'|'P', units) at the actual price; (result, None) when the price cannot be used."""
    edge = (home_pts - away_pts) + home_spread
    if edge == 0:
        return "P", 0.0
    won = (edge > 0) == back_home
    pay = payout(price)
    if pay is None:
        return ("W" if won else "L"), None
    return ("W", round(pay, 4)) if won else ("L", -1.0)


# Feed spellings the hub's similarity rule cannot connect to the schedule's names (found in the Dec 2026 replay:
# 16 of 279 feed events were left without a game).  Applied to the feed's name only; schedule names are untouched.
FEED_ALIASES = {"uconn": "Connecticut", "uic": "Illinois Chicago", "fau": "Florida Atlantic", "ul monroe": "Louisiana Monroe",
                "ole miss": "Mississippi", "ualbany": "Albany", "long island university": "LIU",
                "se louisiana": "Southeastern Louisiana", "utrgv": "UT Rio Grande Valley", "queens university": "Queens",
                "sam houston": "Sam Houston St.", "omaha": "Nebraska Omaha", "south carolina upstate": "USC Upstate"}


def match_events(events, schedule, aliases=FEED_ALIASES):
    """events: (event_id, away, home, commence_utc) from the odds feed.  schedule: (gid, date, away, home).
    Same rule the hub uses: best name-pair match on the game's Eastern date, at least 0.75 similar.
    `aliases` (feed spelling -> schedule name) is applied first; pass {} for the hub's rule exactly as it is.
    -> event_id -> (gid, swapped)."""
    from ingest_4codds import norm, pair
    events = [(ev, aliases.get(str(a).strip().lower(), a), aliases.get(str(h).strip().lower(), h), c) for ev, a, h, c in events]
    by_day = {}
    for gid, date, away, home in schedule:
        by_day.setdefault(date, []).append((pair(away, home), gid, away, home))
    out = {}
    for ev, a, h, c in events:
        day = str(eastern_date(parse_ts(c)))
        best, key = (0, None, False), pair(a, h)
        for pk, gid, away, home in by_day.get(day, []):
            score = difflib.SequenceMatcher(None, key, pk).ratio()
            if score > best[0]:
                forward = (difflib.SequenceMatcher(None, norm(h), norm(home)).ratio()
                           + difflib.SequenceMatcher(None, norm(a), norm(away)).ratio())
                reverse = (difflib.SequenceMatcher(None, norm(h), norm(away)).ratio()
                           + difflib.SequenceMatcher(None, norm(a), norm(home)).ratio())
                best = (score, gid, reverse > forward)
        out[ev] = (best[1], best[2]) if best[0] >= 0.75 else (None, False)
    return out


# ----------------------------------------------------------------------------- settlement ledger
LEDGER_FIELDS = ["gid", "record", "game_date_et", "away", "home", "tip_utc", "pred_run_ts_utc", "ratings_snapshot",
                 "signal", "side", "qualifies", "status", "reason",
                 "first_seen_utc", "first_home_spread", "first_price", "first_flags",
                 "last_seen_utc", "last_home_spread", "last_price", "last_flags",
                 "away_pts", "home_pts", "first_result", "first_units", "last_result", "last_units", "clv_points",
                 "locked_utc", "settled_utc", "updated_utc"]
FROZEN_AT_LOCK = LEDGER_FIELDS[:LEDGER_FIELDS.index("away_pts")]


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t is not None else ""


def read_ledger(path):
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["gid"], r["record"]): r for r in csv.DictReader(f)}


def write_ledger(path, ledger):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        w.writeheader()
        for key in sorted(ledger):
            w.writerow({k: ledger[key].get(k, "") for k in LEDGER_FIELDS})
    os.replace(tmp, path)


def _fresh_row(game, record, row, quotes_for_game, as_of):
    """Ledger fields for one game and record, computed from the data in hand."""
    back_home = row["side"] == "team2" if row["side"] else row["signal_value"] > 0
    out = {"gid": game["gid"], "record": record, "game_date_et": game["game_date_et"], "away": game["away"],
           "home": game["home"], "tip_utc": _iso(game["tip"]), "pred_run_ts_utc": row["run_ts_utc"],
           "ratings_snapshot": row.get("ratings_snapshot", ""), "signal": row["signal"], "side": row["side"],
           "qualifies": "1" if qualifies(row) else "0", "status": "open", "reason": ""}
    picks = pick_quotes(quotes_for_game, row["_run"], game["tip"], back_home)
    out["reason"] = picks["reason"]
    for key in ("first", "last"):
        q = picks[key]
        out[f"{key}_seen_utc"] = _iso(q["ts"]) if q else ""
        out[f"{key}_home_spread"] = q["home_spread"] if q else ""
        out[f"{key}_price"] = "" if not q or q["price"] is None else q["price"]
        out[f"{key}_flags"] = "|".join(q["flags"]) if q else ""
    if picks["first"] and picks["last"]:
        # points gained against the closing number: positive = the first line was the better number for our side
        out["clv_points"] = round(picks["first"]["line"] - picks["last"]["line"], 2)
    return out


def update_ledger(path, games, quotes, scores, as_of):
    """Bring the ledger up to date and return (ledger, notes).

    Rules that make results permanent:
      * a row's prediction is fixed the moment it is first written for `original`;
      * at tip the row is LOCKED: prediction, quotes and prices are frozen as they stood in the archive
        then, and are never recomputed, so a shorter quote window later cannot change or drop them;
      * when the final score arrives the row is SETTLED and never touched again.
    quotes: gid -> list of FanDuel spread polls (see pick_quotes).  scores: gid -> (away_pts, home_pts)."""
    as_of = parse_ts(as_of) if isinstance(as_of, str) else as_of
    ledger, notes = read_ledger(path), []
    for gid, game in games.items():
        for record in RECORDS:
            row = game[record]
            key = (gid, record)
            old = ledger.get(key)
            if old is not None and old.get("settled_utc"):
                continue
            if old is not None and old.get("locked_utc"):
                new = dict(old)                                             # frozen at lock: only the score is added
            else:
                if row is None:
                    if record == "gameday" and old is not None and not game["locked"]:
                        del ledger[key]                                     # still updating and nothing on game day yet
                    continue
                new = _fresh_row(game, record, row, quotes.get(gid, []), as_of)
                if old is not None and record == "original" and old["pred_run_ts_utc"] != new["pred_run_ts_utc"]:
                    notes.append(f"{gid}: original prediction kept ({old['pred_run_ts_utc']}), not replaced by {new['pred_run_ts_utc']}")
                    new.update({k: old[k] for k in ("pred_run_ts_utc", "ratings_snapshot", "signal", "side", "qualifies")})
                if old is not None and old.get("first_seen_utc") and record == "original":
                    # the first quote after the original prediction is fixed once seen
                    new.update({k: old[k] for k in ("first_seen_utc", "first_home_spread", "first_price", "first_flags")})
                    if new.get("last_home_spread") not in ("", None):
                        own = lambda s: float(s) if new["side"] == "team2" or (not new["side"] and float(new["signal"]) > 0) else -float(s)
                        new["clv_points"] = round(own(new["first_home_spread"]) - own(new["last_home_spread"]), 2)
                if game["locked"]:
                    new["locked_utc"] = _iso(as_of)
                    new["status"] = "locked" if new.get("first_seen_utc") else "no_line"
            final = scores.get(gid)
            if final and new.get("locked_utc"):
                back_home = new["side"] == "team2" if new["side"] else float(new["signal"]) > 0
                new["away_pts"], new["home_pts"] = int(final[0]), int(final[1])
                for k in ("first", "last"):
                    if new.get(f"{k}_home_spread") not in ("", None):
                        result, units = grade(back_home, float(new[f"{k}_home_spread"]), final[0], final[1], new.get(f"{k}_price"))
                        new[f"{k}_result"], new[f"{k}_units"] = result, "" if units is None else units
                new["status"] = "settled" if new.get("first_seen_utc") else "no_line"
                new["settled_utc"] = _iso(as_of)
            new["updated_utc"] = _iso(as_of)
            ledger[key] = new
    write_ledger(path, ledger)
    return ledger, notes


# ----------------------------------------------------------------------------- scorecards
def wilson(wins, n, z=1.96):
    if not n:
        return None, None
    p = wins / n
    centre, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return 100 * (centre - half) / (1 + z * z / n), 100 * (centre + half) / (1 + z * z / n)


def scorecard(ledger, record, line):
    """One of the four record-by-line scorecards (plus first_gameday).  Counts every way a game can drop out."""
    rows = [r for r in ledger.values() if r["record"] == record]
    lean = [r for r in rows if r["qualifies"] == "1"]
    with_line = [r for r in lean if r.get(f"{line}_home_spread") not in ("", None)]
    priced = [r for r in with_line if "price_missing" not in (r.get(f"{line}_flags") or "")]
    settled = [r for r in priced if r.get("settled_utc") and r.get(f"{line}_result") and r.get(f"{line}_units") not in ("", None)]
    w = sum(r[f"{line}_result"] == "W" for r in settled)
    lo = sum(r[f"{line}_result"] == "L" for r in settled)
    p = sum(r[f"{line}_result"] == "P" for r in settled)
    units = sum(float(r[f"{line}_units"]) for r in settled)
    ci = wilson(w, w + lo)
    out = {"record": record, "line": line, "predictions": len(rows), "qualifying": len(lean),
           "lines_available": len(with_line), "lines_missing": len(lean) - len(with_line),
           "prices_missing": len(with_line) - len(priced),
           "settled": len(settled), "pending": len(priced) - len(settled),
           "wins": w, "losses": lo, "pushes": p, "win_pct": round(100 * w / (w + lo), 1) if w + lo else None,
           "win_pct_ci": [None if x is None else round(x, 1) for x in ci],
           "units": round(units, 2), "roi_pct": round(100 * units / len(settled), 1) if settled else None,
           "coverage_pct": round(100 * len(with_line) / len(lean), 1) if lean else None,
           "stale_close": sum("stale_close" in (r.get("last_flags") or "") for r in with_line if r.get("locked_utc")) if line == "last" else None}
    if settled:
        by_day = {}
        for r in settled:
            by_day.setdefault(r["game_date_et"], []).append(float(r[f"{line}_units"]))
        days = list(by_day.values())
        import random
        rng, sims = random.Random(7), []
        for _ in range(2000):
            pick = [days[rng.randrange(len(days))] for _ in days]
            n = sum(len(d) for d in pick)
            sims.append(100 * sum(sum(d) for d in pick) / n if n else 0.0)
        sims.sort()
        out["roi_ci"] = [round(sims[49], 1), round(sims[1949], 1)]
        out["days"] = len(days)
    clv = [float(r["clv_points"]) for r in priced if r.get("clv_points") not in ("", None) and r.get("locked_utc")]
    if clv and line == "first":
        out["clv_mean"] = round(sum(clv) / len(clv), 3)
        out["clv_n"] = len(clv)
        out["beat_close_pct"] = round(100 * sum(c > 0 for c in clv) / len(clv), 1)
        out["matched_close_pct"] = round(100 * sum(c == 0 for c in clv) / len(clv), 1)
        out["lost_to_close_pct"] = round(100 * sum(c < 0 for c in clv) / len(clv), 1)
    return out


def scorecards(ledger):
    return [scorecard(ledger, record, line) for record in RECORDS for line in ("first", "last")]


# ----------------------------------------------------------------------------- hub glue
def fanduel_polls(pl_dir, schedule, aliases=FEED_ALIASES):
    """Every FanDuel spread poll in the WHOLE private archive (not the hub's rolling window), keyed by game.
    schedule: (gid, date, away, home).  The page's quote window can shrink without touching this."""
    import pandas as pd
    pl_dir = Path(pl_dir)
    frames = []
    for path in [pl_dir / "quotes.csv"] + sorted((pl_dir / "daily").glob("*.csv.gz")):
        if not path.exists():
            continue
        try:
            f = pd.read_csv(path)
        except EOFError:                                   # the collector is appending to the newest file
            continue
        frames.append(f[(f.book == "FanDuel") & (f.market == "spread")])
    if not frames:
        return {}
    pq = pd.concat(frames, ignore_index=True).drop_duplicates(["obs_ts_utc", "pl_event"])
    events = pq.drop_duplicates("pl_event")[["pl_event", "away", "home", "commence_utc"]].itertuples(index=False, name=None)
    matched = match_events(list(events), list(schedule), aliases)
    out = {}
    for r in pq.itertuples():
        gid, swap = matched[r.pl_event]
        if gid is None:
            continue
        pt, p1, p2 = (-r.point, r.price2, r.price1) if swap else (r.point, r.price1, r.price2)
        book = parse_ts(str(r.book_ts_utc)[:19] + "Z") if isinstance(r.book_ts_utc, str) else None
        out.setdefault(gid, []).append({"ts": parse_ts(r.obs_ts_utc), "pt": pt, "p1": p1, "p2": p2, "book_ts": book})
    return out


def _brief(row, away, home):
    if row is None:
        return None
    return {"signal": round(row["signal_value"], 3), "team": home if row["side"] == "team2" else away if row["side"] == "team1" else None,
            "qualifies": qualifies(row), "logged_utc": row["run_ts_utc"], "ratings_snapshot": row.get("ratings_snapshot")}


def slate_view(game, away, home):
    """What the slate shows for one game: both records side by side, never merged."""
    if game is None:
        return None
    return {"original": _brief(game["original"], away, home), "gameday": _brief(game["gameday"], away, home),
            "preview": _brief(game["preview"], away, home), "state": "locked" if game["locked"] else "updating", **changes(game)}


def hub_view(ledger, games, quarantined):
    """The Results page's data: four scorecards kept apart, the comparison scorecard, and each record's leans."""
    cards = {record: {line: scorecard(ledger, record, line) for line in ("first", "last")} for record in RECORDS}
    bets = {record: [] for record in RECORDS}
    for (gid, record), r in ledger.items():
        if r["qualifies"] != "1":
            continue
        back_home = r["side"] == "team2"
        row = {"gid": gid, "date": r["game_date_et"], "away": r["away"], "home": r["home"], "team": r["home"] if back_home else r["away"],
               "signal": round(float(r["signal"]), 3), "logged_utc": r["pred_run_ts_utc"], "status": r["status"],
               "final": f"{r['away_pts']}–{r['home_pts']}" if r.get("away_pts") not in ("", None) else None}
        for line in ("first", "last"):
            if r.get(f"{line}_home_spread") not in ("", None):
                hs = float(r[f"{line}_home_spread"])
                row[line] = {"line": hs if back_home else -hs, "price": number(r.get(f"{line}_price")), "seen_utc": r[f"{line}_seen_utc"],
                             "flags": [f for f in (r.get(f"{line}_flags") or "").split("|") if f],
                             "result": r.get(f"{line}_result") or None, "units": number(r.get(f"{line}_units"))}
        bets[record].append(row)
    for rows in bets.values():
        rows.sort(key=lambda b: (b["date"], b["gid"]), reverse=True)
    flips = [changes(g) for g in games.values()]
    return {"threshold": THRESHOLD, "cards": cards, "bets": bets, "quarantined": len(quarantined),
            "changed": {k: sum(f[k] for f in flips) for k in ("entered", "left", "side_switched")}}
