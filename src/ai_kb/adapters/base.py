"""Adapter base classes and shared loose parsing helpers."""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_kb.config import FileSourceConfig, expand_path
from ai_kb.models import RawConversation, Source


class SourceAdapter(ABC):
    source: Source

    def __init__(self, config: FileSourceConfig, host: str) -> None:
        self.config = config
        self.host = host

    def discover(self, since: float | None) -> Iterator[Path]:
        if not self.config.enabled:
            return
        for root_raw in self.config.paths:
            root = expand_path(root_raw)
            if not root.exists():
                continue
            for pattern in expand_brace_glob(self.config.glob):
                for path in root.glob(pattern):
                    if not path.is_file():
                        continue
                    if since is not None and path.stat().st_mtime <= since:
                        continue
                    yield path

    @abstractmethod
    def parse(self, path: Path) -> Iterator[RawConversation]:
        """Parse a file into one or more raw conversations."""

    def fingerprint(self, path: Path) -> str:
        stat = path.stat()
        payload = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class JsonConversationAdapter(SourceAdapter):
    """Loose parser for json/jsonl files used by several local AI tools."""

    source: Source

    def parse(self, path: Path) -> Iterator[RawConversation]:
        records = load_records(path)
        if not records:
            return
        session_id = infer_session_id(records, path, self.source)
        started_at = first_datetime(records)
        ended_at = last_datetime(records)
        model = first_value(records, ["model", "modelName", "model_name"])
        project_hint = infer_project_hint(records, path)
        yield RawConversation(
            id=session_id,
            source=self.source,
            host=self.host,
            model=model,
            started_at=started_at,
            ended_at=ended_at,
            project_hint=project_hint,
            raw_messages=records,
            source_path=str(path),
        )


def expand_brace_glob(pattern: str) -> list[str]:
    if "{" not in pattern or "}" not in pattern:
        return [pattern]
    before, rest = pattern.split("{", 1)
    body, after = rest.split("}", 1)
    return [f"{before}{part}{after}" for part in body.split(",")]


def load_records(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        records: list[dict[str, Any]] = []
        malformed: list[tuple[int, str]] = []
        for line_no, line in enumerate(
            path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1
        ):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                malformed.append((line_no, exc.msg))
                continue
            if isinstance(value, dict):
                records.append(value)
            else:
                records.append({"value": value})
        if malformed and not records:
            sample = ", ".join(f"line {line}: {msg}" for line, msg in malformed[:3])
            raise ValueError(
                f"No valid JSONL records in {path.name}; "
                f"skipped {len(malformed)} malformed line(s): {sample}"
            )
        return records

    value = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    if isinstance(value, list):
        return [item if isinstance(item, dict) else {"value": item} for item in value]
    if isinstance(value, dict):
        for key in ("messages", "items", "events"):
            nested = value.get(key)
            if isinstance(nested, list):
                return [item if isinstance(item, dict) else {"value": item} for item in nested]
        return [value]
    return [{"value": value}]


def infer_session_id(records: list[dict[str, Any]], path: Path, source: Source) -> str:
    for record in records:
        value = first_value(
            [record],
            ["sessionId", "session_id", "conversation_id", "conversationId", "id", "uuid"],
        )
        if value:
            return stable_id(source.value, str(value))
    started = first_datetime(records)
    seed = f"{path.resolve()}|{started.isoformat() if started else path.stem}"
    return stable_id(source.value, seed)


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8", errors="ignore")).hexdigest()[:12]
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in value)
    safe = safe.strip("-_")[:48] or digest
    return f"{prefix}-{safe}-{digest}"


def infer_project_hint(records: list[dict[str, Any]], path: Path) -> str | None:
    value = first_value(
        records,
        ["cwd", "workspace", "workspacePath", "project", "projectPath", "repo", "repository"],
    )
    if value:
        return str(value)
    parent = path.parent.name
    return parent if parent else None


def first_value(records: list[dict[str, Any]], keys: list[str]) -> str | None:
    for record in records:
        found = find_key(record, keys)
        if found is not None:
            return str(found)
    return None


def find_key(value: Any, keys: list[str]) -> Any:
    if isinstance(value, dict):
        for key in keys:
            if key in value and value[key] not in (None, ""):
                return value[key]
        for child in value.values():
            found = find_key(child, keys)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = find_key(item, keys)
            if found is not None:
                return found
    return None


def first_datetime(records: list[dict[str, Any]]) -> datetime | None:
    values = [dt for record in records if (dt := extract_datetime(record)) is not None]
    return min(values) if values else None


def last_datetime(records: list[dict[str, Any]]) -> datetime | None:
    values = [dt for record in records if (dt := extract_datetime(record)) is not None]
    return max(values) if values else None


def extract_datetime(value: Any) -> datetime | None:
    raw = find_key(value, ["timestamp", "created_at", "createdAt", "time", "ts", "date"])
    if raw is None:
        return None
    if isinstance(raw, int | float):
        timestamp = float(raw) / 1000 if raw > 10_000_000_000 else float(raw)
        return datetime.fromtimestamp(timestamp, UTC)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None
