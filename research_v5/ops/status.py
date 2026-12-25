"""One private status file: clocks, counts and failures. It never reads forecasts, closes or results."""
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


def build(started=None):
    t = now()
    out = dict(updated_utc=iso(t), policy=POLICY["cohort"], stake=0, release_utc=POLICY["release_utc"])
    if TELEMETRY.exists():
        db = sqlite3.connect(TELEMETRY.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            first = db.execute("SELECT MIN(due_utc) FROM polls").fetchone()[0]
            first = dt.datetime.fromisoformat(first.replace("Z", "+00:00")) if first else t
            closed = t.replace(second=0, microsecond=0) - dt.timedelta(minutes=t.minute % 2)
            midnight = t.replace(hour=0, minute=0, second=0, microsecond=0)
            last = db.execute("SELECT receipt_utc,status,http_status,elapsed_ms,daily_remaining,daily_limit,listings,accepted FROM polls WHERE job='odds' AND completed_utc IS NOT NULL ORDER BY rowid DESC LIMIT 1").fetchone()
            ok = db.execute("SELECT receipt_utc FROM polls WHERE job='odds' AND status='ok' ORDER BY rowid DESC LIMIT 1").fetchone()
            out["collector"] = dict(
                running_since=iso(first), last_poll=dict(zip("receipt_utc status http_status elapsed_ms remaining limit listings accepted".split(), last)) if last else None,
                last_success_utc=ok and ok[0], today=coverage(db, max(midnight, first), closed), last_24h=coverage(db, max(closed - dt.timedelta(days=1), first), closed),
                since_start=coverage(db, first, closed),
                errors_24h=dict(db.execute("SELECT status,COUNT(*) FROM polls WHERE started_utc>=? AND status NOT IN ('ok','empty') GROUP BY 1", (iso(t - dt.timedelta(days=1)),)).fetchall()),
                clock_warnings_24h=db.execute("SELECT COUNT(*) FROM polls WHERE started_utc>=? AND clock_warning=1", (iso(t - dt.timedelta(days=1)),)).fetchone()[0],
                availability_last_utc=(db.execute("SELECT receipt_utc FROM polls WHERE job='injuries' AND status IN ('ok','empty') ORDER BY rowid DESC LIMIT 1").fetchone() or [None])[0])
            pid = db.execute("SELECT poll_id,receipt_utc FROM polls WHERE job='odds' AND status='ok' ORDER BY rowid DESC LIMIT 1").fetchone()
            if pid:
                rows = db.execute("SELECT book,market,COUNT(*),SUM(valid),SUM(suspended) FROM quotes WHERE poll_id=? GROUP BY 1,2", (pid[0],)).fetchall()
                out["board"] = [dict(zip(("book", "market", "listed", "usable", "suspended"), r)) for r in rows]
        finally:
            db.close()
    for name, path in dict(engine=OPS / "engine_status.json", ingest=OPS / "ingest_status.json", backup=RAW / "private_backup_status.json", lease=OPS / "lease.json",
                           supervisor=OPS / "supervisor_state.json", verify=OPS / "restore_check.json").items():
        out[name] = load(path)
    weeks = sorted(p.stem for p in (OPS / "v4").glob("20*.json"))
    out["v4_weeks_sealed"] = weeks
    disk = shutil.disk_usage(ROOT)
    out["disk_free_gb"] = round(disk.free / 1e9, 1)
    return out


def write():
    data = build()
    tmp = OPS / "status.json.part"
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(OPS / "status.json")
    return data


if __name__ == "__main__":
    print(json.dumps(write(), indent=1))
