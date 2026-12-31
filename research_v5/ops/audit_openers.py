"""Blind audit of the first quotes: what the journals say, worked out again from the collector's raw log and the sealed inputs.

    python -m research_v5.ops.audit_openers        ->  data/raw/v5_ops/opener_audit.json

It shares no decision code with the engine; only team matching and V3's scoring function are the same. The output holds counts
and the names of broken checks. It never shows a line, a direction, how a price check ended or how a forecast did. Exit code 1:
something needs a look. A game's raw quotes leave the working database after four days, so an opener is audited while they are
there and then stays in `settled`.
"""
from collections import Counter, defaultdict
import datetime as dt
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from research_v4.pregame.pricing import score_state
from .engine import BOOKS, MODELS, POLICY, TELEMETRY
from .journal import OPS, iso, now, read

DK, OUT = POLICY["primary_book"], "opener_audit.json"
DECISION, AGE, HOLD, GAP = (POLICY[k] for k in ("max_decision_delay_seconds", "max_provider_age_seconds", "retention_seconds", "max_gap_seconds"))
UNSEEN = {"listed_before_activation", "identified_too_late", "engine_error", "state_for_another_date"}      # nothing in the raw log to compare with


EAST = ZoneInfo("America/New_York")


def at(text):
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def gap(a, b):
    return (at(a) - at(b)).total_seconds()


class Raw:
    """The collector's log, read once more from the start."""

    def __init__(self, path, match, known=None):
        """known: {listing: game} from the journal, for quotes the schedule no longer covers. It goes back two days and this log four."""
        self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.match = lambda q: match(q["away"], q["home"], q["commence_utc"]) or (known or {}).get((q["pl_event"], q["away"], q["home"]))
        self.polls = [dict(p) for p in self.db.execute("SELECT rowid n,poll_id,receipt_utc,status,clock_warning FROM polls WHERE job='odds' AND completed_utc IS NOT NULL ORDER BY rowid")]
        self.place = {p["poll_id"]: i for i, p in enumerate(self.polls)}
        self.rows = {}

    def quotes(self, poll_id):
        if poll_id not in self.rows:
            self.rows[poll_id] = [dict(q) for q in self.db.execute("SELECT * FROM quotes WHERE poll_id=? AND market='total'", (poll_id,)) if q["book"] in BOOKS]
        return self.rows[poll_id]

    def before(self, i):
        """The last clean answer before poll i."""
        return next((p for p in reversed(self.polls[:i]) if p["status"] in ("ok", "empty") and not p["clock_warning"]), None)

    def of(self, poll, gid, book):
        found = []
        for q in self.quotes(poll["poll_id"]):
            game = q["book"] == book and self.match(q)
            if game and game["game_id"] == gid:
                found.append(q)
        return found

    def first_seen(self):
        """{(game, book): number of the first poll that showed it}, and the listings no game was found for."""
        seen, unknown = {}, {}
        for q in self.db.execute("SELECT q.away,q.home,q.commence_utc,q.book,q.pl_event,MIN(p.rowid) n FROM quotes q JOIN polls p USING(poll_id) "
                                 "WHERE q.market='total' AND p.completed_utc IS NOT NULL GROUP BY 1,2,3,4,5"):
            if q["book"] in BOOKS:
                game = self.match(q)
                into, key = (seen, (game["game_id"], q["book"])) if game else (unknown, (q["pl_event"], q["book"]))
                into[key] = min(q["n"], into.get(key, q["n"]))
        return seen, unknown


def clean(q, poll):
    prices = [q["price1"], q["price2"]]
    return bool(q["valid"] and not q["suspended"] and poll["status"] == "ok" and not poll["clock_warning"] and q["point"] and q["point"] == q["point2"]
                and all(p and abs(p) >= 100 for p in prices) and q["book_ts_utc"] and -1 <= gap(poll["receipt_utc"], q["book_ts_utc"]) <= AGE and at(poll["receipt_utc"]) < at(q["commence_utc"]))


