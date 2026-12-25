"""Prove the private backup from outside: clone it afresh, compare it with this host in both directions, and check the journals'
chains here. A journal in the clone must be the beginning of the one here, so an intact chain here is an intact chain there."""
import json
from pathlib import Path
import subprocess
import sys
import time

from .journal import OPS, ROOT, iso, now, read


def entries(folder, tries=3):
    """Length of one chain. The engine may be writing a line at this moment, so damage has to be there three times."""
    for left in reversed(range(tries)):
        try:
            return len(read(folder))
        except Exception:
            if not left:
                raise
            time.sleep(0.5)


def main():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/backup_private.py"), "--verify"], capture_output=True, text=True)
    out = dict(checked_utc=iso(now()), ok=r.returncode == 0)
    try:
        out.update(json.loads(r.stdout.strip().splitlines()[-1]))
    except (ValueError, IndexError):
        out.update(ok=False, error=(r.stderr or r.stdout).strip()[-300:])
    out["journal_entries"] = {}
    for d in sorted((OPS / "journal").glob("*")) if (OPS / "journal").exists() else []:
        try:
            out["journal_entries"][d.name] = entries(d)
        except Exception as e:
            out["ok"], out["journal_entries"][d.name] = False, f"{type(e).__name__}: {e}"[:200]
    (OPS / "restore_check.json").write_text(json.dumps(out))
    print(json.dumps(out))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
