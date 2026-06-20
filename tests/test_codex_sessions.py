from __future__ import annotations

import json
from pathlib import Path

from ai_kb.config import AppConfig, FileSourceConfig, SourcesConfig
from ai_kb.context import make_context
from ai_kb.pipeline import collect


def test_collects_codex_session_jsonl(tmp_path: Path, monkeypatch) -> None:
    source_dir = tmp_path / ".codex" / "sessions" / "2026" / "06" / "19"
    source_dir.mkdir(parents=True)
    trace = source_dir / "rollout-demo.jsonl"
    trace.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "sessionId": "demo-session",
                        "role": "user",
                        "content": "hello from codex",
                    }
                ),
                json.dumps(
                    {
                        "sessionId": "demo-session",
                        "role": "assistant",
                        "content": "hi",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
        sources=SourcesConfig(
            codex=FileSourceConfig(
                enabled=True,
                paths=[(tmp_path / ".codex" / "sessions").as_posix()],
                glob="**/*.jsonl",
            )
        ),
    )
    ctx = make_context(cfg)
    try:
        result = collect.run(ctx)
        assert result.counts["staged"] == 1
        row = ctx.db.one(
            "SELECT source, path FROM staging_files WHERE source = ?",
            ["codex"],
        )
        assert row is not None
        assert row["source"] == "codex"
        assert "rollout-demo.jsonl" in row["path"]
    finally:
        ctx.db.close()
