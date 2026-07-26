"""Structural signal filter: default-drop.

A conversation only passes when it carries a durable-knowledge signal the
structure itself can prove: the user corrected the assistant, a debugging arc
closed, real effort was spent, or the same ask recurred across sessions.
Everything else stops at the archive — which keeps this stage lossless.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from ai_kb.context import Context
from ai_kb.models import CleanConversation, Message, Role, StageResult, model_from_json_file

MIN_MESSAGES = 2
MIN_CHARS = 200
CORRECTION_PREFIXES = (
    "不对",
    "不是",
    "不行",
    "别",
    "错了",
    "不要",
    "你应该",
    "应该是",
    "no,",
    "no.",
    "wrong",
    "incorrect",
    "don't",
    "stop",
    "其实不",
)
ERROR_PATTERN = re.compile(
    r"(traceback|exception|error[:\s]|failed|failure|报错|错误[::]|失败)", re.IGNORECASE
)
HIGH_EFFORT_MESSAGES = 12
HIGH_EFFORT_USER_TURNS = 3
HIGH_EFFORT_TOOL_CALLS = 10
DEBUG_MIN_MESSAGES = 8
DEBUG_MIN_ERRORS = 2
DEBUG_QUIET_TAIL = 3


@dataclass(frozen=True)
class SignalDecision:
    keep: bool
    reasons: list[str]


def run(ctx: Context) -> StageResult:
    kept = 0
    dropped = 0
    for row in ctx.db.conversations_needing_filter():
        conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
        hashes = user_msg_hashes(conv)
        repeat_hits = ctx.db.repeat_conv_count(conv.id, hashes)
        decision = evaluate(conv, repeat_hits=repeat_hits)
        if not decision.keep:
            reviewed = llm_review(ctx, conv)
            if reviewed is not None:
                decision = reviewed
        ctx.db.add_msg_hashes(conv.id, hashes)
        reason = ";".join(decision.reasons)
        ctx.db.mark_filtered(conv.id, decision.keep, reason)
        ctx.db.record_signal(conv.id, decision.keep, reason)
        if decision.keep:
            kept += 1
        else:
            dropped += 1
    return StageResult(stage="signal", counts={"kept": kept, "dropped": dropped})


def evaluate(conv: CleanConversation, repeat_hits: int = 0) -> SignalDecision:
    total_chars = sum(len(m.text) for m in conv.messages)
    if conv.message_count < MIN_MESSAGES or total_chars < MIN_CHARS:
        return SignalDecision(False, ["too-small"])
    reasons: list[str] = []
    if has_correction(conv.messages):
        reasons.append("user-correction")
    if has_debug_closure(conv.messages):
        reasons.append("debug-closure")
    if is_high_effort(conv.messages):
        reasons.append("high-effort")
    if repeat_hits > 0:
        reasons.append(f"cross-session-repeat:{repeat_hits}")
    if reasons:
        return SignalDecision(True, reasons)
    return SignalDecision(False, ["no-durable-signal"])


def has_correction(messages: list[Message]) -> bool:
    for prev, cur in zip(messages, messages[1:], strict=False):
        if prev.role is not Role.assistant or cur.role is not Role.user:
            continue
        text = cur.text.strip().casefold()
        if len(prev.text) > 300 and 0 < len(text) <= 120:
            if any(text.startswith(prefix.casefold()) for prefix in CORRECTION_PREFIXES):
                return True
    return False


def has_debug_closure(messages: list[Message]) -> bool:
    if len(messages) < DEBUG_MIN_MESSAGES:
        return False
    head = messages[:-DEBUG_QUIET_TAIL]
    tail = messages[-DEBUG_QUIET_TAIL:]
    errors_early = sum(1 for m in head if ERROR_PATTERN.search(m.text))
    errors_late = sum(1 for m in tail if ERROR_PATTERN.search(m.text))
    return errors_early >= DEBUG_MIN_ERRORS and errors_late == 0


def is_high_effort(messages: list[Message]) -> bool:
    user_turns = sum(1 for m in messages if m.role is Role.user)
    tool_calls = sum(1 for m in messages if m.role is Role.tool)
    if len(messages) >= HIGH_EFFORT_MESSAGES and user_turns >= HIGH_EFFORT_USER_TURNS:
        return True
    return tool_calls >= HIGH_EFFORT_TOOL_CALLS


def llm_review(ctx: Context, conv: CleanConversation) -> SignalDecision | None:
    """Optional cheap-LLM second opinion for borderline drops. Never raises."""
    if not (ctx.config.v2.signal_llm_review and ctx.config.llm.enabled):
        return None
    if conv.message_count < 6:
        return None
    from ai_kb.llm.client import call_structured
    from ai_kb.models import FilterDecision

    body = "\n\n".join(f"{m.role.value}: {m.text[:500]}" for m in conv.messages[:40])
    prompt = (
        "判断这段 AI 对话是否包含值得长期沉淀的知识(决策、踩坑、可复用结论)。"
        "宁漏勿滥:平庸的执行型对话应返回 keep=false。"
        '只输出 JSON:{"keep": bool, "reason": "...", "rough_topics": []}\n\n'
        f"[对话]\n{body}"
    )
    try:
        decision = call_structured(
            ctx.config.llm.filter_model,
            prompt,
            FilterDecision,
            ctx.config.llm.temperature,
            ctx.config.llm.max_retries,
            api_key=ctx.config.llm.api_key,
            api_base=ctx.config.llm.api_base,
            timeout_seconds=ctx.config.llm.timeout_seconds,
        )
    except Exception:
        return None
    if decision.keep:
        return SignalDecision(True, [f"llm-review:{decision.reason[:60]}"])
    return None


def user_msg_hashes(conv: CleanConversation, limit: int = 8) -> list[str]:
    hashes: list[str] = []
    for message in conv.messages:
        if message.role is not Role.user:
            continue
        normalized = re.sub(r"\s+", " ", message.text.strip().casefold())
        if len(normalized) < 10:
            continue
        hashes.append(hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12])
        if len(hashes) >= limit:
            break
    return hashes
