"""Run one shift of the whole paper-trading host in the foreground.

    python -m research_v5.ops.supervise --max-seconds 3300 --wait 3900

One supervisor works and one may wait. The waiting one takes over the moment the working one ends its shift, which
happens right after a poll, so no two-minute slot is lost. It starts and watches the collector and the engine, and runs
the timed jobs: basketball ingestion, private backup, restore check, V4 weekly coefficients, V1 forward predictions.
Children end with the supervisor. Nothing keeps running outside it.
"""
import argparse
import ctypes
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

from .journal import OPS, ROOT, iso, now
from .host import BRANCH, supervisors
from . import status

LEASE, TRACK = "data/raw/v5_ops/lease.json", f"refs/remotes/origin/{BRANCH}"
LEASE_SECONDS = 180 * 60                                    # renewed every 55 minutes: two shifts can pass without GitHub
REPO = Path(os.environ.get("BB_PRIVATE_BACKUP", ROOT.parent / "bb-private-data"))
ONE = {k: "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}
STATE = OPS / "supervisor_state.json"
SESSION = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID", "")


def say(*text):
    print(iso(now())[:19] + "Z", *text, flush=True)


def with_parent():
    """The kernel stops this child if the supervisor dies."""
    ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)


def spawn(args, log, env=None):
    with open(log, "ab") as f:
        return subprocess.Popen(args, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, preexec_fn=with_parent, env={**os.environ, **ONE, **(env or {})})


def host_id():
    path = OPS / "host_id.lock"                             # this name is never backed up
    if not path.exists():
        path.write_text(f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}")
    return path.read_text().strip()


class Unreachable(SystemExit):
    """The private repository did not answer, or changed under us. Worth another try, unlike a claim by another host."""


def private(*args, data=None, **env):
    try:
        r = subprocess.run(["git", "-C", str(REPO), *args], input=data, capture_output=True, text=True, timeout=60, env={**os.environ, **env})
    except subprocess.TimeoutExpired:
        raise Unreachable(f"git {args[0]} on the private repository took over 60 seconds") from None
    if r.returncode:
        raise Unreachable(f"git {args[0]} on the private repository failed: {r.stderr.strip()[-200:]}")
    return r.stdout.strip()


def lease_at(commit):
    return json.loads(private("show", f"{commit}:{LEASE}")) if private("ls-tree", commit, "--", LEASE) else None


def remote_lease():
    """The lease on the remote at this moment. The fetch also moves TRACK, the last state this clone knows the remote had."""
    private("fetch", "-q", "origin", f"+refs/heads/{BRANCH}:{TRACK}")
    return lease_at(TRACK)


def another_here():
    """A supervisor that runs on this machine from another copy of the repository."""
    for p in Path("/proc").glob("[0-9]*"):
        try:
            a = (p / "cmdline").read_bytes().split(b"\0")
            if b"research_v5.ops.supervise" in a and b"python" in a[0] and os.readlink(p / "cwd") != str(ROOT):
                return True
        except OSError:
            pass
    return False


def replaced(lease):
    """The lease came from this same cloud session. A session has one container, so that machine was replaced by this one."""
    return bool(SESSION) and lease.get("session") == SESSION and not another_here()


def lease_holder(lease):
    """Another machine that claimed the collector recently."""
    if not lease or lease["host"] == host_id() or lease.get("released") is True or since(lease["renewed_utc"]) >= LEASE_SECONDS or replaced(lease):
        return None
    return lease


def covers(lease, seconds):
    """This host's own claim outlasts a shift of this length, so nobody else can start before it ends."""
    return bool(lease) and lease["host"] == host_id() and not lease.get("released") and 0 <= since(lease["renewed_utc"]) < LEASE_SECONDS - seconds - 400


def publish_lease(expected, released=False):
    """Replace exactly the lease that was read, as a one-file commit on top of the remote. A competing claim makes the push fail.

    This is the only writer of the lease. The clone's index, files and branch are not touched; the next backup fast-forwards."""
    new = dict(host=host_id(), renewed_utc=iso(now()), released=released, session=SESSION)
    base = private("rev-parse", TRACK)
    if lease_at(base) != expected:
        raise Unreachable("the lease changed before the claim")
    with tempfile.TemporaryDirectory() as tmp:
        index = dict(GIT_INDEX_FILE=str(Path(tmp) / "index"))
        private("read-tree", base, **index)
        blob = private("hash-object", "-w", "--stdin", data=json.dumps(new))
        private("update-index", "--add", "--cacheinfo", f"100644,{blob},{LEASE}", **index)
        commit = private("commit-tree", private("write-tree", **index), "-p", base, "-m", "Release the collector" if released else "Claim the collector")
    private("push", "-q", "origin", f"{commit}:refs/heads/{BRANCH}")
    if remote_lease() != new:
        raise Unreachable("the claim was not confirmed by the remote")