def broken_rules(o, raw, starts):
    """Every registered entry rule the raw log says this first quote breaks."""
    i = raw.place[o["quote"]["poll_id"]]
    poll, prior, got = raw.polls[i], raw.before(i), o["quote_receipt_utc"]
    rows = raw.of(poll, o["game_id"], o["book"])
    if not rows:
        return {"listing_is_not_this_game"}
    q, out = rows[0], set()
    if len(rows) > 1:
        out.add("two_listings_for_one_game")
    if prior is None:
        return out | {"no_earlier_poll"}
    earlier = raw.quotes(prior["poll_id"])
    if any(e["book"] == o["book"] and (e["pl_event"] == q["pl_event"] or (e["away"], e["home"]) == (q["away"], q["home"])) for e in earlier):
        out |= {"listed_while_engine_was_down", "listed_before_activation"}
    if not any(e["book"] == o["book"] for e in earlier):
        last = raw.db.execute("SELECT q.poll_id FROM quotes q JOIN polls p USING(poll_id) WHERE q.book=? AND q.market='total' AND p.rowid<? ORDER BY p.rowid DESC LIMIT 1", (o["book"], poll["n"])).fetchone()
        if last and any(e["book"] == o["book"] and at(e["commence_utc"]) > at(got) for e in raw.quotes(last[0])):
            out.add("book_was_out")
    lo, hi = POLICY["previous_poll_seconds"]
    if not lo <= gap(got, prior["receipt_utc"]) <= hi:
        out.add("gap_before_first_quote")
    if poll["status"] != "ok" or poll["clock_warning"]:
        out.add("poll_not_clean")
    if not 0 <= gap(o["decided_utc"], got) <= DECISION:
        out.add("late_decision")
    if not starts or at(got) <= at(starts[-1]):             # the answer was on disk before this run of the engine began
        out.add("listed_while_engine_was_down")
    if q["suspended"]:
        out.add("suspended")
    if q["point"] is None or q["point"] != q["point2"] or not 80 <= q["point"] <= 250 or any(p is None or not 100 <= abs(p) <= 5000 for p in (q["price1"], q["price2"])):
        out.add("invalid_terms")
    if not q["book_ts_utc"] or not -1 <= gap(o["decided_utc"], q["book_ts_utc"]) <= AGE:
        out.add("stale_quote")
    if q["valid"] != 1:
        out.add("rejected_quote")
    if at(got) >= at(q["commence_utc"]):
        out.add("started")
    if raw.match(q).get("flipped"):
        out.add("home_and_away_reversed")
    if not o["tip_utc"] or abs(gap(o["tip_utc"], q["commence_utc"])) > 60 * POLICY["max_tip_difference_minutes"]:
        out.add("tip_mismatch")
    return out


def state_faults(state, sealed, quoted):
    """Were the basketball inputs received, sealed and registered in that order, all before the quote?"""
    m, day, out = state["manifest"], dt.date.fromisoformat(state["date"]), set()
    if m["simulation"] is not False or state["simulation"] is not False:
        out.add("simulated_state")
    received = [f["received_utc"] for f in m["files"].values()] + [r["received_utc"] for r in state["ratings"]]
    if not received or not all(received) or not max(map(at, received)) <= at(m["sealed_utc"]) <= at(state["asof"]) <= at(sealed) < at(quoted):
        out.add("inputs_not_before_quote")
    if dt.date.fromisoformat(state["cutoff"]) > day - dt.timedelta(days=4) or any(dt.date.fromisoformat(r["rated"]) > day - dt.timedelta(days=4) or at(r["received_utc"]).astimezone(EAST).date() <= dt.date.fromisoformat(r["rated"]) for r in state["ratings"]):    # a rating dated D is taken the Eastern day after
        out.add("basketball_after_cutoff")
    return out


def retention(raw, f):
    """The registered two-minute rule applied to the raw log. -> (status, poll id), or None while undecided."""
    i, last = raw.place[f["quote_poll"]], f["receipt_utc"]
    side, original = ("price1", f["price_over"]) if f["side"] == "over" else ("price2", f["price_under"])
    for p in raw.polls[i + 1:]:
        rows = raw.of(p, f["game_id"], f["book"])
        if p["status"] != "ok" or len(rows) != 1 or not 0 < gap(p["receipt_utc"], last) <= GAP:
            return "unresolved", p["poll_id"]
        q, last = rows[0], p["receipt_utc"]
        if q["suspended"]:
            return "suspended", p["poll_id"]
        if not clean(q, p):
            return "unresolved", p["poll_id"]
        if q["point"] != f["open"] or q[side] != original:
            return "changed", p["poll_id"]
        if gap(last, f["receipt_utc"]) >= HOLD:
            return "retained", p["poll_id"]


