from __future__ import annotations

import json
from pathlib import Path

from ai_kb.config import AppConfig, FileSourceConfig, SourcesConfig
from ai_kb.context import make_context
from ai_kb.pipeline import collect


def test_collect_retries_file_with_same_fingerprint_after_clean_failure(tmp_path: Path) -> None:
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    trace = source_dir / "demo.jsonl"
    trace.write_text(
        json.dumps({"sessionId": "demo", "role": "user", "content": "hello"}),
        encoding="utf-8",
    )
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
        sources=SourcesConfig(
            claude_code=FileSourceConfig(
                enabled=True,
                paths=[source_dir.as_posix()],
                glob="*.jsonl",
            )
        ),
    )
    ctx = make_context(cfg)
    try:
        first = collect.run(ctx)
        assert first.counts == {"staged": 1, "skipped": 0}

        ctx.db.mark_staging_error("claude-code", str(trace.resolve()), "temporary parse failure")

        retry = collect.run(ctx)

        assert retry.counts == {"staged": 1, "skipped": 0}
        row = ctx.db.one(
            "SELECT status, error FROM staging_files WHERE source = ? AND path = ?",
            ["claude-code", str(trace.resolve())],
        )
        assert row is not None
        assert row["status"] == "collected"
        assert row["error"] is None
    finally:
        ctx.db.close()
