"""Small non-interactive git wrapper."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ai_kb.notify import notify
from ai_kb.security.secrets import scan_paths


def run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def is_git_repo(repo: Path) -> bool:
    if not repo.exists():
        return False
    result = run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    return result.returncode == 0 and result.stdout.strip() == "true"


def _staged_files(repo: Path) -> list[Path]:
    result = run_git(repo, ["diff", "--cached", "--name-only", "--diff-filter=ACMR"])
    if result.returncode != 0:
        return []
    return [repo / line.strip() for line in result.stdout.splitlines() if line.strip()]


def current_branch(repo: Path) -> str | None:
    result = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    if result.returncode != 0:
        return None
    branch = result.stdout.strip()
    return None if branch == "HEAD" else branch


def configured_remote(repo: Path, branch: str) -> str | None:
    result = run_git(repo, ["config", "--get", f"branch.{branch}.remote"])
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    remotes = run_git(repo, ["remote"])
    if remotes.returncode != 0:
        return None
    names = [line.strip() for line in remotes.stdout.splitlines() if line.strip()]
    if "origin" in names:
        return "origin"
    return names[0] if names else None


def configured_remote_branch(repo: Path, branch: str) -> str:
    result = run_git(repo, ["config", "--get", f"branch.{branch}.merge"])
    if result.returncode == 0 and result.stdout.strip().startswith("refs/heads/"):
        return result.stdout.strip().removeprefix("refs/heads/")
    return branch


def upstream_exists(repo: Path) -> bool:
    result = run_git(repo, ["rev-parse", "--verify", "--quiet", "@{u}"])
    return result.returncode == 0


def publish(repo: Path) -> tuple[bool, str]:
    branch = current_branch(repo)
    if branch is None:
        return False, "cannot sync from detached HEAD"
    remote = configured_remote(repo, branch)
    if remote is None:
        return False, "no git remote configured; add origin or set data_repo_path to a clone"
    remote_branch = configured_remote_branch(repo, branch)
    fetch = run_git(repo, ["fetch", "--prune", remote])
    if fetch.returncode != 0:
        return False, fetch.stderr or fetch.stdout
    if upstream_exists(repo):
        pull = run_git(repo, ["pull", "--rebase"])
        if pull.returncode != 0:
            # Never leave the vault mid-rebase: a wedged rebase makes every
            # later daily run stage into a broken state. Abort restores the
            # pre-pull commit; the conflict is reported for manual resolution.
            abort = run_git(repo, ["rebase", "--abort"])
            detail = pull.stderr or pull.stdout
            if abort.returncode == 0:
                return False, f"pull --rebase failed; rebase aborted, worktree restored: {detail}"
            return False, f"pull --rebase failed and abort also failed ({abort.stderr}): {detail}"
        push = run_git(repo, ["push"])
        return push.returncode == 0, push.stderr or push.stdout
    push = run_git(repo, ["push", "-u", remote, f"HEAD:refs/heads/{remote_branch}"])
    return push.returncode == 0, push.stderr or push.stdout


def sync(repo: Path, message: str) -> tuple[bool, str]:
    if not is_git_repo(repo):
        return (
            False,
            f"{repo} is not a git work tree; clone/create the private ai-kb-vault "
            "repo and point data_repo_path to that clone",
        )
    run_git(repo, ["add", "."])
    diff = run_git(repo, ["diff", "--cached", "--quiet"])
    if diff.returncode == 0:
        return publish(repo)
    # Second secret-scan defense line before anything leaves the machine
    # (requirements §10.4): even if redaction missed something, refuse to push.
    findings = scan_paths(_staged_files(repo))
    if findings:
        locations = ", ".join(f"{f.path.name}:{f.line}" for f in findings[:5])
        notify(
            "ai-kb: 推送已中止",
            f"暂存区有 {len(findings)} 处疑似密钥（{locations}），未推送到云端。",
        )
        return False, f"aborted: possible secrets staged ({locations})"
    commit = run_git(repo, ["commit", "-m", message])
    if commit.returncode != 0:
        return False, commit.stderr or commit.stdout
    return publish(repo)


def commit_paths(repo: Path, paths: list[Path], message: str) -> tuple[bool, str]:
    """Stage and commit a specific set of paths (no push). Used by evolve so each
    applied proposal lands as its own revertible commit. No-op outside a git repo."""
    if not is_git_repo(repo):
        return True, "not a git repo, skipped"
    rels = [str(p) for p in paths]
    add = run_git(repo, ["add", "--", *rels])
    if add.returncode != 0:
        return False, add.stderr or add.stdout
    diff = run_git(repo, ["diff", "--cached", "--quiet", "--", *rels])
    if diff.returncode == 0:
        return True, "no changes"
    findings = scan_paths([p for p in paths if p.is_file()])
    if findings:
        return False, "aborted: possible secrets in refactor output"
    commit = run_git(repo, ["commit", "-m", message])
    return commit.returncode == 0, commit.stderr or commit.stdout
