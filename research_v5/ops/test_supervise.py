"""Supervisor pieces without starting the collector."""
import datetime as dt
import json
import subprocess
import sys
import time

import pytest

from research_v5.ops import status, supervise as S


def test_every_and_retry(monkeypatch):
    t = dt.datetime(2027, 1, 1, 12, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(S, "now", lambda: t)
    ago = lambda s: S.iso(t - dt.timedelta(seconds=s))
    due = S.every(3600, 300)
    assert due({}) and not due(dict(last_ok_utc=ago(100), finished_utc=ago(100), failures=0))
    assert due(dict(last_ok_utc=ago(4000), finished_utc=ago(4000), failures=0))
    assert not due(dict(finished_utc=ago(100), failures=2)) and due(dict(finished_utc=ago(400), failures=2))


def test_at_times_runs_once_and_expires(monkeypatch):
    due = S.at_times((10, 23), late=3600)
    for clock, started, want in [((10, 22), None, False), ((10, 24), None, True), ((10, 24), "2027-01-01T10:23:30Z", False), ((11, 30), None, False),
                                 ((10, 24), "2026-12-31T10:23:30Z", True)]:
        t = dt.datetime(2027, 1, 1, *clock, tzinfo=dt.timezone.utc)
        monkeypatch.setattr(S, "now", lambda t=t: t)
        assert due(dict(started_utc=started)) is want


def test_child_restarts_with_growing_pauses(tmp_path):
    c = S.Child("x", lambda: [sys.executable, "-c", "raise SystemExit(3)"], log=tmp_path / "log")
    c.watch()
    c.p.wait()
    assert c.watch() == 3 and c.pause == 4 and c.restarts == 1
    assert c.watch() is None and c.p is None                # still waiting
    c.at = 0
    c.watch()
    c.p.wait()
    c.watch()
    assert c.pause == 8


def test_job_failure_is_recorded_and_time_limit_kills(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "OPS", tmp_path)
    book = {}
    j = S.Job("bad", [sys.executable, "-c", "raise SystemExit(2)"], lambda r: not r.get("finished_utc"))
    j.watch(book)
    j.p.wait()
    j.watch(book)
    assert book["bad"]["code"] == 2 and book["bad"]["failures"] == 1 and "last_ok_utc" not in book["bad"]
    j = S.Job("slow", [sys.executable, "-c", "import time; time.sleep(60)"], lambda r: not r.get("finished_utc"), limit=0)
    j.watch(book)
    time.sleep(0.05)
    j.watch(book)
    assert book["slow"]["code"] == -9


def test_coverage_counts_missing_slots():
    import sqlite3
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE polls(job,slot,status,completed_utc)")
    t = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
    base = int(t.timestamp()) // 120
    for i in range(30):
        if i not in (4, 5, 20):
            db.execute("INSERT INTO polls VALUES('odds',?,?,'x')", (base + i, "ok" if i != 7 else "timeout"))
    c = status.coverage(db, t, t + dt.timedelta(hours=1))
    assert c["expected"] == 30 and c["completed"] == 26 and [g["slots"] for g in c["gaps"]] == [2, 1, 1]


def lease(host, age, released=False, session=""):
    return dict(host=host, renewed_utc=S.iso(S.now() - dt.timedelta(seconds=age)), released=released, session=session)


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, text=True, capture_output=True).stdout.strip()


