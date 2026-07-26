from __future__ import annotations

import json
import os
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


def test_collect_rechecks_known_files_below_global_watermark(tmp_path: Path) -> None:
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    old_trace = source_dir / "old.jsonl"
    new_trace = source_dir / "new.jsonl"
    old_trace.write_text(
        json.dumps({"sessionId": "old", "role": "user", "content": "first"}),
        encoding="utf-8",
    )
    new_trace.write_text(
        json.dumps({"sessionId": "new", "role": "user", "content": "newer"}),
        encoding="utf-8",
    )
    os.utime(old_trace, (100, 100))
    os.utime(new_trace, (200, 200))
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
        assert first.counts == {"staged": 2, "skipped": 0}

        old_trace.write_text(
            json.dumps({"sessionId": "old", "role": "user", "content": "first updated"}),
            encoding="utf-8",
        )
        os.utime(old_trace, (150, 150))

        second = collect.run(ctx)

        assert second.counts == {"staged": 1, "skipped": 1}
        row = ctx.db.one(
            "SELECT fingerprint, last_seen FROM source_files WHERE source = ? AND path = ?",
            ["claude-code", str(old_trace.resolve())],
        )
        assert row is not None
        assert row["last_seen"] == 150
    finally:
        ctx.db.close()
