"""Back up the private logs to the private repository, and prove they arrived.

    python3 scripts/backup_private.py             copy, commit, push, check the remote commit
    python3 scripts/backup_private.py --restore   bring the backup into data/raw, newer local files win
    python3 scripts/backup_private.py --verify    clone the remote afresh and compare it with local files

Exit status 0 means the remote branch holds the commit that was printed. Anything else is a failure:
2 = the other host's commits could not be merged, 3 = push not accepted, 4 = remote does not match,
5 = a log was changed in both places and both versions were kept, 6 = no usable clone.
Nothing here goes into the public repository, and no push is ever forced.
"""
import argparse
import csv
import datetime as dt
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parents[1]
FOLDERS = ("spreads parlay leans bookiebeats player_impact shootyhoops propline 4codds cbbd cbbd_validation "
           "torvik_prior wagers independent_audit private_collector_v4 v5_ops").split()
SKIP_NAMES = {"collector.lock"}
SKIP_SUFFIX = (".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal", ".tmp", ".part", ".lock")
SKIP_FOLDERS = ("data/raw/v5_ops/raw/",)                    # downloads that can be fetched again
APPEND_ONLY = ("propline/daily/", "propline/quote_polls.txt", "propline/availability/daily/", "v5_ops/journal/",
               "private_collector_v4/export/")
# Spreads and moneylines are already in propline/daily. Rejections are kept as counts, they would be 500,000 rows a day.
TABLES = {"polls": "SELECT * FROM polls WHERE poll_id=? ORDER BY rowid",
          "quotes": "SELECT * FROM quotes WHERE poll_id=? AND (market='total' OR valid=0) ORDER BY rowid",
          "reject_counts": "SELECT poll_id,book,market,reason,COUNT(*) n FROM rejects WHERE poll_id=? GROUP BY 1,2,3,4 ORDER BY 2,3,4"}