class Hosts:
    """One bare remote and any number of clones. use(name) makes the module act as that host."""

    def __init__(self, tmp, monkeypatch, first):
        self.tmp, self.m, self.remote = tmp, monkeypatch, tmp / "remote.git"
        for k, v in dict(AUTHOR_NAME="t", AUTHOR_EMAIL="t@example.invalid", COMMITTER_NAME="t", COMMITTER_EMAIL="t@example.invalid").items():
            monkeypatch.setenv("GIT_" + k, v)
        git(tmp, "init", "-q", "--bare", "-b", S.BRANCH, str(self.remote))
        seed = self.clone("seed")
        git(seed, "checkout", "-q", "-B", S.BRANCH)
        f = seed / S.LEASE
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps(first))
        git(seed, "add", "-A"), git(seed, "-c", "commit.gpgsign=false", "commit", "-qm", "seed"), git(seed, "push", "-q", "origin", S.BRANCH)
        monkeypatch.setattr(S, "another_here", lambda: False)
        monkeypatch.setattr(S, "SESSION", "")

    def clone(self, name):
        git(self.tmp, "clone", "-q", str(self.remote), str(self.tmp / name))
        return self.tmp / name

    def use(self, name):
        self.m.setattr(S, "REPO", self.tmp / name if (self.tmp / name).exists() else self.clone(name))
        self.m.setattr(S, "host_id", lambda: name)

    def cut(self, name, off=True):
        git(self.tmp / name, "remote", "set-url", "origin", str(self.tmp / "gone" if off else self.remote))

    def lease(self):
        return json.loads(git(self.remote, "show", f"{S.BRANCH}:{S.LEASE}"))


@pytest.mark.parametrize("first,blocked", [(lease("other", 60), True), (lease("other", 9000), True), (lease("other", 11000), False), (lease("other", 60, True), False), (lease("me", 60), False)])
def test_a_shift_starts_only_with_its_own_claim_on_the_remote(tmp_path, monkeypatch, first, blocked):
    h = Hosts(tmp_path, monkeypatch, first)
    h.use("me")
    if blocked:
        with pytest.raises(SystemExit, match="another host"):
            S.claim_patiently(False, 3300)
        assert h.lease() == first
    else:
        assert S.claim_patiently(False, 3300) > 3290
        assert h.lease()["host"] == "me" and S.since(h.lease()["renewed_utc"]) < 60


def test_a_claim_touches_nothing_else_and_never_replaces_a_competing_one(tmp_path, monkeypatch):
    old = lease("gone", 20000)
    h = Hosts(tmp_path, monkeypatch, old)
    h.use("me")
    repo = tmp_path / "me"
    (repo / "other.txt").write_text("staged separately")
    git(repo, "add", "other.txt")
    before = git(repo, "write-tree"), git(repo, "rev-parse", "HEAD")
    S.remote_lease()
    S.publish_lease(old)
    assert git(repo, "diff", "--name-only", "HEAD", S.TRACK) == S.LEASE and (git(repo, "write-tree"), git(repo, "rev-parse", "HEAD")) == before
    h.use("late")
    with pytest.raises(S.Unreachable, match="changed"):
        S.publish_lease(old)
    assert h.lease()["host"] == "me"


@pytest.mark.parametrize("age,shift,goes_on", [(60, 3300, True), (6500, 3300, True), (7200, 3300, False)])
def test_an_outage_is_bridged_only_while_the_confirmed_claim_covers_the_shift(tmp_path, monkeypatch, age, shift, goes_on):
    h = Hosts(tmp_path, monkeypatch, lease("me", age))
    h.use("me")
    h.cut("me")
    if goes_on:
        S.claim(False, shift)
    else:
        with pytest.raises(S.Unreachable):
            S.claim(False, shift)


def test_a_host_that_was_replaced_during_its_outage_stops(tmp_path, monkeypatch):
    h = Hosts(tmp_path, monkeypatch, lease("me", 10900))
    h.use("me")
    h.cut("me")
    with pytest.raises(S.Unreachable):
        S.claim(False, 3300)
    h.use("new")
    S.claim(False, 3300)
    h.use("me")
    h.cut("me", off=False)
    with pytest.raises(SystemExit, match="another host"):
        S.claim_patiently(False, 3300)


