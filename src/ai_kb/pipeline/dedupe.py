"""Conversation dedupe stage."""

from __future__ import annotations

from ai_kb.context import Context
from ai_kb.models import StageResult


def run(ctx: Context) -> StageResult:
    unique = 0
    duplicates = 0
    for row in ctx.db.conversations_needing_dedupe():
        content_hash = str(row["content_hash"])
        conv_id = str(row["conv_id"])
        existing = ctx.db.first_by_hash(content_hash, conv_id)
        if existing is not None:
            ctx.db.mark_duplicate(conv_id, str(existing["conv_id"]))
            duplicates += 1
        else:
            unique += 1
    return StageResult(stage="dedupe", counts={"unique": unique, "duplicates": duplicates})
