"""U4: hybrid index — FTS5 dual-table, sqlite-vec, versioning, resume, degradation."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import structlog

from ai_kb.config import AppConfig
from ai_kb.context import Context
from ai_kb.models import CleanConversation, Message, Role, Source
from ai_kb.state.db import StateDB
from ai_kb.v2 import chunkindex


def make_ctx(tmp_path: Path, llm_enabled: bool = False, model: str = "stub-embed") -> Context:
    config = AppConfig.model_validate(
        {
            "host": "mac",
            "data_repo_path": str(tmp_path / "vault"),
            "local_state_dir": str(tmp_path / "state"),
            "llm": {"enabled": llm_enabled},
            "v2": {"embedding_model": model, "embedding_dimensions": 8},
        }
    )
    config.data_repo_path.mkdir(parents=True, exist_ok=True)
    config.local_state_dir.mkdir(parents=True, exist_ok=True)
    db = StateDB(config.local_state_dir / "state.sqlite3")
    return Context(config=config, db=db, logger=structlog.get_logger())


def write_conv(vault: Path, conv_id: str, text: str, host: str = "mac") -> Path:
    conv = CleanConversation(
        id=conv_id,
        source=Source.claude_code,
        host=host,
        messages=[
            Message(role=Role.user, text=text),
            Message(role=Role.assistant, text=f"回答:{text}的结论如下,详见分析。"),
        ],
        content_hash=hashlib.sha256(text.encode()).hexdigest()[:12],
        message_count=2,
    )
    path = vault / "archive" / "claude-code" / "2026" / "07" / f"{conv_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(conv.model_dump_json(by_alias=True), encoding="utf-8")
    return path


def stub_vector(text: str, dims: int = 8) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [digest[i] / 255.0 for i in range(dims)]


def test_index_run_idempotent_and_bilingual_fts(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "zh1", "可转债的转股溢价率应该怎么评估,当前市场偏贵吗")
    write_conv(ctx.vault_dir, "en1", "how to speed up docker build cache layers on ci")
    write_conv(ctx.vault_dir, "win1", "来自另一台主机的对话:网格交易参数复盘", host="win")
    entry_dir = ctx.vault_dir / "v2" / "entries" / "投资"
    entry_dir.mkdir(parents=True)
    (entry_dir / "mac-01ENTRY.md").write_text(
        "---\nid: mac-01ENTRY\n---\n\n结论:转债溢价率超过 40% 时不参与。", encoding="utf-8"
    )

    result = chunkindex.run(ctx)
    assert result.counts["indexed"] == 4
    again = chunkindex.run(ctx)
    assert again.counts["indexed"] == 0
    assert again.counts["skipped"] == 4

    index = chunkindex.open_index(ctx)
    try:
        zh_hits = index.fts_search("转股溢价率 评估")
        assert any(row["ref_id"] == "zh1" for row in zh_hits)
        en_hits = index.fts_search("docker cache")
        assert any(row["ref_id"] == "en1" for row in en_hits)
        cross_host = index.fts_search("网格交易")
        assert any(row["ref_id"] == "win1" for row in cross_host)
        entry_hits = index.fts_search("溢价率 不参与")
        assert any(row["kind"] == "entry" and row["ref_id"] == "mac-01ENTRY" for row in entry_hits)
    finally:
        index.close()


def test_version_change_triggers_full_rebuild(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "c1", "第一次索引的内容,关于旅行规划的讨论细节。")
    assert chunkindex.run(ctx).counts["indexed"] == 1

    ctx2 = make_ctx(tmp_path, model="another-embedder")
    result = chunkindex.run(ctx2)
    assert result.counts["indexed"] == 1
    assert result.counts["skipped"] == 0


def test_embed_failure_writes_fts_and_marks_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = make_ctx(tmp_path, llm_enabled=True)

    def boom(_ctx: Context, _texts: list[str]) -> list[list[float]]:
        raise RuntimeError("api down")

    monkeypatch.setattr(chunkindex, "embed_texts", boom)
    write_conv(ctx.vault_dir, "c1", "embedding 挂了也要能关键词检索到这句话的内容。")
    result = chunkindex.run(ctx)
    assert result.counts["vec_pending"] > 0

    index = chunkindex.open_index(ctx)
    try:
        hits = index.fts_search("关键词检索")
        assert any(row["ref_id"] == "c1" for row in hits)
    finally:
        index.close()


def test_pending_vectors_backfilled_when_api_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = make_ctx(tmp_path, llm_enabled=True)

    calls = {"n": 0}

    def flaky(_ctx: Context, texts: list[str]) -> list[list[float]]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first call fails")
        return [stub_vector(t) for t in texts]

    monkeypatch.setattr(chunkindex, "embed_texts", flaky)
    write_conv(ctx.vault_dir, "c1", "恢复后向量应当补齐,这段文字用于最近邻验证。")
    chunkindex.run(ctx)  # first run: embed fails at index time, backfill succeeds

    index = chunkindex.open_index(ctx)
    try:
        assert index.pending_chunks() == []
        query_vec = stub_vector("user: 恢复后向量应当补齐,这段文字用于最近邻验证。")
        hits = index.vec_search(query_vec, limit=3)
        assert hits and hits[0]["ref_id"] == "c1"
    finally:
        index.close()


def test_fts_only_mode_without_extension_support(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chunkindex, "vector_support", lambda: False)
    ctx = make_ctx(tmp_path)
    write_conv(ctx.vault_dir, "c1", "没有扩展加载能力时退化为纯 FTS 模式运行。")
    result = chunkindex.run(ctx)
    assert result.counts["fts_only"] == 1
    index = chunkindex.open_index(ctx)
    try:
        assert index.fts_search("退化为纯")
        assert index.vec_search([0.0] * 8) == []
    finally:
        index.close()


def test_chunking_packs_and_splits() -> None:
    blocks = chunkindex.chunk_text("短段落一\n\n" + "长" * 3000 + "\n\n短段落二", chunk_chars=1200)
    assert all(len(c) <= 1200 for c in blocks)
    assert sum(len(c) for c in blocks) >= 3000
