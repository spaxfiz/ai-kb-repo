"""U8: rebuild — dangling abort, verdict preservation, generation archival."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ai_kb.models import CleanConversation, Message, Role, Source
from ai_kb.v2 import entries, layout, rebuild
from tests.test_v2_ingest import make_ctx


def add_source(ctx: Any, conv_id: str) -> None:
    conv = CleanConversation(
        id=conv_id,
        source=Source.claude_code,
        host="mac",
        messages=[Message(role=Role.user, text=f"{conv_id} 的源对话内容,包含结论细节。")],
        content_hash=f"hash-{conv_id}",
        message_count=1,
    )
    path = ctx.vault_dir / "archive" / "claude-code" / "2026" / "07" / f"{conv_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(conv.model_dump_json(by_alias=True), encoding="utf-8")
    layout.record_manifest(ctx.vault_dir, "mac", conv_id, path.with_suffix(".md"), path)


def stub_llm(monkeypatch: pytest.MonkeyPatch, titles: list[str]) -> None:
    from ai_kb.v2.ingest import IngestPayload

    def fake(*_args: Any, **_kwargs: Any) -> IngestPayload:
        return IngestPayload.model_validate(
            {
                "entries": [
                    {"domain": "投资", "kind": "decision", "title": t, "body": f"## 结论\n{t}"}
                    for t in titles
                ]
            }
        )

    import ai_kb.llm.client as llm_client

    monkeypatch.setattr(llm_client, "call_structured", fake)


def test_dangling_cites_abort_without_touching_vault(tmp_path: Path) -> None:
    """AE7: any unresolvable cite aborts loudly; nothing moves."""
    ctx = make_ctx(tmp_path)
    old = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "结论A", "正文", ["conv-ghost"]
    )
    result = rebuild.run(ctx, "投资")
    assert result.ok is False
    assert "conv-ghost" in result.message
    assert old.exists()  # untouched
    assert not list((layout.entries_dir(ctx.vault_dir, "投资")).glob(".rebuilt-*"))


def test_rebuild_archives_old_generation_and_writes_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AE4: regenerate purely from cited sources; old entries move to .rebuilt-*."""
    ctx = make_ctx(tmp_path)
    add_source(ctx, "conv-1")
    old = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "旧结论", "正文", ["conv-1"]
    )
    stub_llm(monkeypatch, ["重建后的新结论"])

    result = rebuild.run(ctx, "投资")

    assert result.ok, result.message
    assert result.counts["generated"] == 1
    assert result.counts["retired"] == 1
    assert not old.exists()
    retired = list(layout.entries_dir(ctx.vault_dir, "投资").glob(".rebuilt-*/*.md"))
    assert len(retired) == 1
    loaded, errors = entries.load_entries(ctx.vault_dir)
    assert errors == []
    assert [e.front.title for e in loaded] == ["重建后的新结论"]


def test_superseded_conclusion_cannot_resurrect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """User verdicts survive: a superseded title returned by the LLM is dropped."""
    ctx = make_ctx(tmp_path)
    add_source(ctx, "conv-1")
    loser = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "被否决的结论", "正文", ["conv-1"]
    )
    winner = entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "保留的结论", "正文", ["conv-1"],
        relation="contradicts", targets=[loser.stem],
    )
    entries.write_verdict(
        ctx.vault_dir, "mac", "supersede", keep=[winner.stem], supersede=[loser.stem]
    )
    stub_llm(monkeypatch, ["被否决的结论", "全新的结论"])

    result = rebuild.run(ctx, "投资")

    assert result.ok, result.message
    loaded, _ = entries.load_entries(ctx.vault_dir)
    titles = {e.front.title for e in loaded}
    assert "全新的结论" in titles
    assert "被否决的结论" not in titles


def test_pending_verdicts_invalidated_after_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = make_ctx(tmp_path)
    add_source(ctx, "conv-1")
    old = entries.write_entry(ctx.vault_dir, "mac", "投资", "decision", "X", "正文", ["conv-1"])
    entries.write_entry(
        ctx.vault_dir, "mac", "投资", "decision", "Y", "正文", ["conv-1"],
        relation="contradicts", targets=[old.stem],
    )
    stub_llm(monkeypatch, ["重建结论"])

    result = rebuild.run(ctx, "投资")
    assert result.ok, result.message

    loaded, _ = entries.load_entries(ctx.vault_dir)
    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    folded = entries.fold(loaded, verdicts)
    assert folded.queue == []


def test_rebuild_respects_run_lock(tmp_path: Path) -> None:
    from ai_kb.context import RunLock

    ctx = make_ctx(tmp_path)
    entries.write_entry(ctx.vault_dir, "mac", "投资", "fact", "t", "b", ["c1"])
    lock = RunLock(ctx.state_dir)
    assert lock.acquire()
    try:
        result = rebuild.run(ctx, "投资")
        assert result.ok is False
        assert "lock" in result.message
    finally:
        lock.release()
