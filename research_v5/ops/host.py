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


def frozen():
    """The files that decide a forecast, as named in the newest registration or amendment. Empty before registration."""
    names = set()
    for path in (OPS / "journal").glob("v[345]/*.jsonl"):
        for line in path.read_text().splitlines():
            if '"kind":"registration"' in line or '"kind":"amendment"' in line:
                names |= set(json.loads(line)["body"].get("core_sha256") or [])
    return sorted(names | {"research_v5/ops/policy.json"}) if names else []


def update():
    """Merge the working branch into the running code. A change to the registered rules or deciding code is never merged by itself."""
    git = lambda *a: sh("git", "-C", str(ROOT), *a)
    f = git("fetch", "-q", "origin", BRANCH)
    if f.returncode:
        return "code update skipped: " + f.stderr.strip()[-200:]
    names = frozen()
    if names and (changed := git("diff", "--name-only", "HEAD...FETCH_HEAD", "--", *names).stdout.split()):
        return f"code update REFUSED: the branch changes registered files {', '.join(changed)}; see 'Changing code after registration' in the README"
    r = git("merge", "-q", "--no-edit", "FETCH_HEAD")
    if r.returncode:
        git("merge", "--abort")
        return "code update skipped: " + (r.stderr or r.stdout).strip()[-200:]


def newest_backup():
    """On a new machine: put the private repository on the backup's branch, at its newest commit. -> what is wrong, or None.

    The platform may have checked out another branch, or an older state of this one. Nothing local is thrown away."""
    git = lambda *a: sh("git", "-C", str(REPO), *a)
    there = f"refs/remotes/origin/{BRANCH}"
    for step in (("fetch", "-q", "origin", f"+refs/heads/{BRANCH}:{there}"),
                 ("checkout", "-q", BRANCH) if git("rev-parse", "-q", "--verify", f"refs/heads/{BRANCH}").returncode == 0 else ("checkout", "-q", "-b", BRANCH, "--no-track", there),
                 ("merge", "-q", "--ff-only", there)):
        r = git(*step)
        if r.returncode:
            return f"private repository, git {step[0]}: {(r.stderr or r.stdout).strip()[-300:]}"


def prepare():
    if not (REPO / ".git").exists():
        print(f"MISSING {REPO}: clone terpsfan21/bb-private-data there on branch {BRANCH}, then run this again")
        return False
    if not (ROOT / ".venv/bin/python").exists():
        sh("uv", "venv", "-q", "--python", "3.12", str(ROOT / ".venv"))
        r = sh("uv", "pip", "install", "-q", "--python", str(ROOT / ".venv/bin/python"), "-r", str(ROOT / "research_v3/requirements.txt"))
        print("environment built" if r.returncode == 0 else "FAILED to build the environment: " + r.stderr[-300:])
    if not (OPS / "journal").exists():
        if error := newest_backup():
            print("NOT RESTORED, start nothing:", error)
            return False
        r = sh("python3", str(ROOT / "scripts/backup_private.py"), "--restore")
        print((r.stdout + r.stderr).strip()[-300:])
    if error := update():
        print(error)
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
    i = s.get("ingest") or {}
    for day, x in (i.get("slates") or {}).items():
        if x["scheduled"] and x["action"] != "later":
            new = x.get("newest_revision") or {}
            print(f"slate {day}: {x['ready']}/{x['scheduled']} ready, newest revision {new.get('name')} {new.get('ready')}/{new.get('games')}", f"REFUSED: {new['refused']}" if new.get("refused") else x["action"],
                  json.dumps(x["abstentions"]) if x.get("abstentions") else "")
    if i:
        print("ratings:", i.get("ratings_copy"), "| set aside:", ", ".join(i.get("excluded_ratings_clocks") or []) or "none")
    e = s.get("engine") or {}
    a = s.get("audit") or {}
    if a:
        print(f"opener audit {'ok' if a['ok'] else 'FOUND FAULTS'}, {age(a['checked_utc']):.0f} min ago", json.dumps(dict(draftkings=a.get("draftkings"), models=a.get("models"))))
        for f in a["faults"][:10]:
            print("  FAULT", f["check"], f["game_id"], f["book"])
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
