"""Prove the private backup from outside: clone it afresh, compare it with this host, and check the journals' chains there."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .journal import OPS, ROOT, iso, now, read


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
            out["journal_entries"][d.name] = len(read(d))
        except Exception as e:
            out["ok"], out["journal_entries"][d.name] = False, f"{type(e).__name__}: {e}"[:200]
    (OPS / "restore_check.json").write_text(json.dumps(out))
    print(json.dumps(out))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
