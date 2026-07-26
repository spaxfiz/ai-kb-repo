from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ai_kb.cli import app


def write_config(path: Path, source_dir: Path, vault_dir: Path, state_dir: Path) -> None:
    path.write_text(
        f'''
host = "windows"
data_repo_path = "{vault_dir.as_posix()}"
local_state_dir = "{state_dir.as_posix()}"

[sources.claude_code]
enabled = true
paths = ["{source_dir.as_posix()}"]
glob = "**/*.jsonl"

[sources.web_export]
enabled = false
inbox = "{(state_dir / "inbox").as_posix()}"

[llm]
enabled = false
filter_model = "mock"
distill_model = "mock"
classify_model = "mock"
evolve_model = "mock"
temperature = 0.2
max_retries = 1
''',
        encoding="utf-8",
    )


def write_trace(path: Path) -> None:
    fake_openai_key = "sk-" + "abcdefghijklmnopqrstuvwxyz123456"
    rows = [
        {
            "sessionId": "demo-session",
            "timestamp": "2026-06-16T10:00:00+08:00",
            "role": "user",
            "content": (
                "Please help me make an architecture decision and record "
                f"token={fake_openai_key}"
            ),
        },
        {
            "sessionId": "demo-session",
            "timestamp": "2026-06-16T10:01:00+08:00",
            "role": "assistant",
            "content": [
                {"type": "thinking", "text": "hidden chain of thought"},
                {
                    "type": "text",
                    "text": (
                        "Decision: use SQLite for local state because it is "
                        "simple to deploy and can be rebuilt."
                    ),
                },
            ],
        },
    ]
    payload = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    path.write_text(payload, encoding="utf-8")


def test_non_llm_backfill_pipeline(tmp_path: Path) -> None:
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    write_trace(source_dir / "demo.jsonl")
    vault_dir = tmp_path / "vault"
    state_dir = tmp_path / "state"
    config_path = tmp_path / "config.toml"
    write_config(config_path, source_dir, vault_dir, state_dir)

    result = CliRunner().invoke(app, ["run", "--no-sync", "--config", str(config_path)])

    assert result.exit_code == 0, result.output
    archive_files = list((vault_dir / "archive").rglob("*.md"))
    assert len(archive_files) == 1
    archive_text = archive_files[0].read_text(encoding="utf-8")
    assert "hidden chain of thought" not in archive_text
    assert "<REDACTED:OPENAI_KEY:" in archive_text
    assert "SQLite for local state" in archive_text
    # v2: stats are per-host under v2/, the Obsidian MOC layer is frozen.
    assert (vault_dir / "v2" / "stats" / "windows.json").exists()
    assert not (vault_dir / "notes" / "_moc" / "_dashboard.md").exists()
    assert "signal:" in result.output and "ingest:" in result.output
    assert "distill" not in result.output and "classify" not in result.output
    manifest_text = (vault_dir / "v2" / "manifest" / "windows.jsonl").read_text(encoding="utf-8")
    assert "demo-session" in manifest_text
    redaction_map = (state_dir / "redaction_map.jsonl").read_text(encoding="utf-8")
    assert "sk-" + "abcdefghijklmnopqrstuvwxyz123456" in redaction_map

    status = CliRunner().invoke(app, ["status", "--config", str(config_path)])
    assert status.exit_code == 0, status.output
    assert json.loads(status.output)["aggregate"] == {"groups": 0, "current": 0, "pending": 0}
