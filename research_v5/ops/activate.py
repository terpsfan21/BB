"""Register models for zero-stake paper trading. Refuses unless every check passes at that moment.

    python -m research_v5.ops.activate v3 v4 [--check]
    python -m research_v5.ops.activate v3 v4 --amend "why the deciding code changed"

The registration is the first entry in each model's journal. Its time is the time of this command and cannot be set.
"""
import argparse
import datetime as dt
import fcntl
from hashlib import sha256
import json
import subprocess
import sys
import time

from research_v4.pregame.pricing import MODEL_SHA, PRE_SHA, VERSION, digest
from .engine import EAST, MODELS, POLICY, V5_SHA, core_code
from .journal import Journal, OPS, ROOT, iso, now, read
from . import status


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def ready_states(day):
    """Newest sealed file for a slate: games, ready."""
    files = sorted((OPS / f"states/{day}").glob("*.jsonl"))
    if not files:
        return 0, 0
    s = [json.loads(line) for line in files[-1].read_text().splitlines()]
    return len(s), sum(x["status"] == "ready" for x in s)


def checks(models, amend=False):
    t = now()
    s = status.build()
    c, out = s.get("collector") or {}, {}
    age = (t - dt.datetime.fromisoformat(c["last_success_utc"].replace("Z", "+00:00"))).total_seconds() if c.get("last_success_utc") else 1e9
    out["collector polled in the last 3 minutes"] = age < 180
    out["last hour of polls complete"] = recent_hour() >= 0.99
    out["request limit has room"] = bool(c.get("last_poll")) and (c["last_poll"]["remaining"] or 0) > 40
    out["V3 weights match the frozen hashes"] = (file_sha(ROOT / "work3/openers/expanded.json"), file_sha(ROOT / "work3/basket/v3a.json")) == (MODEL_SHA, PRE_SHA)
    today = t.astimezone(EAST).date()
    slates = {d: ready_states(d.isoformat()) for d in (today + dt.timedelta(days=k) for k in range(4))}
    built = {d: x for d, x in slates.items() if x[0]}
    out["sealed states ready for the coming slates (" + ", ".join(f"{d:%b %d} {r}/{g}" for d, (g, r) in built.items()) + ")"] = bool(built) and all(r / g >= 0.8 for g, r in built.values())
    i = s.get("ingest") or {}
    out["basketball inputs refreshed in the last 2 hours"] = bool(i.get("started_utc")) and (t - dt.datetime.fromisoformat(i["started_utc"].replace("Z", "+00:00"))).total_seconds() < 7200
    b = s.get("backup") or {}
    out["private backup confirmed in the last hour"] = bool(b.get("ok")) and (t - dt.datetime.fromisoformat(b["last_ok_utc"])).total_seconds() < 3600
    out["fresh-clone restore check passed today"] = bool((s.get("verify") or {}).get("ok")) and (t - dt.datetime.fromisoformat(s["verify"]["checked_utc"].replace("Z", "+00:00"))).total_seconds() < 86400
    head = git("rev-parse", "HEAD")
    out["code is committed"] = not git("status", "--porcelain", "--", "research_v2", "research_v3", "research_v4", "research_v5", "src", "scripts")
    remote = subprocess.run(["git", "-C", str(ROOT), "ls-remote", "origin", "refs/heads/claude/blissful-albattani-l3tll5"], capture_output=True, text=True).stdout.split()
    out["code is on GitHub"] = bool(remote) and git("merge-base", head, remote[0]) == head
    week = t.astimezone(EAST).date()
    week = (week - dt.timedelta(days=week.weekday())).isoformat()
    if "v4" in models or "v5" in models:
        out["V4 coefficients sealed for this week"] = (OPS / f"v4/{week}.json").exists()
    if "v5" in models:
        from research_v5.study.scorer import read_model
        try:
            read_model(OPS / "frozen/v5_frozen.json", V5_SHA)
            out["V5 parameters match the frozen hash"] = True
        except ValueError:
            out["V5 parameters match the frozen hash"] = False
    out["before the end of the window"] = t < dt.datetime.fromisoformat(POLICY["window_end_utc"].replace("Z", "+00:00"))
    for m in models:
        old = [e["body"] for e in read(OPS / "journal" / m) if e["kind"] == "registration"] if (OPS / "journal" / m).exists() else []
        if amend:
            out[f"{m} is registered with these rules"] = bool(old) and old[0]["policy_sha256"] == digest(POLICY)
        else:
            out[f"{m} not registered before"] = not old
    return out


