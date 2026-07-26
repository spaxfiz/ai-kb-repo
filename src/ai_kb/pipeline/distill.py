"""LLM distillation stage."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import RootModel

from ai_kb.context import Context
from ai_kb.llm.client import LLMDisabledError, call_structured, stderr_progress
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.notes.writer import note_from_payload, word_count, write_note
from ai_kb.pipeline.batching import DEFAULT_DISTILL_TARGET_BYTES, pick_batch


class NotePayloads(RootModel[list[dict[str, Any]]]):
    pass


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="distill", counts={"skipped": 0}, message="LLM disabled")

    written = 0
    failed = 0
    processed = 0
    batches = 0
    seen: set[str] = set()
    errors: list[str] = []
    while True:
        pending = [
            row for row in ctx.db.conversations_needing_distill() if str(row["conv_id"]) not in seen
        ]
        if not pending:
            break
        rows, _batch_stats = pick_batch(
            pending,
            lambda row: row["redacted_path"],
            target_bytes=DEFAULT_DISTILL_TARGET_BYTES,
            max_items=ctx.config.llm.max_items_per_run,
        )
        if not rows:
            break
        batches += 1
        convs = [model_from_json_file(CleanConversation, Path(str(row["redacted_path"]))) for row in rows]
        seen.update(conv.id for conv in convs)
        processed += len(convs)
        batch_label = batch_progress_label(convs)
        try:
            payloads = call_structured(
                ctx.config.llm.distill_model,
                render_batch_prompt(convs),
                NotePayloads,
                ctx.config.llm.temperature,
                ctx.config.llm.max_retries,
                thinking_effort=ctx.config.llm.thinking_effort,
                api_key=ctx.config.llm.api_key,
                api_base=ctx.config.llm.api_base,
                timeout_seconds=ctx.config.llm.timeout_seconds,
                progress=stderr_progress(
                    f"distill {batch_label}", ctx.state_dir / "llm-progress.log"
                ),
            ).root
        except Exception as exc:
            failed += len(convs)
            message = f"{batch_label}: {exc}"
            errors.append(message)
            ctx.logger.warning("distill_failed", conv_id=batch_label, error=str(exc))
            continue
        try:
            source_sessions = source_sessions_for_rows(rows)
            for payload in payloads:
                note = note_from_payload(payload, source_sessions=source_sessions, host=convs[0].host)
                target = write_note(ctx.vault_dir, note)
                ctx.db.register_note(
                    note.slug,
                    str(target),
                    note.frontmatter.project,
                    note.frontmatter.content_type,
                    note.frontmatter.confidence,
                    word_count(note.body_markdown),
                    note.frontmatter.created,
                )
                written += 1
            for conv in convs:
                ctx.db.mark_distilled(conv.id)
        except Exception as exc:
            failed += len(convs)
            message = f"{batch_label}: note write failed: {exc}"
            errors.append(message)
            ctx.logger.warning("distill_write_failed", conv_id=batch_label, error=str(exc))
            continue
    remaining = len(ctx.db.conversations_needing_distill())
    counts = {
        "written": written,
        "failed": failed,
        "processed": processed,
        "remaining": remaining,
        "batches": batches,
    }
    message = "; ".join(errors[:2])
    return StageResult(stage="distill", ok=failed == 0, counts=counts, message=message)


def render_prompt(conv: CleanConversation) -> str:
    return render_batch_prompt([conv])


def render_batch_prompt(convs: Sequence[CleanConversation]) -> str:
    template = Path(__file__).parents[1] / "llm" / "prompts" / "distill.txt"
    return (
        template.read_text(encoding="utf-8")
        .replace("{{project_hint}}", render_project_hints(convs))
        .replace("{{cleaned_conversation}}", render_conversations(convs))
    )


def render_project_hints(convs: Sequence[CleanConversation]) -> str:
    hints: list[str] = []
    for conv in convs:
        hint = (conv.project_hint or "").strip()
        if hint and hint not in hints:
            hints.append(hint)
    return "\n".join(f"- {hint}" for hint in hints)


def render_conversations(convs: Sequence[CleanConversation]) -> str:
    total = len(convs)
    blocks: list[str] = []
    for index, conv in enumerate(convs, 1):
        conversation = "\n\n".join(f"{m.role.value}: {m.text}" for m in conv.messages)
        if total == 1:
            blocks.append(conversation)
            continue
        header = [
            f"### 会话 {index}",
            f"id: {conv.id}",
            f"source: {conv.source.value}",
        ]
        if conv.project_hint:
            header.append(f"project_hint: {conv.project_hint}")
        blocks.append("\n".join([*header, "", conversation]))
    return "\n\n".join(blocks)


def source_sessions_for_rows(rows: Sequence[Any]) -> list[str]:
    sessions: list[str] = []
    for row in rows:
        archive_path = row["archive_md_path"]
        if archive_path:
            session = f"[[{Path(str(archive_path)).stem}]]"
            if session not in sessions:
                sessions.append(session)
    return sessions


def batch_progress_label(convs: Sequence[CleanConversation]) -> str:
    if len(convs) == 1:
        return convs[0].id
    return f"{len(convs)} conversations: {convs[0].id}"


def ensure_llm_enabled(ctx: Context) -> None:
    if not ctx.config.llm.enabled:
        raise LLMDisabledError("LLM is disabled in config")
