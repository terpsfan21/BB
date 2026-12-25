"""The private backup must say so when it fails, and must never lose the newer copy. Uses throwaway repositories."""
import gzip
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/backup_private.sh"
DAY = "data/raw/propline/daily/2027-01-01.csv.gz"


def sh(*args, cwd=None, env=None):
    return subprocess.run([str(a) for a in args], cwd=cwd, env=env, capture_output=True, text=True)


class Host:
    def __init__(self, base, name, remote):
        self.root, self.repo = base / name / "BB", base / name / "bb-private-data"
        self.root.mkdir(parents=True)
        assert sh("git", "clone", "-q", "--branch", "work", remote, self.repo).returncode == 0
        for k, v in (("user.name", name), ("user.email", name + "@example.invalid"), ("commit.gpgsign", "false")):
            sh("git", "config", k, v, cwd=self.repo)

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def run(self, *args):
        import os
        env = {**os.environ, "BB_ROOT": str(self.root), "BB_PRIVATE_BACKUP": str(self.repo)}
        return sh("bash", SCRIPT, *args, env=env)

    def head(self):
        return sh("git", "rev-parse", "HEAD", cwd=self.repo).stdout.strip()


@pytest.fixture
def world(tmp_path):
    remote, seed = tmp_path / "remote.git", tmp_path / "seed"
    sh("git", "init", "-q", "--bare", remote)
    sh("git", "init", "-q", "-b", "work", seed)
    (seed / "data").mkdir()
    (seed / "data/README").write_text("x")
    sh("git", "add", "-A", cwd=seed)
    sh("git", "-c", "user.name=s", "-c", "user.email=s@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "seed", cwd=seed)
    sh("git", "push", "-q", remote, "work", cwd=seed)
    return remote, Host(tmp_path, "a", remote), Host(tmp_path, "b", remote)


def remote_head(remote):
    return sh("git", "rev-parse", "work", cwd=remote).stdout.strip()


def member(text):
    return gzip.compress(text.encode(), mtime=0)


def test_push_is_confirmed_and_other_hosts_commits_are_merged(world):
    remote, a, b = world
    a.write(DAY, member("one\n"))
    r = a.run()
    assert r.returncode == 0 and remote_head(remote) == a.head() and "confirmed on the remote" in r.stdout
    # The December 21 failure: b is behind, so a plain push is rejected.
    b.write("data/raw/leans/x.csv", b"1\n")
    r = b.run()
    assert r.returncode == 0, r.stderr
    assert remote_head(remote) == b.head()
    files = sh("git", "ls-tree", "-r", "--name-only", "work", cwd=remote).stdout
    assert DAY in files and "leans/x.csv" in files


def test_rejected_push_is_a_failure_and_is_retried_next_time(world):
    remote, a, _ = world
    hook = remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\necho no; exit 1\n")
    hook.chmod(0o755)
    a.write(DAY, member("one\n"))
    r = a.run()
    status = json.loads((a.root / "data/raw/private_backup_status.json").read_text())
    assert r.returncode == 3 and "FAILED" in r.stderr and "pushed" not in r.stdout
    assert status["ok"] is False and status["last_ok_utc"] is None
    hook.unlink()
    r = a.run()                                 # nothing new to commit, but the commit never arrived
    assert r.returncode == 0 and remote_head(remote) == a.head()


def test_older_local_copy_never_replaces_the_newer_backup(world):
    remote, a, b = world
    a.write(DAY, member("one\n") + member("two\n"))
    a.write("data/raw/leans/table.csv", b"old\n")
    assert a.run().returncode == 0
    a.write("data/raw/leans/table.csv", b"new\n")
    assert a.run().returncode == 0
    b.write(DAY, member("one\n"))
    b.write("data/raw/leans/table.csv", b"old\n")
    r = b.run()
    assert r.returncode == 0 and "left alone" in r.stdout
    assert (b.repo / DAY).read_bytes() == member("one\n") + member("two\n")
    assert (b.repo / "data/raw/leans/table.csv").read_bytes() == b"new\n"


def test_logs_that_split_are_both_kept_and_reported(world):
    _, a, b = world
    a.write(DAY, member("one\n") + member("a\n"))
    assert a.run().returncode == 0
    b.write(DAY, member("one\n") + member("b\n"))
    r = b.run()
    assert r.returncode == 5 and "both versions kept" in r.stderr
    kept = list((b.repo / DAY).parent.glob("*split-*"))
    assert len(kept) == 1 and kept[0].read_bytes().endswith(member("b\n"))
    assert (b.repo / DAY).read_bytes().endswith(member("a\n"))


def test_restore_keeps_newer_local_rows_and_verify_checks_a_fresh_clone(world):
    _, a, b = world
    a.write(DAY, member("one\n"))
    assert a.run().returncode == 0
    assert a.run("--verify").returncode == 0
    a.write(DAY, member("one\n") + member("two\n"))
    assert a.run("--restore").returncode == 0
    assert (a.root / DAY).read_bytes() == member("one\n") + member("two\n")
    sh("git", "pull", "-q", cwd=b.repo)
    assert b.run("--restore").returncode == 0
    assert (b.root / DAY).read_bytes() == member("one\n")
    import os
    a.write("data/raw/v5_ops/status.json", b"later")
    assert a.run("--verify").returncode == 0                    # written after the backup
    os.utime(a.root / "data/raw/v5_ops/status.json", (1, 1))
    assert a.run("--verify").returncode == 4                    # older than the backup, and not in it
    # A rewritten table: an old version is replaced on restore, one that was never backed up is not.
    table = "data/raw/leans/table.csv"
    for text in (b"old\n", b"new\n"):
        a.write(table, text)
        assert a.run().returncode == 0
    sh("git", "pull", "-q", cwd=b.repo)
    b.write(table, b"old\n")
    assert b.run("--restore").returncode == 0 and (b.root / table).read_bytes() == b"new\n"
    b.write(table, b"mine\n")
    assert b.run("--restore").returncode == 0 and (b.root / table).read_bytes() == b"mine\n"
    b.write(DAY, member("other\n"))
    assert b.run("--verify").returncode == 4


def test_collector_database_is_exported_once_as_added_rows(world):
    _, a, b = world
    folder = a.root / "data/raw/private_collector_v4"
    folder.mkdir(parents=True)
    db = sqlite3.connect(folder / "collector_v4.sqlite3")
    db.executescript("CREATE TABLE polls(poll_id TEXT PRIMARY KEY, started_utc TEXT, completed_utc TEXT);"
                     "CREATE TABLE quotes(poll_id TEXT, point REAL, market TEXT, valid INT); CREATE TABLE rejects(poll_id TEXT, book TEXT, market TEXT, reason TEXT);")
    db.execute("INSERT INTO polls VALUES('p1','2027-01-01T00:00:00Z','2027-01-01T00:00:01Z')")
    db.execute("INSERT INTO quotes VALUES('p1',140.5,'total',1)")
    db.execute("INSERT INTO polls VALUES('p2','2027-01-01T00:02:00Z',NULL)")
    db.commit()
    assert a.run().returncode == 0
    path = a.repo / "data/raw/private_collector_v4/export/2027-01-01_polls.csv.gz"
    first = path.read_bytes()
    assert gzip.decompress(first).decode().count("\n") == 2     # header and p1; p2 is unfinished
    db.execute("UPDATE polls SET completed_utc='x' WHERE poll_id='p2'")
    db.commit()
    assert a.run().returncode == 0
    assert path.read_bytes().startswith(first) and "p2" in gzip.decompress(path.read_bytes()).decode()
    assert not list(a.repo.rglob("*.sqlite3"))
    # A replacement host restores the files, starts an empty database, and still adds to the same day.
    sh("git", "pull", "-q", cwd=b.repo)
    assert b.run("--restore").returncode == 0
    folder = b.root / "data/raw/private_collector_v4"
    db = sqlite3.connect(folder / "collector_v4.sqlite3")
    db.executescript("CREATE TABLE polls(poll_id TEXT PRIMARY KEY, started_utc TEXT, completed_utc TEXT);"
                     "CREATE TABLE quotes(poll_id TEXT, point REAL, market TEXT, valid INT); CREATE TABLE rejects(poll_id TEXT, book TEXT, market TEXT, reason TEXT);"
                     "INSERT INTO polls VALUES('p3','2027-01-01T01:00:00Z','x');")
    db.commit()
    r = b.run()
    assert r.returncode == 0, r.stderr
    text = gzip.decompress((b.repo / "data/raw/private_collector_v4/export/2027-01-01_polls.csv.gz").read_bytes()).decode()
    assert [line[:2] for line in text.splitlines()[1:]] == ["p1", "p2", "p3"]


def test_refuses_main(world):
    remote, a, _ = world
    sh("git", "checkout", "-q", "-b", "main", cwd=a.repo)
    a.write(DAY, member("one\n"))
    assert a.run().returncode == 6
