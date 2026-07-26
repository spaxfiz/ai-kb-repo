"""U5: hybrid search — RRF, citations, disputed flags, degradation, ask CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ai_kb.cli import app
from ai_kb.context import Context
from ai_kb.v2 import chunkindex, entries, search
from tests.test_v2_index import make_ctx, stub_vector, write_conv


def indexed_ctx(tmp_path: Path) -> Context:
    ctx = make_ctx(tmp_path)
    write_conv(
        ctx.vault_dir,
        "conv-bond",
        "我们讨论了可转债的转股溢价率,结论是溢价率超过百分之四十时不建议参与,估值太贵。",
    )
    write_conv(ctx.vault_dir, "conv-misc", "今天聊了旅行计划,伦敦五日游的路线安排。")
    chunkindex.run(ctx)
    return ctx


def test_fuzzy_zh_query_hits_with_resolvable_source(tmp_path: Path) -> None:
    """AE1: vague phrasing, no exact keyword, still finds the conversation."""
    ctx = indexed_ctx(tmp_path)
    hits, degraded = search.search(ctx, "我之前对转债溢价的看法")
    assert degraded is False  # llm 关闭是配置选择,不算降级
    assert hits
    top = hits[0]
    assert top.ref_id == "conv-bond"
    assert "溢价率" in top.snippet
    assert top.source  # provenance always present


def test_disputed_entry_flagged_in_results(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    old = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision",
        "转债溢价率超40%不参与", "结论:溢价率超40%不参与。", ["conv-bond"],
    )
    entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision",
        "溢价容忍度放宽到50%", "新结论:放宽到50%。", ["conv-new"],
        relation="contradicts", targets=[old.stem],
    )
    chunkindex.run(ctx)
    hits, _ = search.search(ctx, "转债 溢价率 参与")
    entry_hits = [h for h in hits if h.kind == "entry"]
    assert entry_hits
    assert all(h.disputed for h in entry_hits)


def test_vector_leg_failure_degrades_to_fts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AE6: embedding API down → keyword leg still answers, degradation flagged."""
    ctx = indexed_ctx(tmp_path)
    ctx.config.llm.enabled = True

    def boom(_ctx: Context, _texts: list[str]) -> list[list[float]]:
        raise RuntimeError("api down")

    monkeypatch.setattr(chunkindex, "embed_texts", boom)
    hits, degraded = search.search(ctx, "转股溢价率 结论")
    assert degraded is True
    assert any(h.ref_id == "conv-bond" for h in hits)


def test_rrf_prefers_double_leg_hits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = make_ctx(tmp_path, llm_enabled=True)
    monkeypatch.setattr(
        chunkindex, "embed_texts", lambda _ctx, texts: [stub_vector(t) for t in texts]
    )
    write_conv(ctx.vault_dir, "conv-a", "网格交易参数的复盘与结论,步长设为百分之二。")
    write_conv(ctx.vault_dir, "conv-b", "完全无关的内容,做饭菜谱讨论。")
    chunkindex.run(ctx)
    hits, degraded = search.search(ctx, "user: 网格交易参数的复盘与结论,步长设为百分之二。")
    assert degraded is False
    assert hits and hits[0].ref_id == "conv-a"


def test_empty_result_is_graceful(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    chunkindex.run(ctx)
    hits, _ = search.search(ctx, "不存在的主题词汇组合")
    assert hits == []


def test_ask_cli_lists_sources(tmp_path: Path) -> None:
    ctx = indexed_ctx(tmp_path)
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        f"""
host = "mac"
data_repo_path = "{ctx.vault_dir.as_posix()}"
local_state_dir = "{ctx.state_dir.as_posix()}"

[v2]
embedding_model = "stub-embed"
embedding_dimensions = 8
""",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["ask", "转债溢价率的结论", "--no-llm", "--config", str(config_path)])
    assert result.exit_code == 0, result.output
    assert "conv-bond" in result.output
    assert "来源:" in result.output


def test_ask_cli_empty_message(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    chunkindex.run(ctx)
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        f"""
host = "mac"
data_repo_path = "{ctx.vault_dir.as_posix()}"
local_state_dir = "{ctx.state_dir.as_posix()}"

[v2]
embedding_model = "stub-embed"
embedding_dimensions = 8
""",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["ask", "毫无命中的查询", "--no-llm", "--config", str(config_path)])
    assert result.exit_code == 0
    assert "未找到相关内容" in result.output