def recent_hour():
    import sqlite3
    from .engine import TELEMETRY
    db = sqlite3.connect(TELEMETRY.resolve().as_uri() + "?mode=ro", uri=True)
    end = now().replace(second=0, microsecond=0)
    end -= dt.timedelta(minutes=end.minute % 2)
    try:
        return status.coverage(db, end - dt.timedelta(hours=1), end)["ratio"]
    finally:
        db.close()


def tests():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "research_v5/ops", "research_v4/collector", "research_v4/pregame", "research_v4/test_shadow.py"],
                       cwd=ROOT, capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["no output"])[-1]
    return r.returncode == 0 and "skipped" not in last, last       # a skipped test has not passed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="+", choices=MODELS)
    parser.add_argument("--check", action="store_true", help="run the checks and register nothing")
    parser.add_argument("--amend", metavar="REASON", help="for registered models: record a change of the deciding code; the rules themselves cannot change")
    a = parser.parse_args()
    result = checks(a.models, bool(a.amend))
    passed, line = tests()
    result[f"tests pass, none skipped ({line})"] = passed
    for k, v in result.items():
        print("PASS" if v else "FAIL", k)
    if not all(result.values()):
        raise SystemExit("not registered: a check failed")
    if a.check:
        return
    pause = OPS / "engine.pause"                            # a running engine stops for this, the supervisor starts it again
    pause.write_text("registering")
    lock = (OPS / "engine.lock").open("a")
    try:
        for _ in range(120):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.5)
        else:
            raise SystemExit("not registered: the engine did not release its lock")
        if a.amend:
            for m in a.models:
                e = Journal(OPS / "journal" / m).add("amendment", reason=a.amend, core_sha256=core_code(), source_commit=git("rev-parse", "HEAD"), checks=list(result), stake=0)
                print(f"amended {m} at {e['recorded_utc']}")
        else:
            register(a.models, list(result))
    finally:
        lock.close()
        pause.unlink(missing_ok=True)
    # A replacement machine without this entry would refuse to run the new code, so it goes to the private repository at once.
    r = subprocess.run(["python3", str(ROOT / "scripts/backup_private.py")], capture_output=True, text=True)
    print((r.stdout + r.stderr).strip()[-300:])
    if r.returncode:
        raise SystemExit("recorded here, but NOT BACKED UP: repair the backup now")


def register(models, passed):
    code = {str(p.relative_to(ROOT)): file_sha(p) for d in ("research_v5/ops", "research_v4/pregame", "research_v4/collector") for p in sorted((ROOT / d).rglob("*.py")) if not p.name.startswith("test_")}
    for m in models:
        j = Journal(OPS / "journal" / m)
        body = dict(model=m, activated_utc=iso(now()), policy=POLICY, policy_sha256=digest(POLICY), source_commit=git("rev-parse", "HEAD"), code_sha256=code, core_sha256=core_code(), checks=passed,
                    v3_version=VERSION, model_sha256=MODEL_SHA, pre_model_sha256=PRE_SHA, simulation=False, stake=0)
        if m == "v5":
            body["v5_sha256"] = V5_SHA
        if m == "v4":
            body["v4_rule"] = "v4-team-weekly-2026.1"
        e = j.add("registration", **body)
        print(f"registered {m} at {body['activated_utc']} entry {e['h'][:12]}")


if __name__ == "__main__":
    main()