class Failure(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def git(repo, *args, ok=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if ok and r.returncode:
        raise Failure(6, f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def branch_of(repo):
    if not (repo / ".git").exists():
        raise Failure(6, f"no clone at {repo}")
    name = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if name == "HEAD":
        raise Failure(6, "the private clone is not on a branch")
    return name


def remote_sha(repo, branch):
    r = git(repo, "ls-remote", "origin", f"refs/heads/{branch}", ok=False)
    if r.returncode:
        raise Failure(4, "could not read the remote branch: " + r.stderr.strip()[-300:])
    return r.stdout.split()[0] if r.stdout.strip() else None


def merge_remote(repo, branch):
    """Bring in what another host pushed. A plain merge, never a rebase or a reset."""
    if remote_sha(repo, branch) is None:
        return False
    git(repo, "fetch", "-q", "origin", branch)
    if git(repo, "merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD", ok=False).returncode == 0:
        return False
    r = git(repo, "merge", "-q", "--no-edit", "FETCH_HEAD", ok=False)
    if r.returncode:
        git(repo, "merge", "--abort", ok=False)
        raise Failure(2, "another host's commits conflict with this one, nothing was pushed: " + r.stdout.strip()[-400:])
    return True


def past_versions(repo, rel):
    """Blob ids this path has had in the backup before now."""
    out = git(repo, "log", "--format=", "--raw", "--no-abbrev", "-m", "HEAD", "--", rel).stdout
    return {f.split()[k] for f in out.splitlines() if f.startswith(":") for k in (2, 3)}


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def decide(new, old, rel, repo):
    """'copy' when new continues or replaces old, 'keep' when old is the later one, 'both' when they split."""
    if new == old:
        return "same"
    if new.startswith(old):
        return "copy"
    if old.startswith(new):
        return "keep"
    if rel.endswith((".gz", ".txt", ".jsonl")) and any(rel.startswith("data/raw/" + p) for p in APPEND_ONLY):
        return "both"
    return "keep" if blob(new) in past_versions(repo, rel) else "copy"


def local_files(root):
    for folder in FOLDERS:
        base = root / "data/raw" / folder
        for p in sorted(base.rglob("*")) if base.is_dir() else []:
            rel = str(p.relative_to(root))
            if p.is_file() and p.name not in SKIP_NAMES and not p.name.endswith(SKIP_SUFFIX) and not rel.startswith(SKIP_FOLDERS):
                yield p, rel


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def export_telemetry(root):
    """Collector database as append-only daily files, which git stores as small additions.
    One compressed block per backup. The position is read from the files themselves."""
    source = root / "data/raw/private_collector_v4/collector_v4.sqlite3"
    if not source.exists():
        return 0
    out = root / "data/raw/private_collector_v4/export"
    out.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    added = 0
    try:
        db.execute("BEGIN")
        done = db.execute("SELECT COALESCE(MAX(rowid),0) FROM polls").fetchone()[0]
        if done and db.execute("SELECT completed_utc FROM polls WHERE rowid=?", (done,)).fetchone()[0] is None:
            done -= 1                                       # still in progress: next time
        # A new host starts a new database, so the position belongs to one database, named by its first poll.
        mark = out / "position.json"
        positions = json.loads(mark.read_text()) if mark.exists() else {}
        name = db.execute("SELECT poll_id FROM polls ORDER BY rowid LIMIT 1").fetchone()
        last = positions.get(name[0], 0) if name else 0
        if done <= last:
            return 0
        days = {}
        ids = db.execute("SELECT rowid, poll_id, started_utc FROM polls WHERE rowid>? AND rowid<=? ORDER BY rowid", (last, done)).fetchall()
        for _, pid, started in ids:
            days.setdefault(started[:10], []).append(pid)
        for day, pids in days.items():
            for table, sql in TABLES.items():
                text = io.StringIO()
                w = csv.writer(text, lineterminator="\n")
                n = 0
                for pid in pids:
                    for row in db.execute(sql, (pid,)):
                        w.writerow(row)
                        n += 1
                path = out / f"{day}_{table}.csv.gz"
                if not path.exists():
                    header = io.StringIO()
                    csv.writer(header, lineterminator="\n").writerow([c[0] for c in db.execute(sql, ("",)).description])
                    path.write_bytes(gzip.compress(header.getvalue().encode(), 6, mtime=0))
                if n:
                    with path.open("ab") as f:
                        f.write(gzip.compress(text.getvalue().encode(), 6, mtime=0))
                        f.flush()
                        os.fsync(f.fileno())
                added += n
        write(mark, json.dumps({**positions, name[0]: done}).encode())
    finally:
        db.close()
    return added


def copy_in(root, repo):
    kept, split, copied = [], [], 0
    for p, rel in local_files(root):
        data, dest = p.read_bytes(), repo / rel
        verdict = decide(data, dest.read_bytes(), rel, repo) if dest.exists() else "copy"
        if verdict == "copy":
            write(dest, data)
            copied += 1
        elif verdict == "keep":
            kept.append(rel)
        elif verdict == "both":
            other = dest.with_name(f"{dest.name}.split-{hashlib.sha256(data).hexdigest()[:10]}")
            write(other, data)
            split.append(rel)
    return copied, kept, split


def push(repo, branch, tries=4):
    for attempt in range(tries):
        head = git(repo, "rev-parse", "HEAD").stdout.strip()
        if remote_sha(repo, branch) == head:
            return head, False
        r = git(repo, "-c", "push.negotiate=true", "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}", ok=False)
        if r.returncode == 0:
            break
        why = r.stderr.strip()[-400:]
        if "non-fast-forward" in why or "fetch first" in why or "rejected" in why:
            merge_remote(repo, branch)
        elif attempt + 1 < tries:
            time.sleep(2 ** (attempt + 1))
    else:
        raise Failure(3, "the push was not accepted: " + why)
    head = git(repo, "rev-parse", "HEAD").stdout.strip()
    there = remote_sha(repo, branch)
    if there != head:
        raise Failure(4, f"remote is at {there}, expected {head}")
    return head, True


def backup(root, repo):
    branch = branch_of(repo)
    if branch == "main" and not os.environ.get("BB_BACKUP_ALLOW_MAIN"):
        raise Failure(6, "refusing to push main; check out the working branch")
    with (repo / ".git/backup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        merged = merge_remote(repo, branch)
        rows = export_telemetry(root)
        copied, kept, split = copy_in(root, repo)
        git(repo, "add", "-A", "data")
        if git(repo, "diff", "--cached", "--quiet", ok=False).returncode:
            git(repo, "commit", "-q", "-m", f"Backup {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%MZ}")
        head, pushed = push(repo, branch)
    if kept:
        print(f"backup: {len(kept)} files are newer in the backup and were left alone, for example {kept[0]}")
    print(f"backup: {'pushed' if pushed else 'nothing new, remote already has'} {head[:7]} on {branch}, confirmed on the remote. "
          f"{copied} files updated, {rows} collector rows added{', merged another host' if merged else ''}")
    if split:
        raise Failure(5, f"changed in both places, both versions kept: {', '.join(split[:5])}")
    return head


def restore(root, repo):
    branch_of(repo)
    n = kept = 0
    for p, rel in local_files(repo):
        data, dest = p.read_bytes(), root / rel
        if dest.exists():
            here = dest.read_bytes()
            older = data != here and (data.startswith(here) or (not here.startswith(data) and blob(here) in past_versions(repo, rel)))
            verdict = "same" if data == here else "copy" if older else "keep"      # never backed up: it stays
        else:
            verdict = "copy"
        if verdict == "copy":
            write(dest, data)
            n += 1
        elif verdict != "same":
            kept += 1
    prior, cache = root / "data/raw/torvik_prior", root / "data/raw/torvik"
    if prior.is_dir():
        for p in prior.rglob("*"):
            if p.is_file() and not (cache / p.relative_to(prior)).exists():
                (cache / p.relative_to(prior)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, cache / p.relative_to(prior))
    print(f"backup: restored {n} files into data/raw, kept {kept} local files that are newer or not backed up yet")


def verify(root, repo):
    """Independent proof: a new clone from the remote, checked file by file against this host."""
    branch = branch_of(repo)
    url = git(repo, "remote", "get-url", "origin").stdout.strip()
    status = root / "data/raw/private_backup_status.json"
    last = json.loads(status.read_text()).get("last_ok_utc") if status.exists() else None
    last = dt.datetime.fromisoformat(last).timestamp() if last else float("inf")
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", branch, url, tmp + "/c"], capture_output=True, text=True)
        if r.returncode:
            raise Failure(4, "could not clone the remote: " + r.stderr.strip()[-300:])
        fresh = Path(tmp) / "c"
        head = git(fresh, "rev-parse", "HEAD").stdout.strip()
        same = behind = later = 0
        bad = []
        for p, rel in local_files(root):
            data, there = p.read_bytes(), fresh / rel
            if there.exists() and there.read_bytes() == data:
                same += 1
            elif there.exists() and data.startswith(there.read_bytes()):
                behind += 1                                 # rows written since the last backup
            elif p.stat().st_mtime > last - 60 and not any(rel.startswith("data/raw/" + a) for a in APPEND_ONLY):
                later += 1                                  # a file that is rewritten all the time, such as a status
            else:
                bad.append(rel)
        rows = 0
        for p in sorted((fresh / "data/raw/propline/daily").glob("*.gz")):
            with gzip.open(p, "rt") as f:                   # raises on a damaged file
                rows += sum(1 for _ in f)
    print(json.dumps(dict(remote=head, identical=same, behind_by_new_rows=behind, changed_since_backup=later, different=bad, odds_lines_readable=rows)))
    return not bad


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = Path(os.environ.get("BB_ROOT", HERE)).resolve()
    repo = Path(os.environ.get("BB_PRIVATE_BACKUP", root.parent / "bb-private-data")).resolve()
    status = root / "data/raw/private_backup_status.json"
    record = dict(checked_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    try:
        if args.restore:
            restore(root, repo)
            return 0
        if args.verify:
            branch_of(repo)
            with (repo / ".git/backup.lock").open("a") as lock:         # not while a backup is writing
                fcntl.flock(lock, fcntl.LOCK_EX)
                return 0 if verify(root, repo) else 4
        record.update(ok=True, commit=backup(root, repo), code=0)
        code = 0
    except Failure as e:
        print(f"backup: FAILED ({e.code}) {e}", file=sys.stderr)
        record.update(ok=False, code=e.code, error=str(e)[:300])
        code = e.code
    if not (args.restore or args.verify):
        old = json.loads(status.read_text()) if status.exists() else {}
        record["last_ok_utc"] = record["checked_utc"] if record.get("ok") else old.get("last_ok_utc")
        write(status, json.dumps(record).encode())
    return code


if __name__ == "__main__":
    raise SystemExit(main())
