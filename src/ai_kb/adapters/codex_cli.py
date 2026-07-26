"""Codex local trace adapters.

Codex CLI (codex_cli_rs) stores sessions as JSONL with a two-level envelope:

    {"timestamp": "...", "type": "response_item", "payload": {"type": "message", "role": "user", "content": [...]}}

The base JsonConversationAdapter passes raw records straight to clean.py, whose
payload() helper only unwraps a "message" key.  Because Codex uses "payload",
every record produces empty text → empty content_hash → all conversations
deduplicated against the first one.

This adapter pre-normalises Codex records into the flat {role, content, timestamp}
shape that clean.py already handles correctly.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ai_kb.adapters.base import (
    JsonConversationAdapter,
    first_datetime,
    first_value,
    infer_project_hint,
    infer_session_id,
    load_records,
)
from ai_kb.models import RawConversation, Source

# Roles we want to keep from Codex traces.  "developer" is a system/context
# role injected by the CLI runtime — not user conversation, so we skip it.
_KEEP_ROLES = {"user", "assistant"}


def _normalise_codex_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten Codex envelope records into the shape clean.py expects."""
    out: list[dict[str, Any]] = []
    for record in records:
        record_type = record.get("type")

        if record_type == "response_item":
            p = record.get("payload")
            if not isinstance(p, dict):
                continue
            if p.get("type") != "message":
                continue
            role = p.get("role", "")
            if role not in _KEEP_ROLES:
                continue
            out.append(
                {
                    "role": role,
                    "content": p.get("content", []),
                    "timestamp": record.get("timestamp"),
                }
            )

        elif record_type in ("session_meta", "turn_context"):
            # Keep metadata records so infer_session_id / infer_project_hint
            # can extract session id, cwd, model, etc.
            out.append(record)

    return out


class CodexCliAdapter(JsonConversationAdapter):
    source = Source.codex

    def parse(self, path: Path) -> Iterator[RawConversation]:
        raw_records = load_records(path)
        if not raw_records:
            return

        normalised = _normalise_codex_records(raw_records)

        # Use raw_records for metadata extraction (session id, timestamps, model)
        # but pass normalised messages as raw_messages so clean.py sees real text.
        session_id = infer_session_id(raw_records, path, self.source)
        started_at = first_datetime(raw_records)
        ended_at = first_datetime(list(reversed(raw_records)))
        model = first_value(raw_records, ["model", "modelName", "model_name"])
        project_hint = infer_project_hint(raw_records, path)

        yield RawConversation(
            id=session_id,
            source=self.source,
            host=self.host,
            model=model,
            started_at=started_at,
            ended_at=ended_at,
            project_hint=project_hint,
            raw_messages=normalised,
            source_path=str(path),
        )


class CodexDesktopAdapter(JsonConversationAdapter):
    source = Source.codex_desktop
