"""Small non-interactive git wrapper."""

from __future__ import annotations

import subprocess
from pathlib import Path


def run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )


def sync(repo: Path, message: str) -> tuple[bool, str]:
    run_git(repo, ["add", "."])
    diff = run_git(repo, ["diff", "--cached", "--quiet"])
    if diff.returncode == 0:
        return True, "no changes"
    commit = run_git(repo, ["commit", "-m", message])
    if commit.returncode != 0:
        return False, commit.stderr or commit.stdout
    pull = run_git(repo, ["pull", "--rebase"])
    if pull.returncode != 0:
        return False, pull.stderr or pull.stdout
    push = run_git(repo, ["push"])
    return push.returncode == 0, push.stderr or push.stdout
