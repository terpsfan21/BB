"""Back up the private logs to the private repository, and prove they arrived.

    python3 scripts/backup_private.py             copy, commit, push, check the remote commit
    python3 scripts/backup_private.py --restore   bring the backup into data/raw, newer local files win
    python3 scripts/backup_private.py --verify    clone the remote afresh and compare it with local files

Exit status 0 means the remote branch holds the commit that was printed. Anything else is a failure, and every failure
of a backup is written to data/raw/private_backup_status.json as ok: false with its reason:
2 = the other host's commits could not be merged, 3 = push not accepted, 4 = remote does not match or verify failed,
5 = a log was changed in both places and both versions were kept, or a journal here is shorter than its backup,
6 = no usable clone, 7 = an unexpected error or out of time, 8 = a file is too large for the remote.
Trouble with one file (5, 7, 8) never keeps the other files from being pushed first.
Nothing here goes into the public repository, and no push is ever forced.
"""
import argparse
import csv
import datetime as dt
import fcntl
import gzip
import hashlib
import io
from itertools import groupby
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import zlib

HERE = Path(__file__).resolve().parents[1]
FOLDERS = ("spreads parlay leans bookiebeats player_impact shootyhoops propline 4codds cbbd cbbd_validation "
           "torvik_prior wagers independent_audit private_collector_v4 v5_ops").split()
SKIP_NAMES = {"engine.pause", "lease.json"}                 # with *.lock below: they belong to one running host; supervise.py writes the lease
SKIP_SUFFIX = (".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal", ".tmp", ".part", ".lock")
SKIP_FOLDERS = ("data/raw/v5_ops/raw/",)                    # downloads that can be fetched again
APPEND_ONLY = ("propline/daily/", "propline/quote_polls.txt", "propline/availability/daily/", "v5_ops/journal/",
               "v5_ops/ingest_log.jsonl", "v5_ops/box_corrections.jsonl", "v5_ops/receipts.csv", "private_collector_v4/export/")
JOURNALS, EXPORT = "data/raw/v5_ops/journal/", "data/raw/private_collector_v4/export/"
MAX_BYTES = int(os.environ.get("BB_BACKUP_MAX_BYTES", 95_000_000))      # GitHub refuses a push that holds a file over 100 MB
SECONDS = int(os.environ.get("BB_BACKUP_SECONDS", 360))                 # less than the supervisor's limits (400 and 600), so a hang is still reported
END = time.monotonic() + SECONDS
MAX_LAG = 2 * 3600                                          # verify: oldest journal entry that may be missing from the backup
# Spreads and moneylines are already in propline/daily. Rejections are kept as counts, they would be 500,000 rows a day.
TABLES = {"polls": "SELECT * FROM polls WHERE poll_id=? ORDER BY rowid",
          "quotes": "SELECT * FROM quotes WHERE poll_id=? AND (market='total' OR valid=0) ORDER BY rowid",
          "reject_counts": "SELECT poll_id,book,market,reason,COUNT(*) n FROM rejects WHERE poll_id=? GROUP BY 1,2,3,4 ORDER BY 2,3,4"}


