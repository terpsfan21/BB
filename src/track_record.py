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


# ----------------------------------------------------------------------------- Torvik against FanDuel
GAP_COLUMNS = ["logged_utc", "gid", "date", "tip_utc", "away", "home", "torvik_total", "fanduel_total",
               "over_price", "under_price", "gap", "quote_seen_utc", "torvik_bias", "over_cut", "under_cut"]
GAP_THRESHOLD = 1.5              # the same cut the Slate page shades
GAP_FRESH_SECONDS = 1800         # the FanDuel total must have been seen in the last 30 minutes
BIAS_MIN_GAMES = 200             # games needed before Torvik's running miss is trusted


def torvik_bias(games, before):
    """Mean of (final total - Torvik's projected total) over this season's games played before `before`
    (YYYY-MM-DD).  Positive means Torvik has been running low.  games: (date, projected, final) tuples."""
    errors = [final - projected for date, projected, final in games
              if date < before and projected is not None and final is not None and projected == projected and final == final]
    return round(sum(errors) / len(errors), 1) if len(errors) >= BIAS_MIN_GAMES else 0.0


def gap_cuts(bias):
    """(over cut, under cut).  The side that Torvik's running miss inflates needs that much more gap:
    when Torvik runs low its totals sit under the market for no reason, so Under leans must clear more."""
    return round(GAP_THRESHOLD + max(0.0, -bias), 1), round(GAP_THRESHOLD + max(0.0, bias), 1)


def _seconds(a, b):
    return (dt.datetime.fromisoformat(a) - dt.datetime.fromisoformat(b)).total_seconds()


