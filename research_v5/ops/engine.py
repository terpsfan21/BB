"""Zero-stake paper trading on the first DraftKings total of each game.

Reads the collector's audit database and the sealed basketball states. It sends no request to any provider,
places nothing, and prints counts only. Rules are in policy.json; every rule failure is recorded, never repaired.

Journals under data/raw/v5_ops/journal (private):
  opportunities  the first listing of every game and book, or the reason there was none
  v3, v4, v5     one stream per model: registration, inputs, forecasts, two-minute price check
  closes         the closing quote. Kept apart from the forecasts and not joined before the release date
"""
import argparse
from collections import Counter
import datetime as dt
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo

from research_v4.pregame.pricing import score_state, stamp, digest, MODEL_SHA, PRE_SHA, VERSION
from .journal import Journal, OPS, ROOT, heads, iso, now

EAST = ZoneInfo("America/New_York")
POLICY = json.loads((Path(__file__).with_name("policy.json")).read_text())
TELEMETRY = OPS.parent / "private_collector_v4/collector_v4.sqlite3"
BOOKS = POLICY["observed_books"]
MODELS = ("v3", "v4", "v5")
V5_SHA = "296f79aba71643d3dae51db936628594d685c363d35fa66d5bbf180bac4eac19"
CORE = ("research_v5/ops/engine.py", "research_v5/ops/journal.py", "research_v5/ops/v4_weekly.py", "research_v5/study/scorer.py", "research_v4/pregame/pricing.py")
BAD = (ValueError, KeyError, TypeError, OverflowError, AttributeError, IndexError)       # one bad record, not a broken machine
TERMS = "poll_id pl_event away home book commence_utc point point2 price1 price2 book_ts_utc suspended valid quality".split()


def seconds(a, b):
    return (stamp(a) - stamp(b)).total_seconds()


def terms_ok(q):
    return (q["point"] is not None and q["point"] == q["point2"] and 80 <= q["point"] <= 250
            and all(q[k] is not None and 100 <= abs(q[k]) <= 5000 for k in ("price1", "price2")))


def usable(q, poll):
    """A quote that can stand for the book's price at its receipt time."""
    try:
        got = stamp(poll["receipt_utc"])
        return (q["valid"] == 1 and q["suspended"] == 0 and poll["status"] == "ok" and poll["clock_warning"] == 0 and terms_ok(q)
                and got < stamp(q["commence_utc"]) and -1 <= seconds(got, q["book_ts_utc"]) <= POLICY["max_provider_age_seconds"])
    except (KeyError, TypeError, ValueError):
        return False


class States:
    """Sealed pre-quote basketball states. A file counts from the moment it is registered in the V3 journal."""

    def __init__(self, folder, journal):
        self.folder, self.journal = Path(folder), journal
        self.known = {e["body"]["file"]: e for e in journal.entries if e["kind"] == "states"}
        self.games = {}
        self.loaded = set()

    def refresh(self, today):
        for path in sorted(self.folder.glob("*/*.jsonl")):
            name = str(path.relative_to(self.folder))
            if name in self.loaded or path.parent.name < (today - dt.timedelta(days=1)).isoformat():
                continue
            data = path.read_bytes()
            sha = sha256(data).hexdigest()
            entry = self.known.get(name)
            try:
                states = [json.loads(line) for line in data.splitlines()]
            except ValueError:
                continue                                    # not complete yet; looked at again at the next poll
            if entry is None:
                entry = self.journal.add("states", file=name, sha256=sha, games=len(states),
                                         ready=sum(s["status"] == "ready" for s in states))
                self.known[name] = entry
            self.loaded.add(name)
            if entry["body"]["sha256"] != sha:
                self.journal.add("states_changed", file=name, sha256=sha)      # never used
                continue
            for s in states:
                self.games.setdefault(str(s["game_id"]), []).append((entry["recorded_utc"], s))

    def at(self, game, when):
        """Newest state that was registered and completed before `when`."""
        ok = [(r, s) for r, s in self.games.get(game, []) if stamp(r) < stamp(when) and stamp(s["asof"]) < stamp(when)]
        return max(ok, key=lambda x: stamp(x[0]))[1] if ok else None