def test_an_unreachable_repository_is_waited_for_and_the_shift_gets_shorter(tmp_path, monkeypatch):
    h = Hosts(tmp_path, monkeypatch, lease("gone", 20000))
    h.use("me")
    h.cut("me")
    clock, naps, real = [1000.], [], time.sleep

    def sleep(s):
        if s < 1:
            return real(s)                                  # subprocess waits this way too
        naps.append(s)
        clock[0] += s
        if len(naps) == 4:
            h.cut("me", off=False)
    monkeypatch.setattr(S.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(S.time, "sleep", sleep)
    assert S.claim_patiently(False, 3300) == 3240 and h.lease()["host"] == "me"
    h.cut("me")
    git(tmp_path / "me", "update-ref", "-d", S.TRACK)
    with pytest.raises(S.Unreachable):
        S.claim_patiently(False, 3300)


def test_ten_hosts_at_once_give_one_owner(tmp_path, monkeypatch):
    h = Hosts(tmp_path, monkeypatch, lease("gone", 20000))
    script = """
import sys, time
from pathlib import Path
from research_v5.ops import supervise as S
name, repo, go = sys.argv[1], Path(sys.argv[2]), float(sys.argv[3])
S.REPO, S.SESSION, S.host_id, S.another_here = repo, "", (lambda: name), (lambda: False)
real = time.sleep
time.sleep = lambda s: real(min(s, 1))
real(max(0, go - time.time()))
S.claim_patiently(False, 3300)
print("owner")
"""
    names = [f"h{i}" for i in range(10)]
    for n in names:
        h.clone(n)
    go = time.time() + 2.5
    runs = [subprocess.Popen([sys.executable, "-c", script, n, str(tmp_path / n), str(go)], cwd=S.ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for n in names]
    out = {n: r.communicate(timeout=90) for n, r in zip(names, runs)}
    owners = [n for n, (o, _) in out.items() if o.endswith("owner\n")]
    assert len(owners) == 1 and h.lease()["host"] == owners[0]
    assert sum("another host holds" in e for _, e in out.values()) == 9


def test_a_claim_during_a_backup_does_not_block_later_backups(tmp_path, monkeypatch):
    sys.path.insert(0, str(S.ROOT / "scripts"))
    import backup_private as B
    h = Hosts(tmp_path, monkeypatch, lease("me", 60))
    h.use("me")
    note = tmp_path / "root/data/raw/v5_ops/note.json"
    note.parent.mkdir(parents=True)
    git(tmp_path / "me", "config", "commit.gpgsign", "false")
    real = B.push

    def push(repo, branch, tries=4):
        monkeypatch.setattr(B, "push", real)
        S.claim(False, 3300)
        return real(repo, branch, tries)
    monkeypatch.setattr(B, "push", push)
    for k in range(3):
        note.write_text(str(k))
        B.backup(tmp_path / "root", tmp_path / "me")
        assert git(h.remote, "show", f"{S.BRANCH}:data/raw/v5_ops/note.json") == str(k)
    assert S.since(h.lease()["renewed_utc"]) < 60


def test_a_failing_report_does_not_stop_the_shift(capsys):
    S.guarded(lambda: 1 / 0)
    assert "ZeroDivisionError" in capsys.readouterr().out


@pytest.mark.parametrize("theirs,mine,twin,blocked", [("s1", "s1", False, False), ("s1", "s1", True, True), ("s1", "s2", False, True), ("", "", False, True)])
def test_a_replaced_container_need_not_wait_for_itself(monkeypatch, theirs, mine, twin, blocked):
    monkeypatch.setattr(S, "host_id", lambda: "me")
    monkeypatch.setattr(S, "SESSION", mine)
    monkeypatch.setattr(S, "another_here", lambda: twin)
    assert bool(S.lease_holder(dict(lease("other", 60), session=theirs))) is blocked


def test_a_failed_release_is_only_reported(capsys):
    def gone():
        raise S.Unreachable("no answer")
    S.guarded(gone)
    assert "no answer" in capsys.readouterr().out
