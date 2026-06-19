"""LLM distillation stage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import RootModel

from ai_kb.context import Context
from ai_kb.llm.client import LLMDisabledError, call_structured
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.notes.writer import note_from_payload, word_count, write_note


class NotePayloads(RootModel[list[dict[str, Any]]]):
    pass


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="distill", counts={"skipped": 0}, message="LLM disabled")

    written = 0
    for row in ctx.db.conversations_needing_distill():
        conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
        prompt = render_prompt(conv)
        payloads = call_structured(
            ctx.config.llm.distill_model,
            prompt,
            NotePayloads,
            ctx.config.llm.temperature,
            ctx.config.llm.max_retries,
        ).root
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
    return StageResult(stage="distill", counts={"written": written})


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