class Weekly:
    """V4 coefficients, one sealed file per game week."""

    def __init__(self, folder, journal):
        self.folder, self.journal = Path(folder), journal
        self.weeks = {}
        self.known = {e["body"]["week"]: e for e in journal.entries if e["kind"] == "coefficients"}

    def refresh(self):
        for path in sorted(self.folder.glob("20*.json")):
            week = path.stem
            if week in self.weeks:
                continue
            c = json.loads(path.read_text())
            sha = digest(c)
            entry = self.known.get(week) or self.journal.add("coefficients", week=week, sha256=sha, n=c["n"], trained_through=c["trained_through"])
            self.known[week] = entry
            if entry["body"]["sha256"] == sha:
                self.weeks[week] = (entry["recorded_utc"], c)

    def score(self, date, team1, team2, v3, when):
        week = (date - dt.timedelta(days=date.weekday())).isoformat()
        if week not in self.weeks or not stamp(self.weeks[week][0]) < stamp(when):
            raise ValueError("no_weekly_coefficients")
        c = self.weeks[week][1]
        if c["week"] != week or not c["trained_through"] < (dt.date.fromisoformat(week) - dt.timedelta(days=7)).isoformat():
            raise ValueError("coefficient_dates")
        return c["intercept"] + (1 + c["slope"]) * v3 + c["teams"].get(team1, 0.) + c["teams"].get(team2, 0.), c


