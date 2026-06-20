"""LLM distillation stage."""

from __future__ import annotations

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
        for row in rows:
            conv_id = str(row["conv_id"])
            seen.add(conv_id)
            processed += 1
            conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
            prompt = render_prompt(conv)
            try:
                payloads = call_structured(
                    ctx.config.llm.distill_model,
                    prompt,
                    NotePayloads,
                    ctx.config.llm.temperature,
                    ctx.config.llm.max_retries,
                    api_key=ctx.config.llm.api_key,
                    api_base=ctx.config.llm.api_base,
                    timeout_seconds=ctx.config.llm.timeout_seconds,
                    progress=stderr_progress(
                        f"distill {conv.id}", ctx.state_dir / "llm-progress.log"
                    ),
                ).root
            except Exception as exc:
                failed += 1
                message = f"{conv.id}: {exc}"
                errors.append(message)
                ctx.logger.warning("distill_failed", conv_id=conv.id, error=str(exc))
                continue
            try:
                for payload in payloads:
                    source_session = f"[[{Path(str(row['archive_md_path'])).stem}]]"
                    note = note_from_payload(payload, source_session=source_session, host=conv.host)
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
                ctx.db.mark_distilled(conv.id)
            except Exception as exc:
                failed += 1
                message = f"{conv.id}: note write failed: {exc}"
                errors.append(message)
                ctx.logger.warning("distill_write_failed", conv_id=conv.id, error=str(exc))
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
    template = Path(__file__).parents[1] / "llm" / "prompts" / "distill.txt"
    conversation = "\n\n".join(f"{m.role.value}: {m.text}" for m in conv.messages)
    return (
        template.read_text(encoding="utf-8")
        .replace("{{project_hint}}", conv.project_hint or "")
        .replace("{{cleaned_conversation}}", conversation)
    )


def ensure_llm_enabled(ctx: Context) -> None:
    if not ctx.config.llm.enabled:
        raise LLMDisabledError("LLM is disabled in config")
