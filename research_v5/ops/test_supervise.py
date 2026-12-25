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


def lease_repo(tmp_path, lease):
    remote, repo = tmp_path / "r.git", tmp_path / "repo"
    run = lambda *a, cwd=None: subprocess.run(a, cwd=cwd, check=True, capture_output=True)
    run("git", "init", "-q", "--bare", str(remote))
    run("git", "clone", "-q", str(remote), str(repo))
    p = repo / "data/raw/v5_ops/lease.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(lease))
    run("git", "add", "-A", cwd=repo)
    run("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "x", cwd=repo)
    run("git", "push", "-q", "-u", "origin", "HEAD", cwd=repo)
    return repo


@pytest.mark.parametrize("host,age,released,blocked", [("other", 60, False, True), ("other", 7200, False, False), ("other", 60, True, False), ("me", 60, False, False)])
def test_lease_blocks_a_second_host(tmp_path, monkeypatch, host, age, released, blocked):
    monkeypatch.setattr(S, "host_id", lambda: "me")
    monkeypatch.setattr(S, "REPO", lease_repo(tmp_path, dict(host=host, renewed_utc=S.iso(S.now() - dt.timedelta(seconds=age)), released=released)))
    assert bool(S.lease_holder()) is blocked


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


def lease(host, age, released=False):
    return dict(host=host, renewed_utc=S.iso(S.now() - dt.timedelta(seconds=age)), released=released)


@pytest.mark.parametrize("own,ok", [(lease("me", 600), True), (lease("me", 7200), False), (lease("other", 60), False), (None, False)])
def test_an_unreachable_repository_stops_only_a_host_without_a_recent_lease(tmp_path, monkeypatch, own, ok):
    repo = lease_repo(tmp_path, lease("me", 60))
    subprocess.run(["git", "-C", str(repo), "remote", "set-url", "origin", str(tmp_path / "gone")], check=True)
    monkeypatch.setattr(S, "REPO", repo)
    monkeypatch.setattr(S, "OPS", tmp_path)
    monkeypatch.setattr(S, "host_id", lambda: "me")
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    if own:
        (tmp_path / "lease.json").write_text(json.dumps(own))
    if ok:
        assert S.lease_holder() is None
    else:
        with pytest.raises(SystemExit, match="cannot read the lease"):
            S.lease_holder()


def test_a_new_host_shows_its_claim_before_it_polls(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "OPS", tmp_path)
    monkeypatch.setattr(S, "host_id", lambda: "me")
    pushed = []
    monkeypatch.setattr(S, "publish_claim", lambda old, new: pushed.append(new))
    answers = [lease("old", 9000), "confirm"]

    def remote(*, allow_local=True):
        answer = answers.pop(0)
        if answer == "confirm":
            assert not allow_local
            return pushed[-1]
        return answer

    monkeypatch.setattr(S, "remote_lease", remote)
    S.claim(False)
    assert [p["host"] for p in pushed] == ["me"]
    answers[:] = [lease("old", 9000), lease("other", 5)]
    with pytest.raises(SystemExit, match="same time"):
        S.claim(False)
    answers[:] = [lease("me", 60)]
    S.claim(False)                                          # an ordinary shift change pushes nothing
    assert len(pushed) == 2


def test_a_failing_report_does_not_stop_the_shift(capsys):
    S.guarded(lambda: 1 / 0)
    assert "ZeroDivisionError" in capsys.readouterr().out


@pytest.mark.parametrize("theirs,mine,twin,blocked", [("s1", "s1", False, False), ("s1", "s1", True, True), ("s1", "s2", False, True), ("", "", False, True)])
def test_a_replaced_container_need_not_wait_for_itself(monkeypatch, theirs, mine, twin, blocked):
    monkeypatch.setattr(S, "host_id", lambda: "me")
    monkeypatch.setattr(S, "SESSION", mine)
    monkeypatch.setattr(S, "another_here", lambda: twin)
    assert bool(S.lease_holder(dict(lease("other", 60), session=theirs))) is blocked


@pytest.mark.parametrize("after", [None, "expired", "released", "same_session"])
def test_new_claim_needs_positive_remote_confirmation(tmp_path, monkeypatch, after):
    monkeypatch.setattr(S, "OPS", tmp_path)
    monkeypatch.setattr(S, "SESSION", "current")
    monkeypatch.setattr(S, "host_id", lambda: "me")
    monkeypatch.setattr(S, "another_here", lambda: False)
    old = dict(lease("other", 9000), session="current")
    remote = dict(expired=old, released=lease("other", 1, True), same_session=dict(old, renewed_utc=S.iso(S.now()))).get(after)
    answers = [old, remote]
    monkeypatch.setattr(S, "remote_lease", lambda **kw: answers.pop(0))
    monkeypatch.setattr(S, "publish_claim", lambda old, new: None)
    with pytest.raises(SystemExit, match="claim"):
        S.claim(False)
    assert not (tmp_path / "lease.json").exists()


def test_claim_writes_only_the_lease_and_cannot_replace_a_competing_claim(tmp_path, monkeypatch):
    old = lease("expired", 9000)
    repo = lease_repo(tmp_path, old)
    git = lambda *args: subprocess.run(["git", "-C", str(repo), *args], check=True, text=True, capture_output=True).stdout.strip()
    git("config", "user.name", "test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    monkeypatch.setattr(S, "REPO", repo)
    monkeypatch.setattr(S, "BRANCH", git("branch", "--show-current"))
    (repo / "other.txt").write_text("staged separately")
    git("add", "other.txt")
    before = git("write-tree")
    winner = lease("winner", 0)
    S.publish_claim(old, winner)
    assert S.remote_lease(allow_local=False) == winner
    assert git("diff", "--name-only", "HEAD", "FETCH_HEAD") == "data/raw/v5_ops/lease.json"
    assert git("write-tree") == before
    with pytest.raises(SystemExit, match="changed before"):
        S.publish_claim(old, lease("loser", 0))
    assert S.remote_lease(allow_local=False) == winner


def test_a_local_lease_cannot_confirm_a_remote_write(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "OPS", tmp_path)
    monkeypatch.setattr(S, "REPO", tmp_path / "gone")
    monkeypatch.setattr(S, "host_id", lambda: "me")
    S.write_lease()
    with pytest.raises(SystemExit, match="cannot read"):
        S.remote_lease(tries=1, allow_local=False)


def test_shift_with_too_little_lease_remaining_confirms_a_renewal(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "OPS", tmp_path)
    monkeypatch.setattr(S, "host_id", lambda: "me")
    old, published = lease("me", 3600), []

    def remote(*, allow_local=True):
        assert not allow_local
        return published[-1] if published else old

    monkeypatch.setattr(S, "remote_lease", remote)
    monkeypatch.setattr(S, "publish_claim", lambda previous, new: published.append(new))
    S.claim(False)
    assert len(published) == 1 and published[0]["host"] == "me"
    S.claim(False)
    assert len(published) == 1
