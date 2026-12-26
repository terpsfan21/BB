"""Two private files for the dashboard: status.json (clocks, counts, failures) and monitor.json (first quotes of coming games).

Blinded on purpose: neither holds a forecast, a later line, a close or a result. For V3, V4 and V5 the monitor says only
whether a forecast was recorded."""
import datetime as dt
import json
from pathlib import Path
import shutil
import sqlite3

from .journal import OPS, ROOT, iso, now
from .engine import POLICY, TELEMETRY

RAW = OPS.parent


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def coverage(db, start, end, interval=120, job="odds"):
    """Share of scheduled slots with a completed poll in [start, end)."""
    a, b = int(start.timestamp()) // interval, int(end.timestamp()) // interval
    rows = db.execute("SELECT slot,status,completed_utc FROM polls WHERE job=? AND slot>=? AND slot<?", (job, a, b)).fetchall()
    good = {r[0] for r in rows if r[1] in ("ok", "empty") and r[2]}
    gaps, begin = [], None
    for s in range(a, b + 1):
        missing = s < b and s not in good
        if missing and begin is None:
            begin = s
        if not missing and begin is not None:
            gaps.append(dict(start=iso(dt.datetime.fromtimestamp(begin * interval, dt.timezone.utc)), slots=s - begin))
            begin = None
    return dict(expected=b - a, completed=len(good), ratio=round(len(good) / (b - a), 4) if b > a else None, duplicates=len(rows) - len({r[0] for r in rows}), gaps=gaps[-20:])


def slots(db, first, closed, interval=120):
    """One mark per two-minute slot over the last day, oldest first: 1 polled, 0 missed, - before this collector began."""
    b = int(closed.timestamp()) // interval
    good = {r[0] for r in db.execute("SELECT slot FROM polls WHERE job='odds' AND slot>=? AND slot<? AND status IN ('ok','empty') AND completed_utc IS NOT NULL", (b - 720, b))}
    f = int(first.timestamp()) // interval
    return dict(end_utc=iso(closed), marks="".join("1" if s in good else "-" if s < f else "0" for s in range(b - 720, b)))