def claim(take_over, seconds):
    """Nobody else may be polling, and the remote holds this host's claim before the first request of every shift."""
    try:
        lease = remote_lease()
        other = lease_holder(lease)
        if other and not take_over:
            raise SystemExit(f"another host holds the lease since {other['renewed_utc']}; not starting a second collector")
        publish_lease(lease)
    except Unreachable as e:
        if not covers(lease_at(TRACK), seconds):
            raise
        say(f"{e}; going on, the last confirmed claim covers this shift")


def claim_patiently(take_over, seconds, patience=1800):
    """Wait out an unreachable repository instead of giving up the shift. Returns what is left of the shift."""
    began = time.monotonic()
    while True:
        left = seconds - int(time.monotonic() - began)
        try:
            claim(take_over, left)
            return left
        except Unreachable as e:
            if time.monotonic() - began > min(patience, seconds - 300):
                raise
            say(f"{e}; trying again")
            time.sleep(15)


class Child:
    """A long-running process, restarted with growing pauses."""

    def __init__(self, name, args, env=None, log=None):
        self.name, self.args, self.env, self.log = name, args, env, log or OPS / f"{name}.log"
        self.p, self.pause, self.at, self.restarts, self.began = None, 2, 0, 0, 0

    def watch(self):
        """Returns the exit code once when the process ends."""
        if self.p is None:
            if time.monotonic() >= self.at:
                self.p, self.began = spawn(self.args(), self.log, self.env), time.monotonic()
            return None
        code = self.p.poll()
        if code is not None:
            self.p = None
            self.pause = 2 if time.monotonic() - self.began > 300 else min(300, self.pause * 2)
            self.at = time.monotonic() + self.pause
            self.restarts += 1
            say(f"{self.name} ended with {code}, next start in {self.pause}s")
        return code

    def stop(self, wait=15):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(wait)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.p = None


class Job:
    """A timed command. One copy at a time, a limit on its run time, and the last result kept."""

    def __init__(self, name, args, due, limit=1200, ok=(0,)):
        self.name, self.args, self.due, self.limit, self.ok = name, args, due, limit, ok
        self.p = None

    def watch(self, book, start=True):
        r = book.setdefault(self.name, {})
        if self.p is None:
            if start and self.due(r):
                say("start", self.name)
                r["started_utc"] = iso(now())
                self.p, self.began = spawn(self.args, OPS / f"job_{self.name}.log"), time.monotonic()
            return
        code = self.p.poll()
        if code is None and time.monotonic() - self.began > self.limit:
            self.p.kill()
            code = self.p.wait()
        if code is not None:
            self.p = None
            r.update(finished_utc=iso(now()), code=code, seconds=round(time.monotonic() - self.began, 1), failures=0 if code in self.ok else r.get("failures", 0) + 1)
            if code in self.ok:
                r["last_ok_utc"] = r["finished_utc"]
            say("done" if code in self.ok else "FAILED", self.name, f"code {code} in {r['seconds']}s")


def since(value):
    return (now() - dt.datetime.fromisoformat(value.replace("Z", "+00:00"))).total_seconds() if value else 1e9


def every(seconds, retry=300):
    """Due `seconds` after the last good run; after a failure, wait `retry` first."""
    return lambda r: since(r.get("last_ok_utc")) >= seconds and since(r.get("finished_utc")) >= (retry if r.get("failures") else 0)


def at_times(*times, late=3600 * 3):
    """Due once after each UTC time of day, and dropped when more than `late` seconds have passed."""
    def due(r):
        t = now()
        for h, m in times:
            slot = t.replace(hour=h, minute=m, second=0, microsecond=0)
            if 0 <= (t - slot).total_seconds() < late and since(r.get("started_utc")) > (t - slot).total_seconds():
                return True
        return False
    return due


def jobs(only=None):
    py = sys.executable
    out = [Job("ingest", [py, "-m", "research_v5.ops.ingest", "run"], every(3300)),
           Job("backup", [py, "scripts/backup_private.py"], every(1500, 120), limit=600),
           Job("v4_weekly", [py, "-m", "research_v5.ops.v4_weekly"], every(6 * 3600, 1800), limit=3000),
           Job("restore_check", [py, "-m", "research_v5.ops.restore_check"], every(12 * 3600, 1800), limit=900),
           Job("audit_openers", [py, "-m", "research_v5.ops.audit_openers"], every(3500, 1800), limit=600),
           Job("v1_predict", ["python3", "src/forward_log.py", "predict"], at_times((10, 23), (21, 23))),
           Job("v1_publish", [py, "-m", "research_v5.ops.publish_v1"], at_times((10, 45), (21, 45)), limit=300)]
    return [j for j in out if only is None or j.name in only]


REGISTERED = []


def registered():
    if not REGISTERED and find_registration():
        REGISTERED.append(1)
    return bool(REGISTERED)


def find_registration():
    return any((OPS / "journal" / m).glob("*.jsonl") for m in ("v3", "v4", "v5") if (OPS / "journal" / m).exists()) and any(
        '"kind":"registration"' in p.read_text() for m in ("v3", "v4", "v5") for p in (OPS / "journal" / m).glob("*.jsonl"))