class Engine:
    def __init__(self, ops=OPS, telemetry=TELEMETRY, match=None, schedule=None, clock=now, v5=None):
        self.ops, self.telemetry, self.clock = Path(ops), Path(telemetry), clock
        self.lock = (self.ops / "engine.lock").open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("another engine is running")
        self.opp, self.closes = (Journal(self.ops / "journal" / k, clock) for k in ("opportunities", "closes"))
        self.model = {m: Journal(self.ops / "journal" / m, clock) for m in MODELS}
        self.active = {m: e["body"] for m in MODELS for e in self.model[m].entries if e["kind"] == "registration"}
        if not self.active:
            raise SystemExit("no model is registered; run python -m research_v5.ops.activate")
        self.activated = min(a["activated_utc"] for a in self.active.values())
        self.states = States(self.ops / "states", self.model["v3"])
        self.weekly = Weekly(self.ops / "v4", self.model["v4"])
        self.v5 = v5
        self.match, self.schedule = match, schedule or (lambda: [])
        self.first = {}
        self.stray = set()
        for e in self.opp.entries:
            b = e["body"]
            if e["kind"] == "first":
                self.first[b["game_id"], b["book"]] = b
            elif e["kind"] == "unmapped":
                self.stray.add((b["quote"]["pl_event"], b["quote"]["book"]))
        self.closed = {(e["body"]["game_id"], e["body"]["book"]): e["body"]["tip_utc"] for e in self.closes.entries if e["kind"] == "close"}
        self.failed = set()
        self.pending = {}
        for m in MODELS:
            done = {e["body"]["game_id"] for e in self.model[m].entries if e["kind"] == "price_check"}
            for e in self.model[m].entries:
                if e["kind"] == "forecast" and e["body"].get("signal") and e["body"]["game_id"] not in done:
                    self.pending[m, e["body"]["game_id"]] = dict(e["body"], last_receipt=e["body"]["receipt_utc"])
        self.settle_unfinished()
        self.db = sqlite3.connect(self.telemetry.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        self.db.row_factory = sqlite3.Row
        # An opener already on disk when we start is a replay, even after a
        # sub-30-second outage. The normal decision deadline alone cannot tell.
        self.replay_through = self.db.execute(
            "SELECT COALESCE(MAX(rowid),0) FROM polls WHERE job='odds' AND (receipt_utc IS NOT NULL OR completed_utc IS NOT NULL)"
        ).fetchone()[0]
        born = self.db.execute("SELECT poll_id FROM polls ORDER BY rowid LIMIT 1").fetchone()
        self.born, self.mark = born and born[0], self.ops / "engine_cursor.json"
        self.cursor = self.resume_cursor()
        # Continuity before the 120s check lives in memory. Rebuild it from the
        # opening poll onwards, even if an interim poll advanced the cursor.
        for (_, gid), pending in self.pending.items():
            q = self.first.get((gid, pending["book"]), {}).get("quote") or {}
            original = self.db.execute("SELECT rowid FROM polls WHERE poll_id=?", (q.get("poll_id"),)).fetchone()
            if original:
                pending["opening_row"] = original[0]
                self.cursor = min(self.cursor, original[0])
            else:
                # A replacement collector has no record of continuity.
                pending["missing_opening_poll"] = True
        self.prev, self.board = None, {}                    # board: book -> latest tip in the last poll that had any total from it
        for book in BOOKS:
            last = self.db.execute("SELECT q.poll_id FROM quotes q JOIN polls p USING(poll_id) WHERE q.book=? AND q.market='total' AND p.rowid<=? ORDER BY q.rowid DESC LIMIT 1", (book, self.cursor)).fetchone()
            if last:
                self.board[book] = max((q["commence_utc"] for q in self.quotes(last[0]) if q["book"] == book and q["commence_utc"]), default=None)
        good = self.db.execute("SELECT rowid r,* FROM polls WHERE job='odds' AND status IN ('ok','empty') AND completed_utc IS NOT NULL AND clock_warning=0 AND rowid<=? ORDER BY rowid DESC LIMIT 1", (self.cursor,)).fetchone()
        if good:
            self.remember(good, [q for q in self.quotes(good["poll_id"]) if q["book"] in BOOKS])
        self.seen = {}                                      # (game, book) -> latest tip shown and every listing id it has had
        for q in self.db.execute("SELECT away,home,book,pl_event,commence_utc FROM quotes WHERE market='total' AND commence_utc IS NOT NULL GROUP BY 1,2,3,4,5 ORDER BY MAX(rowid)").fetchall():
            if q["book"] in BOOKS and self.match:
                try:
                    game = self.match(q["away"], q["home"], q["commence_utc"])
                except Exception:
                    game = None
                if game:
                    self.notice((game["game_id"], q["book"]), q)

    def resume_cursor(self):
        try:
            m = json.loads(self.mark.read_text())
            r = m["rowid"]
            if m["born"] == self.born and type(r) is int and 0 < r <= self.replay_through:
                row = self.db.execute("SELECT poll_id FROM polls WHERE rowid=? AND job='odds' AND completed_utc IS NOT NULL", (r,)).fetchone()
                if row and row[0] == m.get("poll_id", row[0]):  # accept cursors written before poll_id was included
                    return r
        except (OSError, *BAD):
            pass
        # Missing, corrupt or from a replaced collector. Reconstruct from all
        # available odds since activation, plus the last pre-activation board.
        # Skipping to the last row would lose first listings that disappeared.
        prior = self.db.execute(
            "SELECT MAX(rowid) FROM polls WHERE job='odds' AND completed_utc IS NOT NULL "
            "AND rowid<=? AND receipt_utc<=? AND status IN ('ok','empty') AND clock_warning=0",
            (self.replay_through, self.activated)).fetchone()[0]
        return max(0, (prior or 1) - 1)

    def remember(self, poll, quotes):
        for book in {q["book"] for q in quotes}:
            self.board[book] = max((q["commence_utc"] for q in quotes if q["book"] == book and q["commence_utc"]), default=None)
        self.prev = dict(receipt=poll["receipt_utc"], listed=self.listed(quotes), books={q["book"] for q in quotes})

    def notice(self, key, q):
        x = self.seen.setdefault(key, dict(tip=None, events=set()))
        x["events"].add(q["pl_event"])
        x["tip"] = q["commence_utc"] or x["tip"]

    def settle_unfinished(self):
        """An opportunity was saved but the process stopped before a model's own entry."""
        for m in self.active:
            have = {(e["body"]["game_id"], e["body"]["book"]) for e in self.model[m].entries if e["kind"] in ("forecast", "abstain")}
            for (g, b), o in self.first.items():
                if b == POLICY["primary_book"] and o["eligible"] and (g, b) not in have and stamp(o["quote_receipt_utc"]) > stamp(self.active[m]["activated_utc"]):
                    self.model[m].add("abstain", game_id=g, book=b, reason="stopped_before_forecast", stake=0)

    def quotes(self, pid):
        return [dict(r) for r in self.db.execute("SELECT * FROM quotes WHERE poll_id=? AND market='total' ORDER BY rowid", (pid,))]

    @staticmethod
    def listed(quotes):
        return {(q["away"], q["home"], q["book"]) for q in quotes} | {(q["pl_event"], q["book"]) for q in quotes}

    # ------------------------------------------------------------------ one poll
    def step(self):
        """Handle every poll completed since the last call."""
        rows = [dict(r) for r in self.db.execute("SELECT rowid r,* FROM polls WHERE job='odds' AND completed_utc IS NOT NULL AND rowid>? ORDER BY rowid", (self.cursor,))]
        today = self.clock().astimezone(EAST).date()
        if rows or not self.states.loaded:
            self.states.refresh(today)
            self.weekly.refresh()
        for poll in rows:
            self.consume(poll, self.quotes(poll["poll_id"]) if poll["status"] in ("ok", "empty") else [])
            self.cursor = poll["r"]
            tmp = self.mark.with_suffix(".json.part")
            tmp.write_text(json.dumps(dict(born=self.born, rowid=self.cursor, poll_id=poll["poll_id"])))
            tmp.replace(self.mark)
        return len(rows)

    def consume(self, poll, quotes):
        quotes = [q for q in quotes if q["book"] in BOOKS]
        copies = Counter((q["pl_event"], q["book"]) for q in quotes)
        board = {}
        for q in quotes:
            if copies[q["pl_event"], q["book"]] > 1:
                q["valid"], q["quality"] = 0, q["quality"] + "|listed_twice"
            try:
                game = self.match(q["away"], q["home"], q["commence_utc"])
            except Exception as e:                          # identity trouble must not stop the other games
                game, q["match_error"] = None, type(e).__name__
            if game is None:
                if (q["pl_event"], q["book"]) not in self.stray:
                    self.stray.add((q["pl_event"], q["book"]))
                    self.opp.add("unmapped", reason=q.get("match_error", "unmapped"), receipt_utc=poll["receipt_utc"], quote={k: q[k] for k in TERMS})
                continue
            board.setdefault((game["game_id"], q["book"]), []).append((q, game))
        self.check_prices(poll, board)
        for key, group in board.items():
            self.notice(key, group[0][0])
            try:
                if key in self.closed and self.closed[key] and self.first[key]["quote"] and seconds(self.seen[key]["tip"], self.closed[key]) > 600 and stamp(poll["receipt_utc"]) < stamp(self.seen[key]["tip"]):
                    del self.closed[key]                    # postponed after its first close was written; a later close entry replaces it
                if key not in self.first:
                    self.open(key, *group[0], poll, len(group))
            except BAD as e:
                self.trouble(key, e, poll)
        if poll["status"] in ("ok", "empty") and poll["clock_warning"] == 0:
            self.remember(poll, quotes)

    def trouble(self, key, error, poll=None):
        """One bad game must not stop the others. It is on record once and is never eligible."""
        if key in self.failed:
            return
        self.failed.add(key)
        self.opp.add("engine_error", game_id=key[0], book=key[1], error=f"{type(error).__name__}: {str(error)[:100]}", poll_id=poll and poll["poll_id"], stake=0)
        if key not in self.first:
            self.first[key] = o = dict(game_id=key[0], book=key[1], eligible=False, reason="engine_error", quote=None, quote_receipt_utc=poll and poll["receipt_utc"], tip_utc=None, stake=0)
            self.opp.add("first", **o)

    def reason(self, q, game, poll, copies, decided):
        """The first rule this listing breaks, or None."""
        if copies > 1:
            return "two_listings_for_one_game"
        if (q["pl_event"], q["book"]) in self.stray:
            return "identified_too_late"
        if self.prev is None:
            return "no_earlier_poll"
        if (q["pl_event"], q["book"]) in self.prev["listed"] or (q["away"], q["home"], q["book"]) in self.prev["listed"]:
            return "listed_before_activation" if stamp(self.prev["receipt"]) <= stamp(self.activated) else "listed_while_engine_was_down"
        last = self.board.get(q["book"])
        if q["book"] not in self.prev["books"] and last and stamp(last) > stamp(poll["receipt_utc"]):
            return "book_was_out"                           # its other upcoming games had vanished too, so this may not be its first line
        lo, hi = POLICY["previous_poll_seconds"]
        if not lo <= seconds(poll["receipt_utc"], self.prev["receipt"]) <= hi:
            return "gap_before_first_quote"
        if poll["status"] != "ok" or poll["clock_warning"] != 0:
            return "poll_not_clean"
        if not 0 <= (stamp(decided) - stamp(poll["receipt_utc"])).total_seconds() <= POLICY["max_decision_delay_seconds"]:
            return "late_decision"
        if stamp(poll["receipt_utc"]) <= stamp(self.activated):
            return "listed_before_activation"
        if poll["r"] <= self.replay_through:
            return "listed_while_engine_was_down"
        if q["suspended"]:
            return "suspended"
        if not terms_ok(q):
            return "invalid_terms"
        if not q["book_ts_utc"] or not -1 <= (stamp(decided) - stamp(q["book_ts_utc"])).total_seconds() <= POLICY["max_provider_age_seconds"]:
            return "stale_quote"
        if q["valid"] != 1:
            return "rejected_quote"
        if stamp(poll["receipt_utc"]) >= stamp(q["commence_utc"]):
            return "started"
        if game.get("flipped"):
            return "home_and_away_reversed"
        if not game.get("tip_utc") or abs(seconds(game["tip_utc"], q["commence_utc"])) > 60 * POLICY["max_tip_difference_minutes"]:
            return "tip_mismatch"
        return None

    def open(self, key, q, game, poll, copies):
        gid, book = key
        decided = iso(self.clock())
        why = self.reason(q, game, poll, copies, decided)
        state = self.states.at(gid, poll["receipt_utc"])
        if why is None and state is None:
            why = "no_state_before_quote"
        elif why is None and state["status"] != "ready":
            why = "state_abstained"
        if state and state["status"] == "ready" and abs(seconds(state["tip_utc"], q["commence_utc"])) > 60 * POLICY["max_tip_difference_minutes"]:
            why, state = why or "state_for_another_date", None      # built for the old date of a moved game
        record = dict(game_id=gid, book=book, eligible=why is None, reason=why, quote_receipt_utc=poll["receipt_utc"],
                      request_utc=poll["request_utc"], decided_utc=decided, previous_receipt_utc=self.prev and self.prev["receipt"],
                      book_seen_in_previous_poll=bool(self.prev) and book in self.prev["books"],
                      quote={k: q[k] for k in TERMS}, tip_utc=game.get("tip_utc"), team1=game.get("team1"), team2=game.get("team2"),
                      state_sha256=state and state["state_sha256"], state_reason=state and state["reason"] or None, stake=0)
        self.first[key] = record
        self.opp.add("first", **record)
        self.forecast(record, state, poll)

    def forecast(self, o, state, poll):
        """One entry per registered model. A forecast on an ineligible first quote is kept, marked, and never a signal."""
        gid, book, quote = o["game_id"], o["book"], o["quote"]
        v3 = v4 = None
        for m in MODELS:
            if m not in self.active or stamp(poll["receipt_utc"]) <= stamp(self.active[m]["activated_utc"]) or (m != "v3" and book != POLICY["primary_book"]):
                continue
            body = dict(game_id=gid, book=book, receipt_utc=poll["receipt_utc"], eligible=o["eligible"], reason=o["reason"], stake=0)
            try:
                if state is None or state["status"] != "ready":
                    raise ValueError(o["reason"] if o["reason"] in ("no_state_before_quote", "state_abstained", "state_for_another_date") else "no_ready_state")
                if v3 is None:
                    v3 = score_state(state, poll["receipt_utc"], quote["point"])["expected_movement"]
                if m == "v3":
                    move, extra = v3, dict(state_sha256=state["state_sha256"])
                else:
                    if v4 is None:
                        v4, c = self.weekly.score(dt.date.fromisoformat(state["date"]), state["team1"], state["team2"], v3, poll["receipt_utc"])
                    if m == "v4":
                        move, extra = v4, dict(v3_movement=v3, coefficients=c["week"], coefficients_sha256=digest(c))
                    else:
                        rule = self.v5(v3, v4, dict(quote=quote, state=state))
                        move, extra = rule["movement"], dict(v3_movement=v3, v4_movement=v4, qualifies=rule["qualifies"], rule=rule)
            except (ValueError, KeyError, TypeError, OverflowError) as e:
                self.model[m].add("abstain", **{**body, "reason": o["reason"] or str(e)[:80]})
                continue
            # The opportunity time precedes scoring and journal writes. Each
            # model must independently meet both limits when its answer is ready.
            decided = iso(self.clock())
            if o["eligible"]:
                late = not 0 <= seconds(decided, poll["receipt_utc"]) <= POLICY["max_decision_delay_seconds"]
                stale = not -1 <= seconds(decided, quote["book_ts_utc"]) <= POLICY["max_provider_age_seconds"]
                if late or stale:
                    body.update(eligible=False, decided_utc=decided, reason="late_decision" if late else "stale_quote")
                    self.model[m].add("abstain", **body)
                    continue
            signal = bool(o["eligible"] and book == POLICY["primary_book"] and abs(move) >= POLICY["signal_threshold_points"] and extra.get("qualifies", True))
            body.update(expected_movement=move, estimated_close=quote["point"] + move, open=quote["point"], price_over=quote["price1"],
                        price_under=quote["price2"], side="over" if move > 0 else "under", signal=signal, decided_utc=decided, **extra)
            self.model[m].add("forecast", **body)
            if signal:
                self.pending[m, gid] = dict(body, last_receipt=poll["receipt_utc"])

    def check_prices(self, poll, board):
        """Was the original number and price still there two minutes later? Any doubt is unresolved, not a fill."""
        for (m, gid), f in list(self.pending.items()):
            if poll["r"] <= f.get("opening_row", 0):
                continue
            group = board.get((gid, f["book"]), [])
            status = "unresolved"
            if (not f.get("missing_opening_poll") and poll["status"] == "ok" and len(group) == 1
                    and 0 < seconds(poll["receipt_utc"], f["last_receipt"]) <= POLICY["max_gap_seconds"]):
                q = group[0][0]
                side = "price1" if f["side"] == "over" else "price2"
                original = f["price_over"] if f["side"] == "over" else f["price_under"]
                if q["suspended"]:
                    status = "suspended"
                elif usable(q, poll):
                    if q["point"] != f["open"] or q[side] != original:
                        status = "changed"
                    elif seconds(poll["receipt_utc"], f["receipt_utc"]) >= POLICY["retention_seconds"]:
                        status = "retained"
                    else:
                        f["last_receipt"] = poll["receipt_utc"]
                        continue
            del self.pending[m, gid]
            self.model[m].add("price_check", game_id=gid, book=f["book"], status=status, poll_id=poll["poll_id"], receipt_utc=poll["receipt_utc"],
                              paper_units=int(status == "retained"), stake=0)

    # ------------------------------------------------------------------ closing quotes and games never listed
    def finish(self, grace=150):
        t = self.clock()
        for key, o in list(self.first.items()):
            if key in self.closed or key in self.failed or o["quote"] is None:
                continue
            try:
                self.close(key, o, t, dt.timedelta(seconds=grace))
            except BAD as e:
                self.trouble(key, e)
        for g in self.schedule():
            key = (g["game_id"], POLICY["primary_book"])
            # Without a tip time, the game is over by 5 AM Eastern the next day.
            tip = g.get("tip_utc") or g.get("date") and iso(dt.datetime.combine(dt.date.fromisoformat(g["date"]) + dt.timedelta(days=1), dt.time(5), EAST))
            if tip and key not in self.first and stamp(self.activated) < stamp(tip) < t - dt.timedelta(seconds=grace):
                state = self.states.at(g["game_id"], tip)
                self.first[key] = o = dict(game_id=key[0], book=key[1], eligible=False, reason="no_listing_by_tip", quote_receipt_utc=None, tip_utc=tip,
                                           team1=g.get("team1"), team2=g.get("team2"), quote=None, state_sha256=state and state["state_sha256"], stake=0)
                self.opp.add("first", **o)

    def close(self, key, o, t, grace):
        (gid, book), q = key, o["quote"]
        x = self.seen.get(key) or dict(tip=q["commence_utc"], events={q["pl_event"]})
        tip = x["tip"]                                      # the latest scheduled time that was shown
        if t < stamp(tip) + grace:
            return
        events = sorted(x["events"] | {q["pl_event"]})
        rows = [dict(r) for r in self.db.execute(
            f"SELECT q.*,p.receipt_utc,p.status,p.clock_warning FROM quotes q JOIN polls p USING(poll_id) WHERE q.pl_event IN ({','.join('?' * len(events))}) AND q.book=? "
            "AND q.market='total' AND p.completed_utc IS NOT NULL ORDER BY p.rowid DESC LIMIT 800", (*events, book))]
        window = [r for r in rows if r["commence_utc"] and 0 < seconds(tip, r["receipt_utc"]) <= POLICY["close_window_seconds"]]
        copies = Counter(r["poll_id"] for r in window)
        good = next((r for r in window if copies[r["poll_id"]] == 1 and stamp(r["receipt_utc"]) > stamp(o["quote_receipt_utc"]) and usable(r, r)), None)
        self.closed[key] = tip
        self.closes.add("close", game_id=gid, book=book, status="proxy" if good else "missing", tip_utc=tip, revised=any(
            e["body"]["game_id"] == gid and e["body"]["book"] == book for e in self.closes.entries), receipt_utc=good and good["receipt_utc"],
            quote=good and {k: good[k] for k in TERMS}, polls_in_window=len(copies), stake=0)

    def counts(self):
        """Counts and failures only. Nothing here says how any forecast did."""
        f = [o for (_, b), o in self.first.items() if b == POLICY["primary_book"]]
        out = dict(first_quotes=len(f), eligible=sum(o["eligible"] for o in f), reasons=dict(Counter(o["reason"] for o in f if o["reason"])),
                   unmapped_listings=len(self.stray), closes_due=len(self.closed), closes_missing=sum(b["status"] == "missing" for b in {(e["body"]["game_id"], e["body"]["book"]): e["body"] for e in self.closes.entries}.values()),
                   engine_errors=sum(e["kind"] == "engine_error" for e in self.opp.entries))
        for m in self.active:
            k = Counter(e["kind"] for e in self.model[m].entries)
            out[m] = dict(activated_utc=self.active[m]["activated_utc"], forecasts=k["forecast"], abstained=k["abstain"],
                          eligible_forecasts=sum(e["kind"] == "forecast" and e["body"]["eligible"] and e["body"]["book"] == POLICY["primary_book"] for e in self.model[m].entries))
        return out


def code_state():
    """Commit and file hashes, so any later change of the running code is on record."""
    import subprocess
    files = sorted(p for d in ("research_v5/ops", "research_v4/pregame", "research_v4/collector") for p in (ROOT / d).rglob("*.py") if not p.name.startswith("test_"))
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return dict(commit=commit, files_sha256=digest({str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}), policy_sha256=digest(POLICY))


def core_code():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in CORE}


