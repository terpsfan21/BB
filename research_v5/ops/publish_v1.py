"""Commit the V1 forward-test logs and the current journal hashes, and push them to the working branch. Never forced, no other paths.

The hashes show nothing of the forecasts. They prove later that no entry was added, changed or removed before this moment."""
import csv
import datetime as dt
import subprocess
import sys

from . import host
from .journal import OPS, ROOT, heads, iso, now

BRANCH = "claude/blissful-albattani-l3tll5"
TRAILER = "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_01YNAqEpp8Q9BbSzqzE3GXgT"


def git(*args, ok=True):
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


ANCHORS = ROOT / "research_v5/ops/anchors.csv"


def anchor():
    rows = [(iso(now()), stream, seq, h) for stream, (seq, h) in heads(OPS / "journal").items()]
    if rows:
        new = not ANCHORS.exists()
        with ANCHORS.open("a", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(([("published_utc", "stream", "entry", "sha256")] if new else []) + rows)


def main():
    if git("diff", "--cached", "--quiet", ok=False).returncode:
        sys.exit("other changes are staged; leaving everything alone")
    anchor()
    git("add", "--", "data/forward", *([str(ANCHORS)] if ANCHORS.exists() else []))
    if git("diff", "--cached", "--quiet", ok=False).returncode:
        git("commit", "-q", "-m", f"forward log: V1 signals and journal hashes {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%MZ}\n\n{TRAILER}")
    if error := host.update():
        sys.exit(error + "; nothing pushed")
    git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    head, there = git("rev-parse", "HEAD").stdout.strip(), git("ls-remote", "origin", f"refs/heads/{BRANCH}").stdout.split()[0]
    if head != there:
        sys.exit(f"remote is at {there}, expected {head}")
    print(f"published {head[:7]}")


if __name__ == "__main__":
    main()
