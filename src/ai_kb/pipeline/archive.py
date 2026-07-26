"""Write redacted conversations into the vault archive layer."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from ai_kb.context import Context
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.v2.layout import record_manifest


def run(ctx: Context) -> StageResult:
    archived = 0
    for row in ctx.db.conversations_needing_archive():
        conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
        md_path, json_path = archive_paths(ctx.vault_dir, conv)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(conv), encoding="utf-8")
        json_path.write_text(conv.model_dump_json(indent=2, by_alias=True), encoding="utf-8")
        ctx.db.mark_archived(conv.id, str(md_path), str(json_path))
        record_manifest(ctx.vault_dir, ctx.config.host, conv.id, md_path, json_path)
        archived += 1
    return StageResult(stage="archive", counts={"archived": archived})


def archive_paths(vault: Path, conv: CleanConversation) -> tuple[Path, Path]:
    started = conv.started_at or conv.ended_at or datetime.now()
    safe_id = slugify(conv.id)
    base = (
        vault
        / "archive"
        / conv.source.value
        / f"{started.year:04d}"
        / f"{started.month:02d}"
        / f"{started.date().isoformat()}__{safe_id}"
    )
    return base.with_suffix(".md"), base.with_suffix(".json")


def render_markdown(conv: CleanConversation) -> str:
    started = conv.started_at.isoformat() if conv.started_at else ""
    ended = conv.ended_at.isoformat() if conv.ended_at else ""
    lines = [
        "---",
        f"title: {conv.id}",
        f"source: {conv.source.value}",
        f"host: {conv.host}",
        f"started_at: {started}",
        f"ended_at: {ended}",
        f"message_count: {conv.message_count}",
        f"token_estimate: {conv.token_estimate}",
        f"redacted: {str(conv.redacted).lower()}",
        "---",
        "",
        f"# {conv.id}",
        "",
    ]
    if conv.project_hint:
        lines.extend([f"> Project hint: {conv.project_hint}", ""])
    for message in conv.messages:
        title = message.role.value
        if message.tool_name:
            title += f" / {message.tool_name}"
        ts = f" ({message.ts.isoformat()})" if message.ts else ""
        lines.extend([f"## {title}{ts}", "", message.text, ""])
    return "\n".join(lines).rstrip() + "\n"


def slugify(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return safe[:96] or "conversation"
