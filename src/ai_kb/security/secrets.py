"""Secret scanning used by pre-commit and smoke checks."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from ai_kb.pipeline.redact import CONTEXT_SECRET, PATTERNS, shannon_entropy


@dataclass(frozen=True)
class SecretFinding:
    path: Path
    line: int
    kind: str
    excerpt: str


def scan_text(text: str, path: Path) -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if "<REDACTED:" in line:
            continue
        matched_spans: list[tuple[int, int]] = []
        for kind, pattern in PATTERNS:
            for match in pattern.finditer(line):
                matched_spans.append(match.span())
                findings.append(
                    SecretFinding(path=path, line=line_number, kind=kind, excerpt=mask(match.group(0)))
                )
        for match in CONTEXT_SECRET.finditer(line):
            value = match.group(1)
            if any(start <= match.start(1) and match.end(1) <= end for start, end in matched_spans):
                continue
            if len(value) >= 24 and shannon_entropy(value) >= 3.5:
                findings.append(
                    SecretFinding(
                        path=path,
                        line=line_number,
                        kind="HIGH_ENTROPY_SECRET",
                        excerpt=mask(value),
                    )
                )
    return findings


def scan_paths(paths: list[Path]) -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for path in paths:
        if not path.exists() or not path.is_file():
            continue
        if path.stat().st_size > 5 * 1024 * 1024:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            continue
        findings.extend(scan_text(text, path))
    return findings


def staged_paths(repo: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd=repo,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    return [repo / line.strip() for line in result.stdout.splitlines() if line.strip()]


def mask(value: str) -> str:
    if len(value) <= 12:
        return value[:2] + "***"
    return f"{value[:6]}...{value[-4:]}"
