from __future__ import annotations

from pathlib import Path
from typing import Any

import frontmatter

from ai_kb.config import AppConfig
from ai_kb.context import Context, make_context
from ai_kb.models import CleanConversation, Message, Role, Source, model_to_json_file
from ai_kb.pipeline import distill


def test_distill_batches_pending_conversations_before_llm(
    tmp_path: Path, monkeypatch: Any
) -> None:
    cfg = AppConfig(
        host="macos",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
    )
    cfg.llm.enabled = True
    cfg.llm.api_key = "sk-test"
    cfg.llm.distill_model = "mock"
    cfg.llm.max_items_per_run = 2
    ctx = make_context(cfg)
    calls: list[str] = []

    try:
        _stage_distill_conversation(ctx, "conv-1", "first body", "/Users/me/ai-kb-repo")
        _stage_distill_conversation(ctx, "conv-2", "second body", "/Users/me/ai-kb-repo")

        def fake_call_structured(*args: Any, **kwargs: Any) -> distill.NotePayloads:
            calls.append(str(args[1]))
            return distill.NotePayloads.model_validate(
                [
                    {
                        "title": "Batch evidence",
                        "frontmatter": {
                            "project": "AI-KB项目",
                            "content-type": "evidence",
                            "topic-key": "LLM蒸馏",
                            "claim-type": "implementation",
                            "confidence": "high",
                        },
                        "body_markdown": "## 背景\n\n两个会话合并蒸馏。",
                    }
                ]
            )

        monkeypatch.setattr(distill, "call_structured", fake_call_structured)

        result = distill.run(ctx)

        notes = list((cfg.data_repo_path / "notes" / "projects" / "AI-KB项目").glob("*.md"))
        post = frontmatter.loads(notes[0].read_text(encoding="utf-8"))

        assert result.counts["processed"] == 2
        assert result.counts["batches"] == 1
        assert result.counts["remaining"] == 0
        assert len(calls) == 1
        assert "### 会话 1" in calls[0]
        assert "### 会话 2" in calls[0]
        assert post["source-sessions"] == ["[[conv-1]]", "[[conv-2]]"]
        assert ctx.db.conversations_needing_distill() == []
    finally:
        ctx.db.close()


def _stage_distill_conversation(ctx: Context, conv_id: str, body: str, project_hint: str) -> None:
    redacted_path = ctx.state_dir / "redacted" / f"{conv_id}.json"
    archive_md_path = ctx.vault_dir / "archive" / f"{conv_id}.md"
    archive_json_path = ctx.vault_dir / "archive" / f"{conv_id}.json"
    archive_md_path.parent.mkdir(parents=True, exist_ok=True)
    archive_md_path.write_text("", encoding="utf-8")
    archive_json_path.write_text("{}", encoding="utf-8")
    model_to_json_file(
        CleanConversation(
            id=conv_id,
            source=Source.codex,
            host="macos",
            project_hint=project_hint,
            messages=[
                Message(role=Role.user, text=f"请记录实现细节：{body}"),
                Message(role=Role.assistant, text=f"实现完成：{body}"),
            ],
            content_hash=conv_id,
            message_count=2,
        ),
        redacted_path,
    )
    ctx.db.upsert_conversation(
        conv_id,
        Source.codex.value,
        "macos",
        redacted_path=str(redacted_path),
        content_hash=conv_id,
    )
    ctx.db.mark_archived(conv_id, str(archive_md_path), str(archive_json_path))
    ctx.db.mark_filtered(conv_id, True, "test")