def log_gap_leans(path, slate, quote_runs, now, bias=0.0):
    """Log each game once, the first time a fresh FanDuel total and a Torvik total are both on hand
    before tip.  Every game is logged, flagged or not, so the choice of leans cannot drift later."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            done = {row["gid"] for row in csv.DictReader(stream)}
    latest = {}
    for q in quote_runs:
        if q["book"] == "FanDuel" and q["mkt"] == "total" and q.get("pt") is not None:
            if q["gid"] not in latest or q["last"] > latest[q["gid"]]["last"]:
                latest[q["gid"]] = q
    rows = []
    for game in slate:
        q = latest.get(game["gid"])
        if (game["gid"] in done or not q or game.get("t_total") is None or not game.get("tip_utc")
                or game["tip_utc"] <= now or not 0 <= _seconds(now, q["last"]) <= GAP_FRESH_SECONDS):
            continue
        rows.append({"logged_utc": now, "gid": game["gid"], "date": game["date"], "tip_utc": game["tip_utc"],
                     "away": game["away"], "home": game["home"], "torvik_total": game["t_total"],
                     "fanduel_total": q["pt"], "over_price": q.get("p1"), "under_price": q.get("p2"),
                     "gap": round(game["t_total"] - q["pt"], 1), "quote_seen_utc": q["last"],
                     "torvik_bias": bias, "over_cut": gap_cuts(bias)[0], "under_cut": gap_cuts(bias)[1]})
    if rows:
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=GAP_COLUMNS)
            if new:
                writer.writeheader()
            writer.writerows(rows)
    return len(rows)


def gap_record(path, finals, quote_runs):
    """Grade the logged gaps of 1.5 points or more at the FanDuel line and price that were logged."""
    path = Path(path)
    logged = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            logged = list(csv.DictReader(stream))
    closing = {}
    for q in quote_runs:
        if q["book"] == "FanDuel" and q["mkt"] == "total" and q.get("pt") is not None:
            closing.setdefault(q["gid"], []).append(q)
    bets, pending = [], 0
    for row in logged:
        gap = float(row["gap"])
        over_cut = float(row.get("over_cut") or GAP_THRESHOLD)        # the cuts fixed when the game was logged
        under_cut = float(row.get("under_cut") or GAP_THRESHOLD)
        if not (gap >= over_cut or gap <= -under_cut):
            continue
        if row["gid"] not in finals:
            pending += 1
            continue
        side, line = ("Over" if gap > 0 else "Under"), float(row["fanduel_total"])
        result, units = grade_total(side, line, finals[row["gid"]], row["over_price" if side == "Over" else "under_price"])
        price = row["over_price" if side == "Over" else "under_price"]
        bet = {"gid": row["gid"], "date": row["date"], "away": row["away"], "home": row["home"], "side": side, "gap": gap,
               "torvik_total": float(row["torvik_total"]), "logged_utc": row["logged_utc"], "final_total": finals[row["gid"]],
               "cut": over_cut if side == "Over" else under_cut,
               "fanduel": {"line": line, "price": float(price) if price not in (None, "") else None, "result": result, "units": units}}
        before_tip = [q for q in closing.get(row["gid"], []) if q["first"] < row["tip_utc"]]
        if before_tip:
            last = max(before_tip, key=lambda q: q["first"])
            move = float(last["pt"]) - line
            bet["close_line"] = float(last["pt"])
            bet["clv"] = round(move if side == "Over" else -move, 1)
        bets.append(bet)
    bets.sort(key=lambda r: (r["date"], r["gid"]), reverse=True)
    clv = [b["clv"] for b in bets if "clv" in b]
    return {"threshold": GAP_THRESHOLD, "games_logged": len(logged), "pending": pending, "summary": summarize(bets, "fanduel"),
            "clv": {"n": len(clv), "mean": round(sum(clv) / len(clv), 2) if clv else None,
                    "toward_pct": round(100 * sum(c > 0 for c in clv) / len(clv)) if clv else None},
            "bets": bets}


MY_FIELDS = ["gid", "date", "away", "home", "tip_utc", "logged_utc", "trained_through", "my_away", "my_home",
             "my_total", "my_spread", "torvik_total", "torvik_spread"]


def log_my_projections(path, slate, trained_through, now):
    """Keep the latest pre-tip independent-ratings projection for each game.  A row stops changing
    once the game tips, so the stored number is always one made before the result."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row["gid"]: row for row in csv.DictReader(stream)}
    changed = 0
    for g in slate:
        mine = g.get("mine")
        if not mine or not g.get("tip_utc") or g["tip_utc"] <= now:
            continue
        row = {"gid": g["gid"], "date": g["date"], "away": g["away"], "home": g["home"], "tip_utc": g["tip_utc"],
               "logged_utc": now, "trained_through": trained_through, "my_away": mine["away"],
               "my_home": mine["home"], "my_total": mine["total"], "my_spread": mine["spread"],
               "torvik_total": g.get("t_total"), "torvik_spread": g.get("t_spread")}
        old = rows.get(g["gid"])
        if old is None or any(str(row[k]) != str(old.get(k, "")) for k in MY_FIELDS if k != "logged_utc"):
            rows[g["gid"]] = row
            changed += 1
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=MY_FIELDS)
        writer.writeheader()
        writer.writerows(rows.values())
    return changed


# ----------------------------------------------------------------------------- frozen spread_v1 leans
SPREAD_THRESHOLD = 1.0


def grade_spread(back_home, home_spread, away_pts, home_pts, price):
    """('W'|'L'|'P', units) for a side against the home team's spread (negative = home favoured)."""
    edge = (home_pts - away_pts) + home_spread
    if edge == 0:
        return "P", 0.0
    return ("W", round(payout(price), 3)) if (edge > 0) == back_home else ("L", -1.0)


