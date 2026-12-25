"""Commit the V1 forward-test logs this host has written and push them to the working branch. Never forced, no other paths."""
import datetime as dt
import subprocess
import sys

from .journal import ROOT

BRANCH = "claude/blissful-albattani-l3tll5"
TRAILER = "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_01YNAqEpp8Q9BbSzqzE3GXgT"


def git(*args, ok=True):
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def main():
    if git("diff", "--cached", "--quiet", ok=False).returncode:
        sys.exit("other changes are staged; leaving everything alone")
    git("add", "--", "data/forward")
    if git("diff", "--cached", "--quiet", ok=False).returncode:
        git("commit", "-q", "-m", f"forward log: V1 signals {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%MZ}\n\n{TRAILER}")
    git("fetch", "-q", "origin", BRANCH)
    if git("merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD", ok=False).returncode:
        if git("merge", "-q", "--no-edit", "FETCH_HEAD", ok=False).returncode:
            git("merge", "--abort", ok=False)
            sys.exit("the working branch has conflicting changes; nothing pushed")
    git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    head, there = git("rev-parse", "HEAD").stdout.strip(), git("ls-remote", "origin", f"refs/heads/{BRANCH}").stdout.split()[0]
    if head != there:
        sys.exit(f"remote is at {there}, expected {head}")
    print(f"published {head[:7]}")


if __name__ == "__main__":
    main()
