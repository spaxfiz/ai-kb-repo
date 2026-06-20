from __future__ import annotations

import subprocess
from pathlib import Path

from typer.testing import CliRunner

from ai_kb.cli import app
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
