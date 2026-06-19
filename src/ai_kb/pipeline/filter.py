"""Rule-first conversation filtering."""

from __future__ import annotations

from pathlib import Path

from ai_kb.context import Context
from ai_kb.models import CleanConversation, StageResult, model_from_json_file

KEYWORDS = {
    "decision",
    "tradeoff",
    "debug",
    "bug",
    "fix",
    "design",
    "architecture",
    "选型",
    "决策",
    "排查",
    "调试",
    "架构",
    "实现",
    "代码",
}


def run(ctx: Context) -> StageResult:
    kept = 0
    dropped = 0
    for row in ctx.db.conversations_needing_filter():
        conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
        keep, reason = rule_filter(conv)
        ctx.db.mark_filtered(conv.id, keep, reason)
        if keep:
            kept += 1
        else:
            dropped += 1
    return StageResult(stage="filter", counts={"kept": kept, "dropped": dropped})


def rule_filter(conv: CleanConversation) -> tuple[bool, str]:
    if conv.message_count < 2:
        return False, "message_count < 2"
    body = "\n".join(message.text for message in conv.messages)
    if len(body) < 240:
        return False, "conversation too short"
    lowered = body.lower()
    if any(keyword.lower() in lowered for keyword in KEYWORDS):
        return True, "matched durable-knowledge keyword"
    if conv.message_count >= 6 or len(body) >= 2400:
        return True, "long enough for possible distillation"
    return False, "no durable-knowledge signal"