def spread_leans(predictions, scores, quote_runs):
    """predictions: rows of data/forward/spread_predictions.csv; scores: gid -> (away_pts, home_pts).
    The earliest prediction logged before tip counts.  Each lean is graded at the first FanDuel spread
    seen after it was logged and at the last one seen before tip, both at the actual price."""
    first = {}
    for p in sorted((p for p in predictions if p["kind"] == "prospective"), key=lambda p: p["run_ts_utc"]):
        first.setdefault(p["muid"], p)
    fanduel = {}
    for q in quote_runs:
        if q["book"] == "FanDuel" and q["mkt"] == "spread" and q.get("pt") is not None:
            fanduel.setdefault(q["gid"], []).append(q)
    bets = []
    for gid, p in first.items():
        try:
            signal = float(p["signal"])
        except (TypeError, ValueError):
            continue
        tip = p.get("tip_utc") if isinstance(p.get("tip_utc"), str) else None
        if abs(signal) < SPREAD_THRESHOLD or (tip and p["run_ts_utc"] >= tip):
            continue
        back_home = signal > 0
        row = {"gid": gid, "date": p["game_date"], "away": p["team1_away"], "home": p["team2_home"],
               "team": p["team2_home"] if back_home else p["team1_away"], "signal": round(signal, 2),
               "logged_utc": p["run_ts_utc"], "final": None}
        seen = [q for q in fanduel.get(gid, []) if q["last"] >= p["run_ts_utc"] and (not tip or q["first"] < tip)]
        if not seen:
            continue                                         # no FanDuel spread to grade against
        picks = {"fd_first": min(seen, key=lambda q: q["first"]), "fd_last": max(seen, key=lambda q: q["last"])}
        final = scores.get(gid)
        if final:
            row["final"] = f"{final[0]}–{final[1]}"
        for key, q in picks.items():
            price = q.get("p1") if back_home else q.get("p2")
            line = float(q["pt"]) if back_home else -float(q["pt"])          # the backed team's own number
            row[key] = {"line": line, "price": price, "seen_utc": max(q["first"], p["run_ts_utc"]) if key == "fd_first" else q["last"]}
            if final:
                row[key]["result"], row[key]["units"] = grade_spread(back_home, float(q["pt"]), final[0], final[1], price)
        bets.append(row)
    bets.sort(key=lambda r: (r["date"], r["gid"]), reverse=True)
    done = [r for r in bets if r["final"]]
    return {"threshold": SPREAD_THRESHOLD, "pending": len(bets) - len(done),
            "summary": {k: summarize(done, k) for k in ("fd_first", "fd_last")}, "bets": bets}


# ----------------------------------------------------------------------------- FanDuel +EV flags
EV_MIN = 0.01                 # flag at 1% or more, per unit staked
EV_FIELDS = ["gid", "date", "away", "home", "tip_utc", "logged_utc", "market", "side", "line", "fd_price",
             "pin_price", "pin_other_price", "fair_prob", "ev"]


def _decimal(american):
    return 1 + payout(american)


def no_vig(price_a, price_b):
    """Fair chance of side A from a two-way price, by the power method (does not overstate long shots)."""
    a, b = 1 / _decimal(price_a), 1 / _decimal(price_b)
    lo, hi = 1.0, 3.0
    for _ in range(40):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if a ** k + b ** k > 1 else (lo, k)
    return a ** lo


def _latest(quote_runs, book, before=None):
    out = {}
    for q in quote_runs:
        if q["book"] != book or q.get("src") != "PropLine" or q.get("p1") is None or q.get("p2") is None:
            continue
        if before and q["first"] >= before.get(q["gid"], "9"):
            continue
        key = (q["gid"], q["mkt"])
        if key not in out or q["last"] > out[key]["last"]:
            out[key] = q
    return out


def fd_ev_flags(slate, quote_runs, now):
    """Every moment in the saved quotes when FanDuel beat Pinnacle's no-vig price before tip.

    A quote run is one price holding from `first` to `last`.  A FanDuel run and a Pinnacle run on the
    same line that were live at the same time form a flag, dated at the moment both were first live.
    Returns the earliest flag for each game, market and side."""
    runs = {}
    for q in quote_runs:
        if q["book"] in ("FanDuel", "Pinnacle") and q.get("src") == "PropLine" and q.get("p1") is not None and q.get("p2") is not None:
            runs.setdefault((q["gid"], q["mkt"], q["book"]), []).append(q)
    earliest = {}
    for g in slate:
        tip = g.get("tip_utc")
        if not tip:
            continue
        for market in ("spread", "total", "moneyline"):
            names = ("Over", "Under") if market == "total" else (g["home"], g["away"])
            for f in runs.get((g["gid"], market, "FanDuel"), []):
                for p in runs.get((g["gid"], market, "Pinnacle"), []):
                    if market != "moneyline" and f["pt"] != p["pt"]:
                        continue
                    seen = max(f["first"], p["first"])
                    if seen > min(f["last"], p["last"]) or seen >= tip or seen > now:
                        continue                              # never live together, or not before tip
                    fair = no_vig(p["p1"], p["p2"])
                    for i, chance in enumerate((fair, 1 - fair)):
                        ev = chance * _decimal(f["p1" if i == 0 else "p2"]) - 1
                        key = (g["gid"], market, names[i])
                        if ev < EV_MIN or (key in earliest and earliest[key]["logged_utc"] <= seen):
                            continue
                        # the stored line is the backed side's own number: a spread for that team, or the total
                        line = "" if market == "moneyline" else f["pt"] if market == "total" or i == 0 else -f["pt"]
                        earliest[key] = {"gid": g["gid"], "date": g["date"], "away": g["away"], "home": g["home"],
                                         "tip_utc": tip, "logged_utc": seen, "market": market, "side": names[i],
                                         "line": line, "fd_price": f["p1" if i == 0 else "p2"],
                                         "pin_price": p["p1" if i == 0 else "p2"], "pin_other_price": p["p2" if i == 0 else "p1"],
                                         "fair_prob": round(chance, 4), "ev": round(ev, 4)}
    return sorted(earliest.values(), key=lambda r: (r["logged_utc"], r["gid"], r["market"]))


