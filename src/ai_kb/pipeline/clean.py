"""Normalize raw conversations and remove thinking/system noise."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_kb.adapters import ADAPTERS, WebExportAdapter
from ai_kb.context import Context
from ai_kb.models import CleanConversation, Message, RawConversation, Role, Source, StageResult

THINKING_TYPES = {"thinking", "redacted_thinking", "reasoning", "chain_of_thought"}
SYSTEM_TYPES = {"system", "heartbeat", "ping"}


def run(ctx: Context) -> StageResult:
    cleaned = 0
    failed = 0
    for row in ctx.db.pending_staging_files():
        source_name = str(row["source"])
        staged_path = Path(str(row["staged_path"]))
        original_path = str(row["path"])
        try:
            adapter = adapter_for_source(ctx, source_name)
            for raw in adapter.parse(staged_path):
                clean_conv = clean_conversation(raw)
                clean_path = ctx.state_dir / "staging" / "clean" / f"{clean_conv.id}.json"
                clean_path.parent.mkdir(parents=True, exist_ok=True)
                clean_path.write_text(
                    clean_conv.model_dump_json(indent=2, by_alias=True), encoding="utf-8"
                )
                ctx.db.upsert_conversation(
                    clean_conv.id,
                    clean_conv.source.value,
                    clean_conv.host,
                    cleaned_path=str(clean_path),
                    content_hash=clean_conv.content_hash,
                )
                cleaned += 1
            ctx.db.mark_staging_cleaned(source_name, original_path)
        except Exception as exc:  # pragma: no cover - defensive logging path
            failed += 1
            ctx.db.mark_staging_error(source_name, original_path, str(exc))
    return StageResult(stage="clean", counts={"cleaned": cleaned, "failed": failed})


def adapter_for_source(ctx: Context, source_name: str):
    if source_name == "web-export":
        return WebExportAdapter(ctx.config.sources.web_export, ctx.config.host)
    source = Source(source_name)
    source_config = ctx.config.source_config(source)
    if source_config is None:
        raise ValueError(f"Unsupported source: {source_name}")
    return ADAPTERS[source](source_config, ctx.config.host)


def clean_conversation(raw: RawConversation) -> CleanConversation:
    messages = [msg for item in raw.raw_messages if (msg := normalize_message(item)) is not None]
    content_hash = hash_messages(messages)
    token_estimate = sum(max(1, len(message.text) // 4) for message in messages)
    return CleanConversation(
        id=raw.id,
        source=raw.source,
        host=raw.host,
        model=raw.model,
        started_at=raw.started_at,
        ended_at=raw.ended_at,
        project_hint=raw.project_hint,
        messages=messages,
        content_hash=content_hash,
        redacted=False,
        message_count=len(messages),
        token_estimate=token_estimate,
    )


def normalize_message(record: dict[str, Any]) -> Message | None:
    if is_system_noise(record):
        return None
    role = normalize_role(extract_role(record))
    text, tool_name = extract_text(record)
    text = text.strip()
    if not text:
        return None
    return Message(role=role, text=text, ts=extract_ts(record), tool_name=tool_name)


def is_system_noise(record: dict[str, Any]) -> bool:
    type_value = str(record.get("type") or record.get("event") or "").lower()
    if type_value in THINKING_TYPES or type_value in SYSTEM_TYPES:
        return True
    content = record.get("content")
    if isinstance(content, list):
        visible = [block for block in content if not is_thinking_block(block)]
        return not visible
    return False


def extract_role(record: dict[str, Any]) -> str:
    for key in ("role", "sender", "author", "type"):
        value = record.get(key)
        if isinstance(value, str) and value:
            return value
    author = record.get("author")
    if isinstance(author, dict):
        role = author.get("role") or author.get("name")
        if isinstance(role, str):
            return role
    return "assistant"


def normalize_role(value: str) -> Role:
    low = value.lower()
    if low in {"human", "user"}:
        return Role.user
    if low in {"tool", "function", "tool_result", "tool_use"}:
        return Role.tool
    return Role.assistant


def extract_text(record: dict[str, Any]) -> tuple[str, str | None]:
    tool_name = None
    for key in ("tool_name", "name", "function_name"):
        if isinstance(record.get(key), str):
            tool_name = str(record[key])
            break

    content = record.get("content")
    if isinstance(content, list):
        parts = []
        for block in content:
            if is_thinking_block(block):
                continue
            block_text, block_tool = text_from_block(block)
            if block_tool and tool_name is None:
                tool_name = block_tool
            if block_text:
                parts.append(block_text)
        return "\n\n".join(parts), tool_name
    if isinstance(content, dict):
        if is_thinking_block(content):
            return "", tool_name
        return text_from_block(content)
    if isinstance(content, str):
        return content, tool_name

    for key in ("text", "message", "body", "prompt", "response"):
        value = record.get(key)
        if isinstance(value, str):
            return value, tool_name
    return json.dumps(record, ensure_ascii=False, sort_keys=True), tool_name


def is_thinking_block(block: Any) -> bool:
    if not isinstance(block, dict):
        return False
    type_value = str(block.get("type") or block.get("kind") or "").lower()
    return type_value in THINKING_TYPES


def text_from_block(block: Any) -> tuple[str, str | None]:
    if isinstance(block, str):
        return block, None
    if not isinstance(block, dict):
        return str(block), None
    tool_name = None
    type_value = str(block.get("type") or "").lower()
    if type_value in {"tool_use", "tool_result"}:
        tool_name = str(block.get("name") or block.get("tool_name") or "tool")
    for key in ("text", "content", "input", "result", "summary"):
        value = block.get(key)
        if isinstance(value, str):
            return truncate_tool_payload(value), tool_name
        if isinstance(value, dict | list):
            payload = json.dumps(value, ensure_ascii=False, sort_keys=True)
            return truncate_tool_payload(payload), tool_name
    return "", tool_name


def truncate_tool_payload(text: str, limit: int = 12_000) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit // 2]
    tail = text[-limit // 2 :]
    return f"{head}\n\n[...payload truncated...]\n\n{tail}"


def extract_ts(record: dict[str, Any]) -> datetime | None:
    for key in ("timestamp", "created_at", "createdAt", "time", "ts"):
        value = record.get(key)
        if value is None:
            continue
        if isinstance(value, int | float):
            timestamp = float(value) / 1000 if value > 10_000_000_000 else float(value)
            return datetime.fromtimestamp(timestamp)
        if isinstance(value, str):
            try:
                text = value[:-1] + "+00:00" if value.endswith("Z") else value
                return datetime.fromisoformat(text)
            except ValueError:
                continue
    return None


def hash_messages(messages: list[Message]) -> str:
    normalized = "\n".join(f"{m.role.value}:{' '.join(m.text.split())}" for m in messages)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