class Failure(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def call(*cmd):
    """Run a command within the time this process has left. A hanging git is stopped together with its helpers."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        out, err = p.communicate(timeout=max(1, END - time.monotonic()))
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise Failure(7, f"out of time after {SECONDS}s in {' '.join(cmd[:4])}") from None
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def git(repo, *args, ok=True):
    r = call("git", "-C", str(repo), *args)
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


def git_alive():
    """Any git process on this machine, zombies aside. When in doubt, yes."""
    if not Path("/proc/self/stat").exists():
        return True
    for p in Path("/proc").glob("[0-9]*/stat"):
        try:
            name, rest = p.read_text().split("(", 1)[1].rsplit(")", 1)
        except (OSError, IndexError, ValueError):           # it has just ended
            continue
        if name.startswith("git") and rest.split()[0] not in "ZX":
            return True
    return False


def clear_stale_locks(repo):
    """A git that was killed leaves its lock file, and every later backup would fail on it."""
    g = repo / ".git"
    old = [p for p in (g / "index.lock", g / "HEAD.lock", *(g / "refs").rglob("*.lock")) if p.exists() and time.time() - p.stat().st_mtime > 600]
    if old and not git_alive():
        for p in old:
            p.unlink(missing_ok=True)
            print(f"backup: removed {p.relative_to(repo)}, left by a git process that no longer exists")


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
    if rel.endswith((".gz", ".txt", ".jsonl", ".csv")) and any(rel.startswith("data/raw/" + p) for p in APPEND_ONLY):
        return "both"
    return "keep" if blob(new) in past_versions(repo, rel) else "copy"


def local_files(root):
    for folder in FOLDERS:
        base = root / "data/raw" / folder
        for p in sorted(base.rglob("*")) if base.is_dir() else []:
            rel = str(p.relative_to(root))
            if p.is_file() and p.name not in SKIP_NAMES and not p.name.endswith(SKIP_SUFFIX) and not rel.startswith(SKIP_FOLDERS):
                yield p, rel


def journal(rel):
    return rel.startswith(JOURNALS) and rel.endswith(".jsonl")


def content(p, rel):
    """What to compare or save. Half a line at the end of a journal is not an entry; the engine cuts it off at its next start."""
    data = p.read_bytes()
    return data[:data.rfind(b"\n") + 1] if journal(rel) else data


def write(path, data, mode="wb"):
    """Replace a file in one step. mode 'ab' adds to it instead, for export files, which rollback() can cut back."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path if mode == "ab" else path.with_name(path.name + ".part")
    with tmp.open(mode) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if tmp != path:
        os.replace(tmp, path)


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def unreadable(path):
    """The reason a compressed file cannot be read to its end, or None."""
    try:
        with gzip.open(path) as f:
            while f.read(1 << 20):
                pass
    except (OSError, EOFError, zlib.error) as e:
        return f"{type(e).__name__}: {e}"


def rollback(out):
    """Take back an export that did not finish. undo.part names the files and the sizes they had before it began."""
    undo = out / "undo.part"
    if not undo.exists():
        return
    u = json.loads(undo.read_text())
    if load(out / "position.json").get(u["database"], 0) < u["to"]:
        for name, size in u["sizes"].items():
            p = out / name
            if p.exists() and p.stat().st_size > size:
                os.truncate(p, size)
            if p.exists() and size == 0:
                p.unlink()
    undo.unlink()


def export_telemetry(root):
    """Collector database as append-only daily files, which git stores as small additions. One compressed block per backup.

    Each day is all or nothing: undo.part is written first, position.json only after every touched file was read back to its
    end. The database is read one poll at a time and never while compressing, so the collector waits milliseconds for it."""
    source = root / "data/raw/private_collector_v4/collector_v4.sqlite3"
    if not source.exists():
        return 0
    out = root / EXPORT
    out.mkdir(parents=True, exist_ok=True)
    rollback(out)
    mark = out / "position.json"
    db = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    added = 0
    try:
        # A new host starts a new database, so the position belongs to one database, named by its first poll.
        name = db.execute("SELECT poll_id FROM polls ORDER BY rowid LIMIT 1").fetchone()
        positions = json.loads(mark.read_text()) if mark.exists() else {}
        ids = db.execute("SELECT rowid,poll_id,started_utc,completed_utc FROM polls WHERE rowid>? ORDER BY rowid", (positions.get(name[0], 0),)).fetchall() if name else []
        if ids and ids[-1][3] is None:
            ids.pop()                                       # still in progress: next time
        for day, group in groupby(ids, key=lambda r: r[2][:10]):
            group = list(group)
            paths = {table: out / f"{day}_{table}.csv.gz" for table in TABLES}
            sizes = {p.name: p.stat().st_size if p.exists() else 0 for p in paths.values()}
            write(out / "undo.part", json.dumps(dict(database=name[0], to=group[-1][0], sizes=sizes)).encode())
            try:
                for table, sql in TABLES.items():
                    if sizes[paths[table].name] == 0:
                        write(paths[table], block([[c[0] for c in db.execute(sql, ("",)).description]]), "ab")
                    for k in range(0, len(group), 50):
                        rows = [row for r in group[k:k + 50] for row in db.execute(sql, (r[1],)).fetchall()]
                        if rows:
                            write(paths[table], block(rows), "ab")
                            added += len(rows)
                for p in paths.values():
                    if why := unreadable(p):
                        raise OSError(f"{p.name} cannot be read back, {why}")
                positions[name[0]] = group[-1][0]
                write(mark, json.dumps(positions).encode())
            finally:
                rollback(out)                               # does nothing but clean up when the position was written
    finally:
        db.close()
    return added


def block(rows):
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(rows)
    return gzip.compress(text.getvalue().encode(), 6, mtime=0)


def side_name(root, repo):
    """One name per host and data folder, so a log that split adds one file and not one for every backup."""
    p = repo / ".git/backup_host"
    if not p.exists():
        write(p, uuid.uuid4().hex.encode())
    return hashlib.sha256(f"{p.read_text()} {root}".encode()).hexdigest()[:10]


def copy_in(root, repo):
    """Returns files copied, files that are newer in the backup, and [(exit status, what is wrong)]."""
    kept, bad, copied = [], [], 0
    unfinished = (root / EXPORT / "undo.part").exists()     # the export could not be taken back: do not save half of it
    for p, rel in local_files(root):
        if unfinished and rel.startswith(EXPORT):
            continue
        try:
            data, dest = content(p, rel), repo / rel
            if len(data) > MAX_BYTES:
                bad.append((8, f"too large for the remote, not backed up: {rel} ({len(data) / 1e6:.0f} MB)"))
                continue
            verdict = decide(data, dest.read_bytes(), rel, repo) if dest.exists() else "copy"
            if verdict == "copy":
                write(dest, data)
                copied += 1
            elif verdict == "keep" and journal(rel):
                bad.append((5, f"journal here is shorter than its backup: {rel}"))
            elif verdict == "keep":
                kept.append(rel)
            elif verdict == "both":
                other = dest.with_name(f"{dest.name}.split-{side_name(root, repo)}")
                if not other.exists() or not other.read_bytes().startswith(data):
                    write(other, data)
                bad.append((5, f"changed in both places, both versions kept: {rel}"))
        except FileNotFoundError:                           # a passing file, gone since it was listed
            continue
        except OSError as e:
            bad.append((7, f"{rel}: {type(e).__name__}: {e}"))
    if (root / "data/raw/v5_ops").is_dir():
        bad += [(5, f"journal is missing here: {rel}") for _, rel in local_files(repo) if journal(rel) and not (root / rel).exists()]
    return copied, kept, bad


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
    """Returns the commit and the export position that the remote now holds."""
    branch = branch_of(repo)
    if branch == "main" and not os.environ.get("BB_BACKUP_ALLOW_MAIN"):
        raise Failure(6, "refusing to push main; check out the working branch")
    with (repo / ".git/backup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        clear_stale_locks(repo)
        merged = merge_remote(repo, branch)
        rows, trouble = 0, []
        try:
            rows = export_telemetry(root)
        except Exception as e:                              # the journals must still go out
            trouble = [(7, f"collector export: {type(e).__name__}: {e}")]
        copied, kept, bad = copy_in(root, repo)
        trouble += bad
        exported = load(root / EXPORT / "position.json")
        git(repo, "add", "-A", "data")
        if git(repo, "diff", "--cached", "--quiet", ok=False).returncode:
            git(repo, "commit", "-q", "-m", f"Backup {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%MZ}")
        head, pushed = push(repo, branch)
    if kept:
        print(f"backup: {len(kept)} files are newer in the backup and were left alone, for example {kept[0]}")
    print(f"backup: {'pushed' if pushed else 'nothing new, remote already has'} {head[:7]} on {branch}, confirmed on the remote. "
          f"{copied} files updated, {rows} collector rows added{', merged another host' if merged else ''}")
    if trouble:
        raise Failure(trouble[0][0], f"{len(trouble)} problem{'s' * (len(trouble) > 1)}, everything else was pushed: " + "; ".join(t for _, t in trouble[:5]))
    return head, exported


def restore(root, repo):
    branch_of(repo)
    n = kept = 0
    split = []
    for p, rel in local_files(repo):
        data, dest = p.read_bytes(), root / rel
        if dest.exists():
            here = content(dest, rel)
            older = data != here and (data.startswith(here) or (not here.startswith(data) and blob(here) in past_versions(repo, rel)))
            verdict = "same" if data == here else "copy" if older else "keep"      # never backed up: it stays
        else:
            verdict = "copy"
        if verdict == "copy":
            write(dest, data)
            n += 1
        elif verdict != "same":
            kept += 1
            if journal(rel) and not here.startswith(data):
                split.append(rel)
    prior, cache = root / "data/raw/torvik_prior", root / "data/raw/torvik"
    if prior.is_dir():
        for p in prior.rglob("*"):
            if p.is_file() and not (cache / p.relative_to(prior)).exists():
                (cache / p.relative_to(prior)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, cache / p.relative_to(prior))
    print(f"backup: restored {n} files into data/raw, kept {kept} local files that are newer or not backed up yet")
    if split:
        raise Failure(5, f"journals here do not continue the backup and were left alone: {', '.join(split)}")


def born(path):
    """When the file was created, in epoch seconds, or 0 when the file system does not say."""
    r = subprocess.run(["stat", "-c", "%W", str(path)], capture_output=True, text=True)
    return int(r.stdout) if r.stdout.strip().isdigit() else 0


def verify(root, repo):
    """Independent proof: a new clone from the remote, compared with this host in both directions."""
    branch = branch_of(repo)
    url = git(repo, "remote", "get-url", "origin").stdout.strip()
    last = load(root / "data/raw/private_backup_status.json").get("last_ok_utc")
    last = dt.datetime.fromisoformat(last).timestamp() if last else float("inf")
    with tempfile.TemporaryDirectory() as tmp:
        r = call("git", "clone", "-q", "--depth", "1", "--branch", branch, url, tmp + "/c")
        if r.returncode:
            raise Failure(4, "could not clone the remote: " + r.stderr.strip()[-300:])
        fresh = Path(tmp) / "c"
        head = git(fresh, "rev-parse", "HEAD").stdout.strip()
        same = behind = later = new = 0
        bad, lag, seen = [], 0., set()
        for p, rel in local_files(root):
            try:
                data, made, changed = content(p, rel), born(p) if not (fresh / rel).exists() else 0, p.stat().st_mtime
            except FileNotFoundError:
                continue
            seen.add(rel)
            there = (fresh / rel).read_bytes() if (fresh / rel).exists() else b"" if journal(rel) else None
            if there == data:
                same += 1
            elif journal(rel) and data.startswith(there):
                behind += 1                                 # entries written since the last backup; how old is the first of them?
                first = json.loads(data[len(there):].split(b"\n", 1)[0])["recorded_utc"]
                lag = max(lag, time.time() - dt.datetime.fromisoformat(first.replace("Z", "+00:00")).timestamp())
            elif there is not None and data.startswith(there):
                behind += 1
            elif there is None and min(made, changed) >= last:
                new += 1                                    # created after the last backup began
            elif changed > last - 60 and not any(rel.startswith("data/raw/" + a) for a in APPEND_ONLY):
                later += 1                                  # a file that is rewritten all the time, such as a status
            else:
                bad.append(rel)
        only = [rel for _, rel in local_files(fresh) if rel not in seen]
        damaged, rows = [], 0
        for p in sorted([*(fresh / "data/raw/propline/daily").glob("*.gz"), *(fresh / EXPORT).glob("*.gz")]):
            if why := unreadable(p):
                damaged.append(f"{p.relative_to(fresh)}: {why}"[:200])
            elif p.parent.name == "daily":
                with gzip.open(p) as f:
                    rows += sum(1 for _ in f)
    lost = [rel for rel in only if journal(rel)]
    print(json.dumps(dict(remote=head, identical=same, behind_by_new_rows=behind, changed_since_backup=later, new_since_backup=new, different=bad, damaged=damaged,
                          journals_missing_here=lost, journal_hours_behind=round(lag / 3600, 2), only_in_backup=len(only) - len(lost),
                          only_in_backup_examples=[rel for rel in only if not journal(rel)][:5], odds_lines_readable=rows)))
    return not (bad or damaged or lost or lag > MAX_LAG)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = Path(os.environ.get("BB_ROOT", HERE)).resolve()
    repo = Path(os.environ.get("BB_PRIVATE_BACKUP", root.parent / "bb-private-data")).resolve()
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
        commit, exported = backup(root, repo)
        record.update(ok=True, code=0, commit=commit, exported=exported)
    except Failure as e:
        record.update(ok=False, code=e.code, error=str(e)[:600])
    except Exception as e:                                  # database, disk or anything else: never a silent success
        record.update(ok=False, code=7, error=f"{type(e).__name__}: {e}"[:600])
    if not record["ok"]:
        print(f"backup: FAILED ({record['code']}) {record['error']}", file=sys.stderr)
    if not (args.restore or args.verify):
        save_status(root / "data/raw/private_backup_status.json", record)
    return record["code"]


def save_status(path, record):
    record["last_ok_utc"] = record["checked_utc"] if record["ok"] else load(path).get("last_ok_utc")
    try:
        write(path, json.dumps(record).encode())
    except OSError:                                         # full disk: no status is better than an old good one
        path.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