def log_ev_flags(path, flags):
    """Each game, market and side is logged once, the first time it is flagged."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            done = {(r["gid"], r["market"], r["side"]) for r in csv.DictReader(stream)}
    new = [f for f in flags if (f["gid"], f["market"], f["side"]) not in done]
    if new:
        with path.open("a", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=EV_FIELDS)
            if not done and stream.tell() == 0:
                writer.writeheader()
            writer.writerows(new)
    return len(new)


def ev_record(path, scores, quote_runs):
    """Grade each logged flag at the FanDuel price that was logged, and against Pinnacle's last
    no-vig price before tip on the same line (closing EV: was the flag still good at the close?)."""
    path = Path(path)
    logged = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            logged = list(csv.DictReader(stream))
    tips = {r["gid"]: r["tip_utc"] for r in logged}
    closing = _latest(quote_runs, "Pinnacle", before=tips)
    bets, pending = [], 0
    for r in logged:
        final = scores.get(r["gid"])
        market, side, price = r["market"], r["side"], float(r["fd_price"])
        line = float(r["line"]) if r["line"] != "" else None
        bet = {"gid": r["gid"], "date": r["date"], "away": r["away"], "home": r["home"], "market": market, "side": side,
               "line": line, "price": price, "ev_pct": round(100 * float(r["ev"]), 1), "logged_utc": r["logged_utc"],
               "final": f"{final[0]}–{final[1]}" if final else None}
        first_side = side == ("Over" if market == "total" else r["home"])
        close = closing.get((r["gid"], market))
        if close and final:                                   # a close exists only once the game has been played
            close_line = None if market == "moneyline" else close["pt"] if market == "total" or first_side else -close["pt"]
            if close_line == line:
                fair = no_vig(close["p1"], close["p2"])
                bet["close_ev_pct"] = round(100 * ((fair if first_side else 1 - fair) * _decimal(price) - 1), 1)
            else:
                bet["close_line"] = close_line
        if not final:
            pending += 1
        else:
            away_pts, home_pts = final
            if market == "total":
                result, units = grade_total(side, line, away_pts + home_pts, price)
            elif market == "spread":
                result, units = grade_spread(first_side, line if first_side else -line, away_pts, home_pts, price)
            else:
                won = (home_pts > away_pts) == first_side
                result, units = ("W", round(payout(price), 3)) if won else ("L", -1.0)
            bet["fanduel"] = {"result": result, "units": units}
        bets.append(bet)
    bets.sort(key=lambda b: (b["date"], b["gid"]), reverse=True)
    close_evs = [b["close_ev_pct"] for b in bets if "close_ev_pct" in b]
    expected = round(sum(b["ev_pct"] for b in bets if b.get("fanduel")) / 100, 2)
    return {"min_ev_pct": 100 * EV_MIN, "pending": pending, "summary": summarize(bets, "fanduel"), "expected_units": expected,
            "close": {"n": len(close_evs), "mean_ev_pct": round(sum(close_evs) / len(close_evs), 2) if close_evs else None,
                      "still_positive_pct": round(100 * sum(v > 0 for v in close_evs) / len(close_evs)) if close_evs else None},
            "bets": bets}
