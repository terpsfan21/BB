"""The running code is never changed under a registered model by a merge."""
import json
import subprocess

import pytest

from research_v5.ops import host


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], capture_output=True, text=True, check=True).stdout


def test_a_merge_cannot_change_registered_code(tmp_path, monkeypatch):
    bare, live, other = tmp_path / "bare", tmp_path / "live", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(tmp_path, "init", "-q", "-b", host.BRANCH, str(live))
    (live / "research_v5/ops").mkdir(parents=True)
    (live / "research_v5/ops/engine.py").write_text("one\n")
    (live / "note.txt").write_text("one\n")
    git(live, "add", "."), git(live, "commit", "-qm", "a"), git(live, "remote", "add", "origin", str(bare)), git(live, "push", "-q", "origin", host.BRANCH)
    git(tmp_path, "clone", "-q", "-b", host.BRANCH, str(bare), str(other))
    monkeypatch.setattr(host, "ROOT", live)
    monkeypatch.setattr(host, "OPS", tmp_path / "ops")

    def push(name, text):
        (other / name).write_text(text)
        git(other, "commit", "-qam", text), git(other, "push", "-q", "origin", host.BRANCH)

    push("research_v5/ops/engine.py", "two\n")
    assert host.update() is None and (live / "research_v5/ops/engine.py").read_text() == "two\n"       # nothing is registered yet
    j = tmp_path / "ops/journal/v3"
    j.mkdir(parents=True)
    (j / "2027-01.jsonl").write_text(json.dumps(dict(kind="registration", body=dict(core_sha256={"research_v5/ops/engine.py": "x"})), separators=(",", ":")) + "\n")
    push("note.txt", "two\n")
    assert host.update() is None and (live / "note.txt").read_text() == "two\n"
    push("research_v5/ops/engine.py", "three\n")
    assert "REFUSED" in host.update() and (live / "research_v5/ops/engine.py").read_text() == "two\n"
    git(bare, "update-ref", "-d", "refs/heads/" + host.BRANCH)
    assert "skipped" in host.update()


def private(tmp, monkeypatch):
    """A remote with an old main and a newer backup branch, and this machine's clone of it."""
    bare, first, repo = tmp / "bare", tmp / "first", tmp / "bb-private-data"
    git(tmp, "init", "-q", "--bare", "-b", "main", str(bare))
    git(tmp, "clone", "-q", str(bare), str(first))
    git(first, "checkout", "-q", "-B", "main")
    for branch, text in (("main", "old"), (host.BRANCH, "newer"), (host.BRANCH, "newest")):
        if branch != "main" and text == "newer":
            git(first, "checkout", "-q", "-b", branch)
        (first / "journal").write_text(text)
        git(first, "add", "."), git(first, "commit", "-qm", text), git(first, "push", "-q", "origin", branch)
    monkeypatch.setattr(host, "REPO", repo)
    return bare, repo


@pytest.mark.parametrize("clone", [(), ("--single-branch",), ("-b", host.BRANCH)])
def test_a_new_machine_restores_from_the_newest_backup_whatever_was_checked_out(tmp_path, monkeypatch, clone):
    bare, repo = private(tmp_path, monkeypatch)
    git(tmp_path, "clone", "-q", *clone, str(bare), str(repo))
    assert host.newest_backup() is None and (repo / "journal").read_text() == "newest"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == host.BRANCH


def test_a_branch_of_the_same_name_made_from_main_is_brought_up_to_date(tmp_path, monkeypatch):
    bare, repo = private(tmp_path, monkeypatch)
    git(tmp_path, "clone", "-q", str(bare), str(repo))
    git(repo, "checkout", "-q", "-b", host.BRANCH, "--no-track", "origin/main")
    assert (repo / "journal").read_text() == "old"
    assert host.newest_backup() is None and (repo / "journal").read_text() == "newest"


def test_local_work_is_never_thrown_away(tmp_path, monkeypatch, capsys):
    bare, repo = private(tmp_path, monkeypatch)
    git(tmp_path, "clone", "-q", str(bare), str(repo))
    git(repo, "checkout", "-q", "-b", host.BRANCH, "--no-track", "origin/main")
    (repo / "journal").write_text("mine")
    git(repo, "commit", "-qam", "mine")
    monkeypatch.setattr(host, "ROOT", tmp_path / "root")
    monkeypatch.setattr(host, "OPS", tmp_path / "root/data/raw/v5_ops")
    (tmp_path / "root/.venv/bin").mkdir(parents=True)
    (tmp_path / "root/.venv/bin/python").write_text("")
    assert host.prepare() is False and "NOT RESTORED" in capsys.readouterr().out
    assert (repo / "journal").read_text() == "mine"