def last_poll_age():
    try:
        db = sqlite3.connect((OPS.parent / "private_collector_v4/collector_v4.sqlite3").resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        a, hold = db.execute("SELECT MAX(completed_utc),(SELECT pause_until_epoch FROM polls ORDER BY rowid DESC LIMIT 1) FROM polls").fetchone()
        db.close()
        return 0 if (hold or 0) > time.time() else since(a)
    except sqlite3.Error:
        return 0


def prune():
    """Drop quotes older than 4 days from the working database once they are in the private repository.

    `exported` is in the status only when the last backup succeeded: the export was read back to its end and the remote
    confirmed the commit that holds it."""
    path = OPS.parent / "private_collector_v4/collector_v4.sqlite3"
    b = status.load(OPS.parent / "private_backup_status.json") or {}
    if not path.exists() or not b.get("ok") or not b.get("exported"):
        return
    db = sqlite3.connect(path, timeout=30)
    try:
        name = db.execute("SELECT poll_id FROM polls ORDER BY rowid LIMIT 1").fetchone()
        saved = b["exported"].get(name[0], 0) if name else 0
        old = iso(now() - dt.timedelta(days=4))
        with db:
            for table in ("quotes", "rejects"):
                db.execute(f"DELETE FROM {table} WHERE poll_id IN (SELECT poll_id FROM polls WHERE rowid<=? AND completed_utc<?)", (saved, old))
    finally:
        db.close()


def write_state(book):
    tmp = STATE.with_suffix(".json.part")
    tmp.write_text(json.dumps(book))
    tmp.replace(STATE)


def guarded(job):
    """A report or a clean-up must never stop collection."""
    try:
        job()
    except (Exception, Unreachable) as e:
        say(getattr(job, "__name__", "job"), "failed:", type(e).__name__, str(e)[:100])


def shift(seconds, take_over=False):
    seconds = claim_patiently(take_over, seconds)
    book = status.load(STATE) or {}
    book.update(pid=os.getpid(), shift_started_utc=iso(now()), shift_seconds=seconds)
    end = time.monotonic() + seconds
    guarded(prune)
    collector = Child("collector", lambda: [sys.executable, "src/poll_propline.py", "--max-seconds", str(max(1, int(end - time.monotonic())))],
                      dict(PROPLINE_API_KEY=os.environ.get("PROPLINE_API_KEY", "proxy-injected"), CBB_AUDIT_V4="1"), OPS.parent / "propline/collector.log")
    engine = Child("engine", lambda: [sys.executable, "-m", "research_v5.ops.engine"])
    timed, wrote = jobs(), 0
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    say(f"shift of {seconds}s started, host {host_id()}")
    while not stop:
        code = collector.watch()
        if code == 0 and time.monotonic() >= end:
            break
        if time.monotonic() >= end + 400:
            say("the collector did not end its shift in time")
            break
        if collector.p and time.monotonic() - collector.began > 400 and last_poll_age() > 400:
            say("no completed poll for 400 seconds, restarting the collector")
            collector.stop()
        if registered() and not (OPS / "engine.pause").exists():
            engine.watch()
            e = status.load(OPS / "engine_status.json") or {}
            if engine.p and time.monotonic() - engine.began > 300 and since(e.get("updated_utc")) > 300:
                say("the engine is not writing its status, restarting it")
                engine.stop()
        for j in timed:
            j.watch(book, start=time.monotonic() < end - 60)
        if time.monotonic() - wrote > 30:
            wrote = time.monotonic()
            book.update(updated_utc=iso(now()), collector_restarts=collector.restarts, engine_restarts=engine.restarts)
            for report in (lambda: write_state(book), status.write):
                guarded(report)
        time.sleep(0.5)
    time.sleep(0 if stop else 4)                            # the engine reads the last poll
    collector.stop()
    engine.stop()
    return timed, book, bool(stop)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max-seconds", type=int, default=3300)
    parser.add_argument("--wait", type=int, default=0, help="seconds to stand by for a working supervisor to finish")
    parser.add_argument("--take-over", action="store_true", help="ignore another host's lease; only when that host is known to be stopped")
    a = parser.parse_args()
    OPS.mkdir(parents=True, exist_ok=True)
    os.environ["CBB_ROLE"] = "supervisor"
    lock = (OPS / "supervisor.lock").open("a")
    began = time.monotonic()
    waiting = False
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() - began >= a.wait:
                raise SystemExit("a supervisor is already working" + (", standby time is over" if waiting else ""))
            if not waiting:
                say("standing by")
                waiting = True
            time.sleep(0.5)
    timed, book, stopped = shift(a.max_seconds, a.take_over)
    lock.close()                                            # the standby starts here
    say("shift stopped" if stopped else "shift complete")
    if stopped and len(supervisors()) < 2:                  # no standby here: another host may start at once
        guarded(lambda: publish_lease(remote_lease(), released=True))
    deadline = time.monotonic() + 600
    while any(j.p for j in timed) and time.monotonic() < deadline:
        for j in timed:
            j.watch(book, start=False)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
