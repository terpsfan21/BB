"""The private backup must say so when it fails, and must never lose the newer copy. Uses throwaway repositories."""
import datetime as dt
import gzip
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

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


# ---------------------------------------------------------------- faults: each of these was once a silent success or a lasting block
JOURNAL = "data/raw/v5_ops/journal/v3/"
JAN = JOURNAL + "2027-01.jsonl"
EXPORT = "data/raw/private_collector_v4/export"


def lines(*ids, ago=60):
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=ago)
    return "".join(json.dumps(dict(seq=i, recorded_utc=t.isoformat())) + "\n" for i in ids).encode()


def status(host):
    return json.loads((host.root / "data/raw/private_backup_status.json").read_text())


def checked(host):
    r = host.run("--verify")
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


@pytest.fixture
def inside(monkeypatch):
    """The script as a module, run in this process for one host, so that parts of it can be made to fail."""
    def load(host, *args, **env):
        for k, v in dict(env, BB_ROOT=host.root, BB_PRIVATE_BACKUP=host.repo).items():
            monkeypatch.setenv(k, str(v))
        spec = importlib.util.spec_from_file_location("backup_private", SCRIPT.with_suffix(".py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        monkeypatch.setattr(sys, "argv", ["backup_private.py", *args])
        return m
    return load


def collector(host, polls):
    p = host.root / "data/raw/private_collector_v4/collector_v4.sqlite3"
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p)
    db.executescript("CREATE TABLE IF NOT EXISTS polls(poll_id TEXT PRIMARY KEY, started_utc TEXT, completed_utc TEXT);"
                     "CREATE TABLE IF NOT EXISTS quotes(poll_id TEXT, point REAL, market TEXT, valid INT); CREATE TABLE IF NOT EXISTS rejects(poll_id TEXT, book TEXT, market TEXT, reason TEXT);")
    for i in polls:
        day = 1 + i // 30
        db.execute("INSERT INTO polls VALUES(?,?,?)", (f"p{i}", f"2027-01-{day:02d}T00:{i % 30:02d}:00Z", f"2027-01-{day:02d}T00:{i % 30:02d}:01Z"))
        db.executemany("INSERT INTO quotes VALUES(?,?,'total',1)", [(f"p{i}", 140.5 + k) for k in range(5)])
        db.execute("INSERT INTO rejects VALUES(?,'FanDuel','total','stale')", (f"p{i}",))
    db.commit()
    return db


def exported(host):
    return {p.name: gzip.decompress(p.read_bytes()) for p in sorted((host.root / EXPORT).glob("*.gz"))}


def test_a_shortened_journal_fails_and_a_restore_repairs_it(world):
    remote, a, _ = world
    a.write(JAN, lines(1, 2, 3))
    assert a.run().returncode == 0
    full = (a.root / JAN).read_bytes()
    a.write(JAN, full[:full.index(b"\n") + 1])
    a.write("data/raw/leans/x.csv", b"1\n")
    r = a.run()
    assert r.returncode == 5 and status(a)["ok"] is False and "shorter than its backup" in status(a)["error"] and "exported" not in status(a)
    assert sh("git", "show", "work:data/raw/leans/x.csv", cwd=remote).stdout == "1\n"               # the other files still went out
    assert sh("git", "show", "work:" + JAN, cwd=remote).stdout.encode() == full
    assert checked(a)[0] == 4
    assert a.run("--restore").returncode == 0 and (a.root / JAN).read_bytes() == full
    a.write(JAN, full + b'{"seq":4,"half')                      # a torn line is not an entry: neither saved nor an alarm
    assert a.run().returncode == 0 and sh("git", "show", "work:" + JAN, cwd=remote).stdout.encode() == full and checked(a)[0] == 0


def test_a_missing_journal_file_fails_in_both_commands(world):
    _, a, _ = world
    a.write(JOURNAL + "2026-12.jsonl", lines(1))
    a.write(JAN, lines(2, 3))
    a.write("data/raw/leans/x.csv", b"1\n")
    assert a.run().returncode == 0
    (a.root / JAN).unlink()
    (a.root / "data/raw/leans/x.csv").unlink()
    code, v = checked(a)
    assert code == 4 and v["journals_missing_here"] == [JAN] and v["only_in_backup"] == 1 and v["only_in_backup_examples"] == ["data/raw/leans/x.csv"]
    assert a.run().returncode == 5 and "missing here" in status(a)["error"]
    assert a.run("--restore").returncode == 0 and checked(a)[0] == 0


def test_a_journal_that_split_keeps_one_side_file_per_host(world):
    _, a, b = world
    a.write(JAN, lines(1, 2))
    assert a.run().returncode == 0
    old = (a.root / JAN).read_bytes()
    for host in (a, b):
        host.write(JAN, lines(1) + lines(9, ago=30))
        for i in range(4):
            host.write(JAN, (host.root / JAN).read_bytes() + lines(10 + i))
            assert host.run().returncode == 5 and status(host)["ok"] is False
        assert host.run("--restore").returncode == 5            # and a restore does not hide it either
    side = list((b.repo / JOURNAL).rglob("*.split-*"))
    assert len(side) == 2 and (b.repo / JAN).read_bytes() == old and (b.root / JAN).read_bytes() in [p.read_bytes() for p in side]


def test_verify_accepts_new_files_and_rejects_old_gaps_and_damage(world):
    _, a, _ = world
    a.write(JAN, lines(1))
    collector(a, range(3)).close()
    assert a.run().returncode == 0
    time.sleep(1.1)
    a.write(DAY, member("x\n"))                                 # a new day began after the last backup
    a.write(JOURNAL + "2027-02.jsonl", lines(2, ago=3600))
    code, v = checked(a)
    assert code == 0 and v["new_since_backup"] == 1 and v["journal_hours_behind"] == 1.0, v
    a.write(JOURNAL + "2027-02.jsonl", lines(2, ago=7300))
    assert checked(a)[0] == 4
    assert a.run().returncode == 0 and checked(a)[0] == 0
    p = next((a.root / EXPORT).glob("*_quotes.csv.gz"))
    p.write_bytes(p.read_bytes() + member("half\n" * 50)[:15])
    sh("cp", p, a.repo / EXPORT)
    sh("git", "commit", "-qam", "damage", cwd=a.repo)
    sh("git", "push", "-q", "origin", "work", cwd=a.repo)
    code, v = checked(a)
    assert code == 4 and len(v["damaged"]) == 1 and v["different"] == []


@pytest.mark.parametrize("part,error", [("export_telemetry", sqlite3.OperationalError("database is locked")), ("export_telemetry", KeyError("x")),
                                        ("copy_in", OSError(28, "No space left on device")), ("merge_remote", RuntimeError("anything"))])
def test_an_unexpected_error_is_never_a_silent_success(world, inside, monkeypatch, part, error):
    remote, a, _ = world
    a.write(JAN, lines(1))
    assert a.run().returncode == 0 and status(a)["ok"]
    good, before = status(a)["last_ok_utc"], remote_head(remote)
    a.write(JAN, (a.root / JAN).read_bytes() + lines(2))
    m = inside(a)

    def fail(*_):
        raise error
    monkeypatch.setattr(m, part, fail)
    assert m.main() == 7
    s = status(a)
    assert s["ok"] is False and s["code"] == 7 and str(error) in s["error"] and s["last_ok_utc"] == good
    assert (remote_head(remote) != before) is (part == "export_telemetry")                           # database trouble does not hold back the journals


def test_a_status_that_cannot_be_written_does_not_leave_the_old_good_one(world, inside, monkeypatch):
    _, a, _ = world
    a.write(DAY, member("one\n"))
    assert a.run().returncode == 0
    m = inside(a)

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(m, "write", full)
    with pytest.raises(OSError):
        m.main()
    assert not (a.root / "data/raw/private_backup_status.json").exists()


def test_a_hanging_remote_is_reported_in_time(world, inside):
    remote, a, _ = world
    hook = remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nsleep 60\n")
    hook.chmod(0o755)
    a.write(DAY, member("one\n"))
    began = time.monotonic()
    assert inside(a, BB_BACKUP_SECONDS=2).main() == 7 and time.monotonic() - began < 10
    assert "out of time" in status(a)["error"]


def test_a_kill_at_any_point_of_the_export_leaves_no_half_and_no_double_rows(world, inside):
    _, a, b = world
    collector(b, range(40)).close()                             # what an undisturbed export gives
    inside(b).export_telemetry(b.root)
    collector(a, range(20)).close()
    inside(a).export_telemetry(a.root)
    collector(a, range(20, 40)).close()                         # the rest of one day and the start of the next
    code = f"""
import importlib.util, os, signal, sys
spec = importlib.util.spec_from_file_location("m", {str(SCRIPT.with_suffix(".py"))!r}); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
n, half, real = int(sys.argv[1]), sys.argv[2] == "half", m.write
def write(path, data, mode="wb"):
    global n
    n -= 1
    if n == 0:
        if half and mode == "ab": real(path, data[:len(data) // 2], mode)
        if not half: real(path, data, mode)
        os.kill(os.getpid(), signal.SIGKILL)
    real(path, data, mode)
m.write = write
m.export_telemetry(m.Path({str(a.root)!r}))
"""
    done, points = 0, 0
    saved = {p.name: p.read_bytes() for p in (a.root / EXPORT).iterdir()}
    for how in ("half", "whole"):
        for n in range(1, 40):
            for p in (a.root / EXPORT).iterdir():
                p.unlink()
            for name, data in saved.items():
                (a.root / EXPORT / name).write_bytes(data)
            r = sh(sys.executable, "-c", code, n, how)
            if r.returncode == 0:                               # past the last write
                done += 1
                break
            assert r.returncode == -9
            points += 1
            r = sh(sys.executable, "-c", code, 99, how)
            assert r.returncode == 0, r.stderr
            assert exported(a).keys() == exported(b).keys() and not (a.root / EXPORT / "undo.part").exists()
            for name, text in exported(b).items():
                assert exported(a)[name].splitlines() == text.splitlines(), (n, how, name)
    assert done == 2 and points >= 20


def test_an_export_error_is_taken_back_at_once(world, inside, monkeypatch):
    _, a, _ = world
    db = collector(a, range(5))
    assert a.run().returncode == 0
    before = {p.name: p.read_bytes() for p in (a.root / EXPORT).iterdir()}
    collector(a, range(5, 9)).close()
    m = inside(a)
    real = m.write

    def full(path, data, mode="wb"):
        if path.name.endswith("quotes.csv.gz"):
            with path.open("ab") as f:
                f.write(data[:20])
            raise OSError(28, "No space left on device")
        real(path, data, mode)
    monkeypatch.setattr(m, "write", full)
    assert m.main() == 7 and "No space left" in status(a)["error"]
    assert {p.name: p.read_bytes() for p in (a.root / EXPORT).iterdir()} == before
    assert a.run().returncode == 0 and exported(a)["2027-01-01_quotes.csv.gz"].count(b"\n") == 1 + 9 * 5 and checked(a)[0] == 0
    db.close()


def test_the_collector_can_write_while_an_export_is_compressing(world, inside, monkeypatch):
    _, a, _ = world
    db = collector(a, range(35))
    db.execute("PRAGMA busy_timeout=0")
    m = inside(a)
    real, writes = m.gzip.compress, []

    def compress(*x, **k):
        db.execute("INSERT INTO rejects VALUES('p0','b','m',?)", (str(len(writes)),))
        db.commit()                                             # raises "database is locked" if the export holds its read lock here
        writes.append(1)
        return real(*x, **k)
    monkeypatch.setattr(m.gzip, "compress", compress)
    assert m.main() == 0 and len(writes) >= 9


def test_only_a_stale_lock_without_a_live_git_is_removed(world, inside, monkeypatch):
    _, a, _ = world
    a.write(DAY, member("one\n"))
    lock = a.repo / ".git/index.lock"
    m = inside(a)
    for age, alive, want in ((60, False, 6), (3600, True, 6), (3600, False, 0)):
        lock.write_text("")
        os.utime(lock, (time.time() - age,) * 2)
        monkeypatch.setattr(m, "git_alive", lambda: alive)
        assert m.main() == want and lock.exists() is (want != 0) and status(a)["ok"] is (want == 0)
    p = subprocess.Popen(["git", "cat-file", "--batch"], cwd=a.repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert inside(a).git_alive()
    finally:
        p.communicate()


def test_a_file_too_large_for_the_remote_does_not_block_the_others(world, inside):
    remote, a, _ = world
    hook = remote / "hooks/pre-receive"                         # refuses like GitHub does
    hook.write_text('#!/bin/sh\nwhile read a b c; do for o in $(git rev-list --objects $b | cut -d" " -f1); do [ $(git cat-file -s $o) -gt 100000 ] && echo GH001 >&2 && exit 1; done; done; exit 0\n')
    hook.chmod(0o755)
    a.write("data/raw/leans/big.csv", b"x" * 100_001)
    for i in (1, 2):
        a.write(JAN, lines(*range(i)))
        a.write("data/raw/leans/n.csv", b"%d\n" % i)
        assert inside(a, BB_BACKUP_MAX_BYTES=100_000).main() == 8
        assert "big.csv" in status(a)["error"] and status(a)["ok"] is False
        assert sh("git", "show", "work:data/raw/leans/n.csv", cwd=remote).stdout == f"{i}\n"


def test_locks_and_the_pause_file_stay_on_their_host(world):
    remote, a, b = world
    names = ("engine.pause", "engine.lock", "host_id.lock", "lease.json")       # the supervisor alone writes the lease
    for n in names:
        a.write("data/raw/v5_ops/" + n, b"a")
    a.write("data/raw/v5_ops/status.json", b"{}")
    assert a.run().returncode == 0
    files = sh("git", "ls-tree", "-r", "--name-only", "work", cwd=remote).stdout
    assert "status.json" in files and not any(n in files for n in names)
    (b.repo / "data/raw/v5_ops").mkdir(parents=True)            # one that got in by an older version
    (b.repo / "data/raw/v5_ops/engine.pause").write_text("x")
    assert b.run("--restore").returncode == 0 and not (b.root / "data/raw/v5_ops/engine.pause").exists()


def test_quotes_are_pruned_only_after_a_confirmed_and_readable_export(world, inside, monkeypatch):
    sys.path.insert(0, str(SCRIPT.parents[1]))
    from research_v5.ops import supervise as S
    remote, a, _ = world
    monkeypatch.setattr(S, "OPS", a.root / "data/raw/v5_ops")
    monkeypatch.setattr(S, "now", lambda: dt.datetime(2027, 2, 1, tzinfo=dt.timezone.utc))
    db = collector(a, range(6))
    left = lambda: db.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]
    m = inside(a)
    monkeypatch.setattr(m, "unreadable", lambda p: "EOFError")
    assert m.main() == 7 and S.prune() is None and left() == 30
    assert a.run().returncode == 0 and list(status(a)["exported"].values()) == [6]
    collector(a, range(6, 8)).close()
    remote.rename(remote.with_suffix(".gone"))
    assert a.run().returncode != 0 and S.prune() is None and left() == 40                            # not confirmed: nothing goes
    remote.with_suffix(".gone").rename(remote)
    s = dict(status(a), ok=True, exported={"p0": 6})
    (a.root / "data/raw/private_backup_status.json").write_text(json.dumps(s))
    S.prune()
    assert left() == 10                                         # the two newest polls were never confirmed


def test_restore_check_allows_a_line_being_written_but_not_lasting_damage(monkeypatch):
    sys.path.insert(0, str(SCRIPT.parents[1]))
    from research_v5.ops import restore_check as R
    from research_v5.ops.journal import Damaged
    calls = []

    def read(folder):
        calls.append(1)
        if folder == "bad" or len(calls) < 3:
            raise Damaged("ends in the middle of a line")
        return [1, 2]
    monkeypatch.setattr(R, "read", read)
    monkeypatch.setattr(R.time, "sleep", lambda _: None)
    assert R.entries("busy") == 2 and len(calls) == 3
    with pytest.raises(Damaged):
        R.entries("bad")


@pytest.mark.parametrize("name", ["ingest_log.jsonl", "receipts.csv"])
def test_another_hosts_lines_in_a_plain_log_are_not_overwritten(world, name):
    remote, a, b = world
    rel = "data/raw/v5_ops/" + name
    a.write(rel, b"1\n")
    assert a.run().returncode == 0
    b.write(rel, b"1\nB\n")
    assert b.run().returncode == 0
    for more in (b"A\n", b"A\nA2\n"):
        a.write(rel, b"1\n" + more)
        assert a.run().returncode == 5
    assert sh("git", "show", "work:" + rel, cwd=remote).stdout == "1\nB\n"
    side = list((a.repo / rel).parent.glob(name + ".split-*"))
    assert len(side) == 1 and side[0].read_bytes() == b"1\nA\nA2\n"
