from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from ai_kb.cli import app
from ai_kb.context import RunLock
from ai_kb.sync.git_sync import sync


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )


def test_sync_fails_for_invalid_git_work_tree(tmp_path) -> None:
    repo = tmp_path / "vault"
    (repo / ".git" / "hooks").mkdir(parents=True)

    ok, message = sync(repo, "test")

    assert ok is False
    assert "not a git work tree" in message
    assert "data_repo_path" in message


def test_run_only_sync_exits_nonzero_for_invalid_git_work_tree(tmp_path: Path) -> None:
    repo = tmp_path / "vault"
    (repo / ".git" / "hooks").mkdir(parents=True)
    config = tmp_path / "config.toml"
    config.write_text(
        f'''
host = "windows"
data_repo_path = "{repo.as_posix()}"
local_state_dir = "{(tmp_path / "state").as_posix()}"
''',
        encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["run", "--only", "sync", "--config", str(config)])

    assert result.exit_code == 1
    assert "sync: failed" in result.output
    assert "not a git work tree" in result.output


def test_sync_publishes_existing_commit_when_remote_branch_is_missing(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    local = tmp_path / "vault"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(local)], check=True, capture_output=True)
    git(local, "config", "user.email", "test@example.com")
    git(local, "config", "user.name", "Test User")
    git(local, "remote", "add", "origin", str(remote))
    git(local, "config", "branch.main.remote", "origin")
    git(local, "config", "branch.main.merge", "refs/heads/main")
    (local / "notes").mkdir()
    (local / "notes" / "demo.md").write_text("hello", encoding="utf-8")
    assert git(local, "add", ".").returncode == 0
    assert git(local, "commit", "-m", "initial").returncode == 0

    ok, message = sync(local, "test")

    assert ok is True, message
    assert git(local, "rev-parse", "--verify", "@{u}").returncode == 0
    assert git(remote, "rev-parse", "--verify", "refs/heads/main").returncode == 0


def _make_clone_pair(tmp_path: Path) -> tuple[Path, Path, Path]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    clones = []
    for name in ("host-a", "host-b"):
        clone = tmp_path / name
        subprocess.run(["git", "clone", str(remote), str(clone)], check=True, capture_output=True)
        git(clone, "config", "user.email", f"{name}@example.com")
        git(clone, "config", "user.name", name)
        clones.append(clone)
    seed = clones[0] / "seed.md"
    seed.write_text("seed", encoding="utf-8")
    assert sync(clones[0], "seed")[0]
    git(clones[1], "pull")
    return remote, clones[0], clones[1]


def test_sync_rebase_conflict_aborts_and_restores_clean_state(tmp_path: Path) -> None:
    _, a, b = _make_clone_pair(tmp_path)
    (a / "seed.md").write_text("from-a", encoding="utf-8")
    assert sync(a, "a-edit")[0]
    (b / "seed.md").write_text("from-b", encoding="utf-8")

    ok, message = sync(b, "b-edit")

    assert ok is False
    assert "rebase aborted" in message
    assert not (b / ".git" / "rebase-merge").exists()
    assert not (b / ".git" / "rebase-apply").exists()
    status = git(b, "status", "--porcelain").stdout
    assert status.strip() == "", status


def test_two_hosts_disjoint_entry_files_both_survive_sync(tmp_path: Path) -> None:
    """AE5: same-day entries from two hosts coexist with no conflict."""
    remote, a, b = _make_clone_pair(tmp_path)
    entry_a = a / "v2" / "entries" / "投资" / "host-a-01AAAA.md"
    entry_b = b / "v2" / "entries" / "投资" / "host-b-01BBBB.md"
    entry_a.parent.mkdir(parents=True)
    entry_b.parent.mkdir(parents=True)
    entry_a.write_text("a", encoding="utf-8")
    entry_b.write_text("b", encoding="utf-8")

    ok_a, msg_a = sync(a, "entry a")
    ok_b, msg_b = sync(b, "entry b")

    assert ok_a, msg_a
    assert ok_b, msg_b
    git(a, "pull")
    assert (a / "v2" / "entries" / "投资" / "host-b-01BBBB.md").exists()
    assert (a / "v2" / "entries" / "投资" / "host-a-01AAAA.md").exists()


def test_run_lock_blocks_second_holder_and_releases(tmp_path: Path) -> None:
    lock1 = RunLock(tmp_path)
    lock2 = RunLock(tmp_path)
    assert lock1.acquire()
    assert lock2.acquire() is False
    assert lock2.held_by_other()
    lock1.release()
    assert lock2.acquire()
    lock2.release()


def test_run_lock_reclaims_stale_dead_pid(tmp_path: Path) -> None:
    lock = RunLock(tmp_path)
    lock.path.parent.mkdir(parents=True, exist_ok=True)
    lock.path.write_text(json.dumps({"pid": 999999999, "started_at": 0}), encoding="utf-8")
    assert lock.acquire()
    data = json.loads(lock.path.read_text(encoding="utf-8"))
    assert data["pid"] == os.getpid()
    lock.release()