def build(started=None):
    t = now()
    out = dict(updated_utc=iso(t), policy=POLICY["cohort"], stake=0, release_utc=POLICY["release_utc"])
    if TELEMETRY.exists():
        db = sqlite3.connect(TELEMETRY.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            first = db.execute("SELECT MIN(due_utc) FROM polls WHERE job='odds'").fetchone()[0]
            first = dt.datetime.fromisoformat(first.replace("Z", "+00:00")) if first else t
            closed = t.replace(second=0, microsecond=0) - dt.timedelta(minutes=t.minute % 2)
            midnight = t.replace(hour=0, minute=0, second=0, microsecond=0)
            last = db.execute("SELECT receipt_utc,status,http_status,elapsed_ms,daily_remaining,daily_limit,listings,accepted FROM polls WHERE job='odds' AND completed_utc IS NOT NULL ORDER BY rowid DESC LIMIT 1").fetchone()
            ok = db.execute("SELECT receipt_utc FROM polls WHERE job='odds' AND status='ok' ORDER BY rowid DESC LIMIT 1").fetchone()
            out["collector"] = dict(
                running_since=iso(first), last_poll=dict(zip("receipt_utc status http_status elapsed_ms remaining limit listings accepted".split(), last)) if last else None,
                last_success_utc=ok and ok[0], today=coverage(db, max(midnight, first), closed), last_24h=coverage(db, max(closed - dt.timedelta(days=1), first), closed),
                since_start=coverage(db, first, closed), slots=slots(db, first, closed),
                errors_24h=dict(db.execute("SELECT status,COUNT(*) FROM polls WHERE started_utc>=? AND status NOT IN ('ok','empty') GROUP BY 1", (iso(t - dt.timedelta(days=1)),)).fetchall()),
                clock_warnings_24h=db.execute("SELECT COUNT(*) FROM polls WHERE started_utc>=? AND clock_warning=1", (iso(t - dt.timedelta(days=1)),)).fetchone()[0],
                availability_last_utc=(db.execute("SELECT receipt_utc FROM polls WHERE job='injuries' AND status IN ('ok','empty') ORDER BY rowid DESC LIMIT 1").fetchone() or [None])[0])
            pid = db.execute("SELECT poll_id,receipt_utc FROM polls WHERE job='odds' AND status='ok' ORDER BY rowid DESC LIMIT 1").fetchone()
            if pid:
                rows = db.execute("SELECT book,market,COUNT(*),SUM(valid),SUM(suspended) FROM quotes WHERE poll_id=? GROUP BY 1,2", (pid[0],)).fetchall()
                out["board"] = [dict(zip(("book", "market", "listed", "usable", "suspended"), r)) for r in rows]
        finally:
            db.close()
    for name, path in dict(engine=OPS / "engine_status.json", ingest=OPS / "ingest_status.json", backup=RAW / "private_backup_status.json",
                           supervisor=OPS / "supervisor_state.json", verify=OPS / "restore_check.json", audit=OPS / "opener_audit.json").items():
        out[name] = load(path)
    (out["audit"] or {}).pop("settled", None)
    weeks = sorted(p.stem for p in (OPS / "v4").glob("20*.json"))
    out["v4_weeks_sealed"] = weeks
    disk = shutil.disk_usage(ROOT)
    out["disk_free_gb"] = round(disk.free / 1e9, 1)
    return out


def shown(firsts):
    """DraftKings' first line, and other books' only if they came no later. A later line would show which way the market is moving."""
    dk = min((b["quote_receipt_utc"] for b in firsts if b["book"] == POLICY["primary_book"]), default="9")
    return [b for b in firsts if b["quote_receipt_utc"] <= dk]


def monitor(ahead=5):
    """First observed line of each coming game, next to the basketball projection that was sealed before it."""
    from .ingest import schedule
    t = now()
    firsts, kinds, active = {}, {}, {}
    for stream in ("opportunities", "v3", "v4", "v5"):
        folder = OPS / "journal" / stream
        for path in sorted(folder.glob("*.jsonl")) if folder.exists() else []:
            for line in path.read_text().splitlines():
                e = json.loads(line)
                b = e["body"]
                if e["kind"] == "first" and b["quote"]:
                    firsts.setdefault(b["game_id"], []).append(b)
                elif e["kind"] in ("forecast", "abstain"):
                    kinds[stream, b["game_id"], b["book"]] = "recorded" if e["kind"] == "forecast" else "abstained: " + str(b["reason"])
                elif e["kind"] == "registration":
                    active[stream] = b["activated_utc"]
    sealed = {}
    for path in sorted((OPS / "states").glob("*/*.jsonl")):
        if path.parent.name >= (t - dt.timedelta(days=1)).date().isoformat():
            for line in path.read_text().splitlines():
                x = json.loads(line)
                sealed[str(x["game_id"])] = x
    rows = []
    for g in schedule():
        tip = g.get("tip_utc")
        if tip and not iso(t) < iso(dt.datetime.fromisoformat(tip.replace("Z", "+00:00"))) < iso(t + dt.timedelta(days=ahead)):
            continue
        x = sealed.get(g["game_id"])
        quotes = [dict(book=b["book"], line=b["quote"]["point"], over=b["quote"]["price1"], under=b["quote"]["price2"], first_seen_utc=b["quote_receipt_utc"],
                       book_time_utc=b["quote"]["book_ts_utc"], decision_seconds=round((dt.datetime.fromisoformat(b["decided_utc"].replace("Z", "+00:00")) - dt.datetime.fromisoformat(b["quote_receipt_utc"].replace("Z", "+00:00"))).total_seconds(), 1),
                       eligible=b["eligible"], reason=b["reason"], **{m: kinds.get((m, g["game_id"], b["book"]), "not registered" if m not in active else "none") for m in ("v3", "v4", "v5")})
                  for b in shown(firsts.get(g["game_id"], []))]
        rows.append(dict(game_id=g["game_id"], away=g["team1"], home=g["team2"], tip_utc=tip, quotes=quotes, state=x["status"] if x else "not built yet", state_reason=x["reason"] if x else None,
                         state_sealed_utc=x["asof"] if x else None, projection=round(x["pre_model"], 1) if x and x["status"] == "ready" else None,
                         ratings_dated=min(r["rated"] for r in x["ratings"]) if x and x["status"] == "ready" else None))
    return dict(updated_utc=iso(t), models=active, games=sorted(rows, key=lambda r: (r["tip_utc"] or "9", r["game_id"])))


def write():
    data = build()
    try:
        m = monitor()
        tmp = OPS / "monitor.json.part"
        tmp.write_text(json.dumps(m))
        tmp.replace(OPS / "monitor.json")
    except ImportError as e:
        data["monitor_error"] = str(e)[:200]
    tmp = OPS / "status.json.part"
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(OPS / "status.json")
    return data


if __name__ == "__main__":
    print(json.dumps(write(), indent=1))
