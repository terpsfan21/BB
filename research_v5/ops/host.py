"""One look at the host: update the code, say what is running, and say exactly what to start. It starts nothing itself.

    python3 research_v5/ops/host.py            (system Python is enough)

Prints one line per finding, then either "NOTHING TO START" or the commands to run as background tasks.
"""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "data/raw/v5_ops"
REPO = ROOT.parent / "bb-private-data"
BRANCH = "claude/blissful-albattani-l3tll5"
RUN = f"cd {ROOT} && exec .venv/bin/python -m research_v5.ops.supervise --max-seconds 3300"


def sh(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


def supervisors():
    """Process ids, oldest first, whose own command is the supervisor."""
    out = []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            a = (p / "cmdline").read_bytes().split(b"\0")
            if b"research_v5.ops.supervise" in a and b"python" in a[0] and os.readlink(p / "cwd") == str(ROOT):
                out.append((int((p / "stat").read_text().rsplit(")", 1)[1].split()[19]), int(p.name)))
        except (OSError, IndexError):
            pass
    return [pid for _, pid in sorted(out)]


def prepare():
    if not (REPO / ".git").exists():
        print(f"MISSING {REPO}: clone terpsfan21/bb-private-data there on branch {BRANCH}, then run this again")
        return False
    if not (ROOT / ".venv/bin/python").exists():
        sh("uv", "venv", "-q", "--python", "3.12", str(ROOT / ".venv"))
        r = sh("uv", "pip", "install", "-q", "--python", str(ROOT / ".venv/bin/python"), "-r", str(ROOT / "research_v3/requirements.txt"))
        print("environment built" if r.returncode == 0 else "FAILED to build the environment: " + r.stderr[-300:])
    if not (OPS / "journal").exists():
        r = sh("python3", str(ROOT / "scripts/backup_private.py"), "--restore")
        print((r.stdout + r.stderr).strip()[-300:])
    sh("git", "-C", str(ROOT), "fetch", "-q", "origin", BRANCH)
    r = sh("git", "-C", str(ROOT), "merge", "-q", "--no-edit", "FETCH_HEAD")
    if r.returncode:
        sh("git", "-C", str(ROOT), "merge", "--abort")
        print("code update skipped:", (r.stderr or r.stdout).strip()[-200:])
    print("code", sh("git", "-C", str(ROOT), "log", "-1", "--format=%h %s").stdout.strip())
    return True


def age(text):
    return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(text.replace("Z", "+00:00"))).total_seconds() / 60 if text else None


def report():
    try:
        s = json.loads((OPS / "status.json").read_text())
    except (OSError, ValueError):
        print("no status yet")
        return
    c = s.get("collector") or {}
    t = c.get("today") or {}
    print(f"last poll {age(c.get('last_success_utc')) or -1:.0f} min ago, today {t.get('completed')}/{t.get('expected')} slots, {(c.get('last_poll') or {}).get('remaining')} requests left")
    b = s.get("backup") or {}
    print(f"backup {'ok' if b.get('ok') else 'FAILED'}, last good {age(b.get('last_ok_utc')) or -1:.0f} min ago")
    for name, j in (s.get("supervisor") or {}).items():
        if isinstance(j, dict) and j.get("failures"):
            print(f"FAILING job {name}: {j['failures']} times in a row, code {j.get('code')}; see data/raw/v5_ops/job_{name}.log")
    e = s.get("engine") or {}
    print("engine", json.dumps({k: e.get(k) for k in ("updated_utc", "first_quotes", "eligible", "reasons")}))


def main():
    if not prepare():
        return
    report()
    n = len(supervisors())
    print(f"supervisors running: {n}")
    if n == 0:
        print("START BOTH, each as its own background task with the 2-hour time limit:")
        print("  " + RUN)
        print("  " + RUN + " --wait 3900")
    elif n == 1:
        print("START ONE standby as a background task with the 2-hour time limit:")
        print("  " + RUN + " --wait 3900")
    else:
        print("NOTHING TO START")


if __name__ == "__main__":
    main()
