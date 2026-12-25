"""The running code is never changed under a registered model by a merge."""
import json
import subprocess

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
