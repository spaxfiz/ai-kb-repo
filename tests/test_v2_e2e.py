"""U10: end-to-end — v2 default chain, frozen legacy outputs, egress invariant."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ai_kb.cli import app
from ai_kb.v2 import chunkindex, ingest

FAKE_KEY = "sk-" + "abcdefghijklmnopqrstuvwxyz123456"


def write_config(path: Path, source_dir: Path, vault: Path, state: Path, llm: bool) -> None:
    path.write_text(
        f'''
host = "windows"
data_repo_path = "{vault.as_posix()}"
local_state_dir = "{state.as_posix()}"

[sources.claude_code]
enabled = true
paths = ["{source_dir.as_posix()}"]
glob = "**/*.jsonl"

[llm]
enabled = {"true" if llm else "false"}
filter_model = "mock"
distill_model = "mock"
max_retries = 1
timeout_seconds = 1

[v2]
embedding_model = "stub"
embedding_dimensions = 8
''',
        encoding="utf-8",
    )


def write_trace(path: Path) -> None:
    rows = []
    rows.append(
        {
            "sessionId": "e2e-session",
            "timestamp": "2026-07-01T10:00:00+08:00",
            "role": "user",
            "content": f"帮我定一个投资纪律,顺便记下 token={FAKE_KEY} 别丢了。",
        }
    )
    rows.append(
        {
            "sessionId": "e2e-session",
            "timestamp": "2026-07-01T10:01:00+08:00",
            "role": "assistant",
            "content": [{"type": "text", "text": "建议:转债溢价率超过40%不参与。" * 20}],
        }
    )
    # a short correction turn → signal keeps this conversation
    rows.append(
        {
            "sessionId": "e2e-session",
            "timestamp": "2026-07-01T10:02:00+08:00",
            "role": "user",
            "content": "不对,阈值应该是35%",
        }
    )
    rows.append(
        {
            "sessionId": "e2e-session",
            "timestamp": "2026-07-01T10:03:00+08:00",
            "role": "assistant",
            "content": [{"type": "text", "text": "好的,记为35%。" * 30}],
        }
    )
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def test_default_chain_freezes_legacy_and_preserves_existing_vault(tmp_path: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    write_trace(source / "trace.jsonl")
    vault = tmp_path / "vault"
    legacy_note = vault / "notes" / "_moc" / "old.md"
    legacy_note.parent.mkdir(parents=True)
    legacy_note.write_text("v1 legacy content", encoding="utf-8")
    config = tmp_path / "c.toml"
    write_config(config, source, vault, tmp_path / "state", llm=False)

    result = CliRunner().invoke(app, ["run", "--no-sync", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert legacy_note.read_text(encoding="utf-8") == "v1 legacy content"  # 存量只读
    assert (vault / "v2" / "stats" / "windows.json").exists()
    assert "signal:" in result.output
    # legacy transition channel still reachable explicitly
    only = CliRunner().invoke(app, ["run", "--only", "distill", "--config", str(config)])
    assert only.exit_code == 0, only.output
    assert "LLM disabled" in only.output


def test_no_secret_ever_reaches_external_apis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redaction-before-egress invariant: raw secrets never appear in any
    stubbed embedding/LLM payload across a full run."""
    source = tmp_path / "src"
    source.mkdir()
    write_trace(source / "trace.jsonl")
    config = tmp_path / "c.toml"
    write_config(config, source, tmp_path / "vault", tmp_path / "state", llm=True)

    captured: list[str] = []

    def fake_embed(_ctx: object, texts: list[str]) -> list[list[float]]:
        captured.extend(texts)
        return [[0.1] * 8 for _ in texts]

    def fake_llm(_model: str, prompt: str, response_model: type, *args: object, **kwargs: object):
        captured.append(prompt)
        return ingest.IngestPayload(entries=[], unroutable="")

    monkeypatch.setattr(chunkindex, "embed_texts", fake_embed)
    monkeypatch.setattr(ingest, "call_structured", fake_llm)

    result = CliRunner().invoke(app, ["run", "--no-sync", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert captured, "expected embedding/ingest payloads to be captured"
    joined = "\n".join(captured)
    assert FAKE_KEY not in joined
    assert "REDACTED" in joined  # the placeholder is what leaves the machine


def test_second_run_is_incremental(tmp_path: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    write_trace(source / "trace.jsonl")
    config = tmp_path / "c.toml"
    write_config(config, source, tmp_path / "vault", tmp_path / "state", llm=False)
    runner = CliRunner()

    first = runner.invoke(app, ["run", "--no-sync", "--config", str(config)])
    assert first.exit_code == 0, first.output
    second = runner.invoke(app, ["run", "--no-sync", "--config", str(config)])
    assert second.exit_code == 0, second.output
    assert "indexed=0" in second.output.replace(" ", "") or "skipped" in second.output