def closing(raw, o, tip):
    """The last clean quote in the five minutes before the tip, from the raw log."""
    for p in reversed(raw.polls[raw.place[o["quote"]["poll_id"]] + 1:]):
        if 0 < gap(tip, p["receipt_utc"]) <= POLICY["close_window_seconds"]:
            rows = raw.of(p, o["game_id"], o["book"])
            if len(rows) == 1 and clean(rows[0], p):
                return p["receipt_utc"]


def expected(m, f, state, coefficients, receipt):
    """The forecast again, from the sealed state and the registered coefficients."""
    v3 = score_state(state, receipt, f["open"])["expected_movement"]
    if m == "v3":
        return v3, abs(v3) >= 1
    c = coefficients[1]
    v4 = c["intercept"] + (1 + c["slope"]) * v3 + sum(c["teams"].get(state[t], 0.) for t in ("team1", "team2"))
    return (v4, abs(v4) >= 1) if m == "v4" else ((v3 + v4) / 2, min(abs(v3), abs(v4)) >= 1 and v3 * v4 > 0)


def audit(ops=OPS, telemetry=TELEMETRY, match=None, games=(), clock=now, settled=()):
    ops, t, faults, settled = Path(ops), clock(), [], set(settled)
    fault = lambda check, gid="", book="": faults.append(dict(check=check, game_id=gid, book=book))
    streams = {}
    for s in ("opportunities", "closes", *MODELS):
        try:
            streams[s] = read(ops / "journal" / s)
        except Exception as e:
            fault(f"journal_damaged:{s}:{type(e).__name__}")
            streams[s] = []
        if any(at(b["recorded_utc"]) < at(a["recorded_utc"]) for a, b in zip(streams[s], streams[s][1:])):
            fault(f"journal_clock_went_back:{s}")
        if any(e["body"].get("stake") for e in streams[s]):
            fault(f"stake_not_zero:{s}")
    of = lambda s, *kinds: [e for e in streams[s] if e["kind"] in kinds]
    active = {m: at(e["body"]["activated_utc"]) for m in MODELS for e in of(m, "registration")}
    if not active:
        return dict(checked_utc=iso(t), ok=not faults, faults=faults, settled=[])
    began, known = min(active.values()), {}
    for e in of("opportunities", "first"):
        q = e["body"]["quote"]
        if q:
            g = known.setdefault((q["pl_event"], q["away"], q["home"]), dict(game_id=e["body"]["game_id"], flipped=False))
            g["flipped"] |= e["body"]["reason"] == "home_and_away_reversed"
    raw = Raw(telemetry, match, known)

    # inputs, in the order the journal registered them
    states, weeks = {}, {}
    for e in of("v3", "states"):
        p = ops / "states" / e["body"]["file"]
        for line in p.read_text().splitlines() if p.exists() else []:
            s = json.loads(line)
            states[s.get("state_sha256")] = (e["recorded_utc"], s)
    for e in of("v4", "coefficients"):
        p = ops / "v4" / f"{e['body']['week']}.json"
        if p.exists():
            weeks[e["body"]["week"]] = (e["recorded_utc"], json.loads(p.read_text()))

    # every first quote once, in the order written, with the engine start that came before it
    first, starts, writes = {}, {}, Counter()
    seen_starts = []
    for e in streams["opportunities"]:
        b = e["body"]
        if e["kind"] == "engine_start":
            seen_starts = seen_starts + [e["recorded_utc"]]
        elif e["kind"] == "first":
            key = b["game_id"], b["book"]
            writes[key] += 1
            first.setdefault(key, dict(b, recorded_utc=e["recorded_utc"]))
            starts.setdefault(key, seen_starts)
    for key, n in writes.items():
        if n > 1:
            fault("first_quote_written_twice", *key)

    # nothing listed since activation is without a record
    unmapped = {(e["body"]["quote"]["pl_event"], e["body"]["quote"]["book"]) for e in of("opportunities", "unmapped")}
    done = [p["n"] for p in raw.polls if gap(iso(t), p["receipt_utc"]) > 60] if raw.polls else []
    seen, unknown = raw.first_seen()
    since = min((p["n"] for p in raw.polls if at(p["receipt_utc"]) > began), default=None)
    for key, n in seen.items():
        if done and since and since <= n <= done[-1] and key not in first:
            fault("listing_without_record", *key)
    for key, n in unknown.items():
        if done and since and since <= n <= done[-1] and key not in unmapped:
            fault("unmatched_listing_without_record", "", key[1])

    models = {m: Counter() for m in active}
    entries = {m: defaultdict(list) for m in active}
    checks = {m: defaultdict(list) for m in active}
    for m in active:
        for e in streams[m]:
            if e["kind"] in ("forecast", "abstain"):
                entries[m][e["body"]["game_id"], e["body"]["book"]].append(e)
            elif e["kind"] == "price_check":
                checks[m][e["body"]["game_id"], e["body"]["book"]].append(e["body"])
    closes = defaultdict(list)
    for e in of("closes", "close"):
        closes[e["body"]["game_id"], e["body"]["book"]].append(e["body"])
        if {"side", "signal", "expected_movement"} & set(e["body"]):
            fault("close_joined_to_forecast", e["body"]["game_id"], e["body"]["book"])

    n = Counter()
    for key, o in first.items():
        gid, book = key
        bad = len(faults)
        n["first_quotes"] += 1
        n["eligible"] += o["eligible"]
        if o["quote"] is None:
            n["no_listing"] += 1
            if o["eligible"]:
                fault("eligible_without_quote", *key)
            continue
        got, here = o["quote_receipt_utc"], o["quote"]["poll_id"] in raw.place and bool(raw.quotes(o["quote"]["poll_id"]))
        name = f"{gid}|{book}"
        n["raw_checked"] += here or name in settled

        if here:
            i = raw.place[o["quote"]["poll_id"]]
            same = [q for q in raw.quotes(o["quote"]["poll_id"]) if all(q[k] == v for k, v in o["quote"].items() if k not in ("valid", "quality"))]
            if raw.polls[i]["receipt_utc"] != got or not same:
                fault("record_differs_from_raw_log", *key)
            else:
                if o["reason"] not in UNSEEN and seen.get(key, 0) < raw.polls[i]["n"]:
                    fault("an_earlier_quote_exists", *key)
                rules = broken_rules(o, raw, starts[key])
                if o["eligible"] and rules:
                    fault("eligible_but:" + ",".join(sorted(rules)), *key)
                elif not o["eligible"] and o["reason"] not in UNSEEN | {"no_state_before_quote", "state_abstained"} | rules:
                    fault("reason_not_confirmed:" + str(o["reason"]), *key)
        if o["eligible"] and not 0 <= gap(o["recorded_utc"], got) <= DECISION + 5:
            fault("recorded_late", *key)
        sealed, state = states.get(o.get("state_sha256"), (None, None))
        if o.get("state_sha256") and state is None:
            fault("state_file_missing", *key)
        elif o["eligible"]:
            for x in {"no_state"} if state is None or state["status"] != "ready" else state_faults(state, sealed, got):
                fault(x, *key)

        waiting = False
        for m, since_m in active.items():
            if at(got) <= since_m or book != DK and m != "v3":
                continue
            c, found = models[m], entries[m][key]
            if len(found) != 1:
                fault(f"{m}_entries:{len(found)}", *key)
                continue
            f, kind = found[0]["body"], found[0]["kind"]
            if book != DK:
                c["other_book_records"] += 1
                continue
            if f["eligible"] and not o["eligible"]:
                fault(f"{m}_eligible_without_an_eligible_quote", *key)
            c["openers"] += 1
            if kind == "abstain":
                c["abstained_on_eligible_quote" if o["eligible"] else "abstained"] += 1
                continue
            c["eligible_forecasts" if f["eligible"] else "ineligible_forecasts"] += 1
            if f["eligible"] and not (0 <= gap(f["decided_utc"], got) <= DECISION and -1 <= gap(f["decided_utc"], o["quote"]["book_ts_utc"]) <= AGE and gap(found[0]["recorded_utc"], got) <= DECISION + 5):
                fault(f"{m}_late_decision", *key)
            if state is None or f["open"] != o["quote"]["point"] or (f["price_over"], f["price_under"]) != (o["quote"]["price1"], o["quote"]["price2"]):
                fault(f"{m}_forecast_not_on_first_quote", *key)
                continue
            day = dt.date.fromisoformat(state["date"])
            monday = day - dt.timedelta(days=day.weekday())
            w = weeks.get(monday.isoformat())
            if m != "v3" and (w is None or at(w[0]) >= at(got) or dt.date.fromisoformat(w[1]["trained_through"]) >= monday - dt.timedelta(days=7)):
                fault(f"{m}_coefficients_not_sealed_in_time", *key)
                continue
            move, strong = expected(m, f, state, w, got)
            if abs(move - f["expected_movement"]) > 1e-9 or f["signal"] != bool(f["eligible"] and strong):
                fault(f"{m}_forecast_not_reproduced", *key)
            pc = checks[m][key]
            if not f["signal"]:
                if pc:
                    fault(f"{m}_price_check_without_signal", *key)
                continue
            c["price_checks_due"] += 1
            c["price_checks_done"] += len(pc) == 1
            c["price_checks_unresolved"] += len(pc) == 1 and pc[0]["status"] == "unresolved"
            if len(pc) > 1:
                fault(f"{m}_price_checks:{len(pc)}", *key)
            elif here:
                again = retention(raw, dict(f, quote_poll=o["quote"]["poll_id"]))
                if pc and again != (pc[0]["status"], pc[0]["poll_id"]):
                    fault(f"{m}_price_check_not_confirmed", *key)
                elif not pc and again and gap(iso(t), got) > 600:
                    fault(f"{m}_price_check_missing", *key)
            waiting |= not pc

        # the close: due 150 seconds after the last tip shown, taken from the raw log alone
        rows = closes[key]
        last = rows[-1] if rows else None
        tip = last["tip_utc"] if last else max(filter(None, (o["tip_utc"], o["quote"]["commence_utc"])), key=at)
        if last is None:
            if gap(iso(t), tip) > 900 and here and at(raw.db.execute("SELECT MAX(q.commence_utc) FROM quotes q WHERE q.pl_event=? AND q.book=?", (o["quote"]["pl_event"], book)).fetchone()[0]) < t - dt.timedelta(minutes=15):
                fault("close_not_recorded", *key)
            waiting = True
        else:
            n["closes_due"] += 1
            n["closes_captured"] += last["status"] == "proxy"
            n["closes_missing"] += last["status"] != "proxy"
            if (last["status"] == "proxy") != bool(last["quote"]):
                fault("missing_close_not_explicit", *key)
            if last["quote"] and not (0 < gap(tip, last["receipt_utc"]) <= POLICY["close_window_seconds"] and at(last["receipt_utc"]) > at(got) and last["quote"]["poll_id"] != o["quote"]["poll_id"]):
                fault("close_outside_window", *key)
            if here and closing(raw, o, tip) != last["receipt_utc"]:
                fault("close_not_confirmed", *key)
            waiting |= gap(iso(t), tip) < 6 * 3600             # a postponement can still change it
        if here and not waiting and len(faults) == bad:
            settled.add(name)

    for g in games:
        tip = g.get("tip_utc")
        if tip and began < at(tip) < t - dt.timedelta(minutes=15) and (g["game_id"], DK) not in first:
            fault("game_without_record", g["game_id"], DK)
    reasons = Counter(o["reason"] for (_, b), o in first.items() if b == DK and o["reason"])
    dk = [o for (_, b), o in first.items() if b == DK]
    return dict(checked_utc=iso(t), ok=not faults, books=dict(n), draftkings=dict(first_quotes=len(dk), eligible=sum(o["eligible"] for o in dk), reasons=dict(reasons)),
                models={m: dict(c) for m, c in models.items()}, unmatched_listings=len(unmapped), faults=faults[:200], fault_count=len(faults), settled=sorted(settled))


def main():
    from .ingest import match, schedule
    path = OPS / OUT
    try:
        old = json.loads(path.read_text())["settled"]
    except (OSError, ValueError, KeyError):
        old = []
    out = audit(match=match, games=schedule(), settled=old)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(out))
    tmp.replace(path)
    print(json.dumps({k: v for k, v in out.items() if k != "settled"}, indent=1))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