def same_rules(entries, policy=None, code=None):
    """The rules never change after registration. Code that decides may change only through a recorded amendment."""
    reg = next(e["body"] for e in entries if e["kind"] == "registration")
    if digest(policy or POLICY) != reg["policy_sha256"]:
        raise SystemExit(f"{reg['model']}: policy.json is not the registered one; not starting")
    agreed = next((e["body"]["core_sha256"] for e in reversed(entries) if e["kind"] in ("registration", "amendment")), None)
    code = code or core_code()
    if agreed != code:
        raise SystemExit(f"{reg['model']}: {', '.join(k for k in code if (agreed or {}).get(k) != code[k])} changed since registration; record it with activate --amend")


def live(max_seconds=None):
    from .ingest import match, schedule
    v5 = None
    if (OPS / "frozen/v5_frozen.json").exists():
        from research_v5.study.scorer import load
        v5 = load(OPS / "frozen/v5_frozen.json", V5_SHA)
    engine = Engine(match=match, schedule=schedule, v5=v5)
    for m in engine.active:
        same_rules(engine.model[m].entries)
    engine.opp.add("engine_start", code=code_state(), heads=heads(OPS / "journal"))
    began, checked, wrote = time.monotonic(), 0., 0.
    print("engine started", json.dumps(engine.counts()), flush=True)
    while (max_seconds is None or time.monotonic() - began < max_seconds) and not (OPS / "engine.pause").exists():
        n = engine.step()
        t = time.monotonic()
        if n or t - checked > 30:
            engine.finish()
            checked = t
        if n or t - wrote > 60:
            wrote = t
            tmp = OPS / "engine_status.json.part"
            tmp.write_text(json.dumps(dict(updated_utc=iso(now()), last_poll=engine.prev and engine.prev["receipt"], **engine.counts())))
            tmp.replace(OPS / "engine_status.json")
        time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max-seconds", type=int)
    live(parser.parse_args().max_seconds)
