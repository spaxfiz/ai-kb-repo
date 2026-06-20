from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_kb.adapters.base import load_records


def test_jsonl_loader_skips_malformed_lines_when_file_has_valid_records(tmp_path: Path) -> None:
    trace = tmp_path / "trace.jsonl"
    trace.write_text(
        "\n".join(
            [
                json.dumps({"sessionId": "demo", "role": "user", "content": "hello"}),
                '{"sessionId": "demo", "role": "assistant", "content": "truncated',
                json.dumps({"sessionId": "demo", "role": "assistant", "content": "world"}),
            ]
        ),
        encoding="utf-8",
    )

    records = load_records(trace)

    assert [record["content"] for record in records] == ["hello", "world"]


def test_jsonl_loader_fails_when_every_record_is_malformed(tmp_path: Path) -> None:
    trace = tmp_path / "broken.jsonl"
    trace.write_text('{"unterminated": "value\nnot-json', encoding="utf-8")

    with pytest.raises(ValueError, match="No valid JSONL records"):
        load_records(trace)
