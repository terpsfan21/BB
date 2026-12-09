"""Track record for the hub: frozen v1 leans against the market, and the daily moneyline parlay.

Leans.  Only prospective predictions count (logged before the game), the earliest one per game, and
only flagged leans: OVER when the signal is +1.5 or more, UNDER when it is -1.5 or less.  This is the
frozen rule; nothing here is fitted to results.  Each lean is graded three ways:
  DraftKings open and close (actual prices from the post-game record), and the first FanDuel total
  seen after the prediction was logged and before tip (available from the day FanDuel quotes started
  being saved).

Parlay.  Every distinct candidate is logged privately when the hub is built.  The day's official pick
is the first candidate logged at or after noon Eastern (the first of the day if none came later), so
the choice can never depend on results.  A pick is graded once all of its games are final.
"""
import csv
import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

THRESHOLD = 1.5
OFFICIAL_HOUR_ET = 12
EASTERN = ZoneInfo("America/New_York")
PARLAY_COLUMNS = ["logged_utc", "date", "book", "american", "probability", "ev", "legs"]


def payout(american):
    """Profit on a one-unit stake at an American price; -110 when the price is missing."""
    try:
        american = float(american)
    except (TypeError, ValueError):
        american = -110.0
    if american != american or abs(american) < 100:
        american = -110.0
    return american / 100 if american > 0 else 100 / -american


def grade_total(side, line, total, price):
    """('W'|'L'|'P', units) for an over/under at `line`."""
    if total == line:
        return "P", 0.0
    won = (total > line) == (side == "Over")
    return ("W", round(payout(price), 3)) if won else ("L", -1.0)


def summarize(rows, key):
    graded = [r[key] for r in rows if r.get(key)]
    wins = sum(g["result"] == "W" for g in graded)
    losses = sum(g["result"] == "L" for g in graded)
    pushes = sum(g["result"] == "P" for g in graded)
    units = round(sum(g["units"] for g in graded), 2)
    decided = wins + losses
    return {"bets": len(graded), "wins": wins, "losses": losses, "pushes": pushes, "units": units,
            "win_pct": round(100 * wins / decided, 1) if decided else None,
            "roi_pct": round(100 * units / len(graded), 1) if graded else None}


# ----------------------------------------------------------------------------- frozen v1 leans
def v1_leans(predictions, dk_post, finals, quote_runs):
    """predictions: rows of the forward log; dk_post: espn_id -> post-game DraftKings record;
    finals: gid -> final total; quote_runs: the hub's quote runs (for the FanDuel line)."""
    first = {}
    for p in sorted((p for p in predictions if p["kind"] == "prospective"), key=lambda p: p["run_ts_utc"]):
        first.setdefault(p["muid"], p)                       # the earliest prediction is the one that counts
    fanduel = {}
    for q in quote_runs:
        if q["book"] == "FanDuel" and q["mkt"] == "total" and q.get("pt") is not None:
            fanduel.setdefault(q["gid"], []).append(q)
    bets = []
    for gid, p in first.items():
        try:
            signal = float(p["signal"])
        except (TypeError, ValueError):
            continue
        if abs(signal) < THRESHOLD or gid not in finals:
            continue
        if p.get("tip_utc") and p["run_ts_utc"] >= p["tip_utc"]:
            continue                                         # never count a prediction logged at or after tip
        side, total = ("Over" if signal > 0 else "Under"), finals[gid]
        row = {"gid": gid, "date": p["game_date"], "away": p["team1_away"], "home": p["team2_home"], "side": side,
               "signal": round(signal, 2), "logged_utc": p["run_ts_utc"], "final_total": total}
        post = dk_post.get(p.get("espn_id"))
        if post:
            for name in ("open", "close"):
                line = post.get(f"{name}_total")
                if line is not None and line == line:
                    result, units = grade_total(side, float(line), total, post.get(f"{name}_{side.lower()}"))
                    price = post.get(f"{name}_{side.lower()}")
                    row[f"dk_{name}"] = {"line": float(line), "price": None if price != price else price, "result": result, "units": units}
            if row.get("dk_open") and row.get("dk_close"):
                move = row["dk_close"]["line"] - row["dk_open"]["line"]
                row["clv"] = round(move if side == "Over" else -move, 1)      # + means the line moved toward the lean
        seen = [q for q in fanduel.get(gid, []) if q["first"] >= p["run_ts_utc"] and (not p.get("tip_utc") or q["first"] < p["tip_utc"])]
        if seen:
            q = min(seen, key=lambda q: q["first"])
            price = q.get("p1") if side == "Over" else q.get("p2")
            result, units = grade_total(side, float(q["pt"]), total, price)
            row["fanduel"] = {"line": float(q["pt"]), "price": price, "seen_utc": q["first"], "result": result, "units": units}
        if any(k in row for k in ("dk_open", "dk_close", "fanduel")):
            bets.append(row)
    bets.sort(key=lambda r: (r["date"], r["gid"]), reverse=True)
    clv = [r["clv"] for r in bets if "clv" in r]
    return {"threshold": THRESHOLD, "summary": {k: summarize(bets, k) for k in ("dk_open", "dk_close", "fanduel")},
            "clv": {"n": len(clv), "mean": round(sum(clv) / len(clv), 2) if clv else None,
                    "toward_pct": round(100 * sum(c > 0 for c in clv) / len(clv)) if clv else None},
            "bets": bets}


