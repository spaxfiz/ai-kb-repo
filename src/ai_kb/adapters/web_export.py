"""Parsers for manually dropped web conversation exports."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_kb.config import WebExportConfig, expand_path
from ai_kb.models import RawConversation, Source


class WebExportAdapter:
    def __init__(self, config: WebExportConfig, host: str) -> None:
        self.config = config
        self.host = host

    def discover(self, since: float | None) -> Iterator[Path]:
        if not self.config.enabled:
            return
        inbox = expand_path(self.config.inbox)
        if not inbox.exists():
            return
        for path in inbox.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".json", ".zip"}:
                continue
            if since is not None and path.stat().st_mtime <= since:
                continue
            yield path

    def fingerprint(self, path: Path) -> str:
        stat = path.stat()
        payload = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def parse(self, path: Path) -> Iterator[RawConversation]:
        for name, payload in self._payloads(path):
            source = Source.web_claude if "claude" in name.lower() else Source.web_chatgpt
            for conv in normalize_export_payload(payload):
                conv_id = str(conv.get("id") or conv.get("uuid") or conv.get("title") or name)
                messages = conv.get("messages")
                if not isinstance(messages, list):
                    continue
                title = conv.get("title")
                yield RawConversation(
                    id=f"{source.value}-{hashlib.sha1(conv_id.encode()).hexdigest()[:12]}",
                    source=source,
                    host=self.host,
                    model=None,
                    started_at=export_datetime(conv.get("created_at") or conv.get("create_time")),
                    ended_at=export_datetime(conv.get("updated_at") or conv.get("update_time")),
                    project_hint=str(title) if title else None,
                    raw_messages=messages,
                    source_path=f"{path}::{name}",
                )

    def _payloads(self, path: Path) -> Iterator[tuple[str, Any]]:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if not info.filename.lower().endswith(".json"):
                        continue
                    with archive.open(info) as handle:
                        decoded = handle.read().decode("utf-8", errors="replace")
                        yield (
                            info.filename,
                            json.loads(decoded),
                        )
            return
        yield path.name, json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))


def normalize_export_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [normalize_conversation(item) for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("conversations", "chats"):
            value = payload.get(key)
            if isinstance(value, list):
                return [normalize_conversation(item) for item in value if isinstance(item, dict)]
        return [normalize_conversation(payload)]
    return []


def normalize_conversation(conv: dict[str, Any]) -> dict[str, Any]:
    if isinstance(conv.get("mapping"), dict):
        messages = []
        for node in conv["mapping"].values():
            message = node.get("message") if isinstance(node, dict) else None
            if isinstance(message, dict):
                messages.append(message)
        return {**conv, "messages": messages}
    return conv


def export_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(float(value), UTC)
    if isinstance(value, str):
        try:
            text = value[:-1] + "+00:00" if value.endswith("Z") else value
            return datetime.fromisoformat(text)
        except ValueError:
            return None
    return None
