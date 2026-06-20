"""High-confidence secret redaction."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from ai_kb.context import Context
from ai_kb.models import CleanConversation, Message, RedactionHit, StageResult, model_from_json_file

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OPENAI_KEY", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9\-]{20,}\b")),
    ("AWS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "GITHUB_PAT",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    ),
    ("SLACK_TOKEN", re.compile(r"\bxox[bpoa]-[A-Za-z0-9\-]{10,}\b")),
    ("GOOGLE_KEY", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")),
    (
        "PRIVATE_KEY",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    ),
    ("DB_URI", re.compile(r"\b(?:postgres|mysql|mongodb)(?:\+\w+)?://[^\s:@]+:[^\s:@]+@")),
]

CONTEXT_SECRET = re.compile(
    r"(?i)\b(?:token|api[_-]?key|secret|password|passwd|credential)\b\s*[:=]\s*([A-Za-z0-9_\-./+=]{24,})"
)


def run(ctx: Context) -> StageResult:
    redacted = 0
    hits = 0
    for row in ctx.db.conversations_needing_redaction():
        conv = model_from_json_file(CleanConversation, Path(str(row["cleaned_path"])))
        conv, conv_hits = redact_conversation(conv)
        target = ctx.state_dir / "staging" / "redacted" / f"{conv.id}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(conv.model_dump_json(indent=2, by_alias=True), encoding="utf-8")
        ctx.db.upsert_conversation(
            conv.id,
            conv.source.value,
            conv.host,
            redacted_path=str(target),
            content_hash=conv.content_hash,
        )
        for hit in conv_hits:
            ctx.db.add_redaction_hit(hit.kind, hit.placeholder, hit.value_hash, hit.location)
            append_redaction_map(ctx.state_dir / "redaction_map.jsonl", hit)
        redacted += 1
        hits += len(conv_hits)
    return StageResult(stage="redact", counts={"redacted": redacted, "hits": hits})


def redact_conversation(conv: CleanConversation) -> tuple[CleanConversation, list[RedactionHit]]:
    hits: list[RedactionHit] = []
    messages: list[Message] = []
    for index, message in enumerate(conv.messages):
        text, message_hits = redact_text(message.text, f"{conv.id}.messages[{index}]")
        hits.extend(message_hits)
        messages.append(message.model_copy(update={"text": text}))
    new_conv = conv.model_copy(update={"messages": messages, "redacted": True})
    return new_conv, hits


def redact_text(text: str, location: str) -> tuple[str, list[RedactionHit]]:
    hits: list[RedactionHit] = []

    def replace(kind: str, value: str) -> str:
        value_hash = hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()
        placeholder = f"<REDACTED:{kind}:#{value_hash[:8]}>"
        hits.append(
            RedactionHit(
                kind=kind,
                placeholder=placeholder,
                value_hash=value_hash,
                location=location,
                secret_value=value,
            )
        )
        return placeholder

    for kind, pattern in PATTERNS:

        def replace_match(match: re.Match[str], k: str = kind) -> str:
            return replace(k, match.group(0))

        text = pattern.sub(replace_match, text)

    def entropy_repl(match: re.Match[str]) -> str:
        value = match.group(1)
        if len(value) < 24 or shannon_entropy(value) < 3.5:
            return match.group(0)
        return match.group(0).replace(value, replace("HIGH_ENTROPY_SECRET", value))

    text = CONTEXT_SECRET.sub(entropy_repl, text)
    return text, hits


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = {char: value.count(char) for char in set(value)}
    return -sum((count / len(value)) * math.log2(count / len(value)) for count in counts.values())


def append_redaction_map(path: Path, hit: RedactionHit) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = hit.model_dump()
    # This file lives in local_state_dir and must never enter Git; it intentionally
    # keeps the reversible value for local audit.
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