# ----------------------------------------------------------------------------- daily parlay
def log_parlay(path, parlay, now):
    """Append the current candidate when it differs from the last one logged for its date."""
    if not parlay:
        return False
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    legs = [{k: leg[k] for k in ("gid", "team", "opponent", "tip_utc", "american", "probability")} for leg in parlay["legs"]]
    row = {"logged_utc": now, "date": parlay["date"], "book": parlay["book"], "american": parlay["american"],
           "probability": parlay["probability"], "ev": parlay.get("ev"), "legs": json.dumps(legs)}
    last = None
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            for old in csv.DictReader(stream):
                if old["date"] == row["date"]:
                    last = old
    if last and last["book"] == row["book"] and str(last["american"]) == str(row["american"]) and \
            sorted(x["gid"] + x["team"] for x in json.loads(last["legs"])) == sorted(x["gid"] + x["team"] for x in legs):
        return False
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=PARLAY_COLUMNS)
        if new:
            writer.writeheader()
        writer.writerow(row)
    return True


def parlay_record(path, scores):
    """scores: gid -> (away, home, away_pts, home_pts) for finished games."""
    path = Path(path)
    days = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                days.setdefault(row["date"], []).append(row)
    picks = []
    for date, rows in sorted(days.items(), reverse=True):
        rows.sort(key=lambda r: r["logged_utc"])
        late = [r for r in rows if dt.datetime.fromisoformat(r["logged_utc"]).astimezone(EASTERN).hour >= OFFICIAL_HOUR_ET]
        pick = (late or rows)[0]
        legs = json.loads(pick["legs"])
        if any(leg["tip_utc"] <= pick["logged_utc"] for leg in legs):
            continue                                          # a candidate logged after one of its games tipped never counts
        outcomes = []
        for leg in legs:
            score = scores.get(leg["gid"])
            if not score:
                leg["result"] = None
            else:
                away, home, away_pts, home_pts = score
                mine, theirs = (home_pts, away_pts) if leg["team"] == home else (away_pts, home_pts)
                leg["result"] = "W" if mine > theirs else "L"
            outcomes.append(leg["result"])
        american = float(pick["american"])
        if "L" in outcomes:
            result, units = "L", -1.0                         # one losing leg settles the parlay
        elif all(o == "W" for o in outcomes):
            result, units = "W", round(payout(american), 3)
        else:
            result, units = None, None
        picks.append({"date": date, "logged_utc": pick["logged_utc"], "book": pick["book"], "american": american,
                      "probability": float(pick["probability"]), "ev": float(pick["ev"]) if pick.get("ev") not in (None, "") else None,
                      "candidates_logged": len(rows), "legs": legs, "result": result, "units": units})
    settled = [p for p in picks if p["result"]]
    wins = sum(p["result"] == "W" for p in settled)
    units = round(sum(p["units"] for p in settled), 2)
    expected = round(sum(p["probability"] for p in settled), 2)
    return {"official_rule": f"First candidate logged at or after {OFFICIAL_HOUR_ET}:00 ET each day",
            "summary": {"picks": len(settled), "wins": wins, "losses": len(settled) - wins, "units": units,
                        "roi_pct": round(100 * units / len(settled), 1) if settled else None,
                        "expected_wins": expected, "pending": len(picks) - len(settled)},
            "picks": picks}
