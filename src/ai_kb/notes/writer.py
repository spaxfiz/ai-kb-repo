"""Markdown note writer."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter

from ai_kb.models import Note, NoteFrontmatter
from ai_kb.taxonomy import (
    canonical_project,
)
from ai_kb.taxonomy import (
    word_count as _word_count,
)


def word_count(text: str) -> int:
    return _word_count(text)


def slugify(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff._-]+", "-", value).strip("-")
    safe = safe.strip(" .")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{i}" for i in range(1, 10))
    reserved.update(f"LPT{i}" for i in range(1, 10))
    if safe.upper() in reserved:
        safe = f"{safe}-note"
    return safe[:80].strip(" .") or "note"


def note_from_payload(
    payload: dict[str, Any],
    source_session: str | None = None,
    host: str | None = None,
    source_sessions: list[str] | None = None,
) -> Note:
    title = str(payload.get("title") or "Untitled")
    raw_fm = payload.get("frontmatter")
    fm_payload: dict[str, Any] = raw_fm if isinstance(raw_fm, dict) else {}
    project = fm_payload.get("project")
    fm_source_sessions = fm_payload.get("source-sessions")
    if isinstance(fm_source_sessions, list):
        sessions = [str(item) for item in fm_source_sessions]
    elif fm_source_sessions:
        sessions = [str(fm_source_sessions)]
    elif source_sessions is not None:
        sessions = source_sessions
    elif source_session:
        sessions = [source_session]
    else:
        sessions = []
    front = NoteFrontmatter.model_validate(
        {
            "title": title,
            "created": fm_payload.get("created") or date.today().isoformat(),
            "host": fm_payload.get("host") or host,
            "tags": fm_payload.get("tags") or [],
            "content-type": fm_payload.get("content-type") or "concept",
            "confidence": fm_payload.get("confidence") or "medium",
            **fm_payload,
            "source-sessions": sessions,
            "project": canonical_project(str(project)) if project else None,
        }
    )
    return Note(
        frontmatter=front,
        body_markdown=str(payload.get("body_markdown") or ""),
        slug=slugify(title),
    )


def write_note(vault: Path, note: Note) -> Path:
    project = canonical_project(note.frontmatter.project)
    if project == "未归类":
        rel_dir = Path("notes") / "_inbox"
    else:
        rel_dir = Path("notes") / "projects" / slugify(project)
    target = vault / rel_dir / f"{note.slug}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    front = note.frontmatter.model_dump(by_alias=True)
    front["project"] = project if project != "未归类" else None
    post = frontmatter.Post(note.body_markdown, **front)
    target.write_text(frontmatter.dumps(post), encoding="utf-8")
    return target
