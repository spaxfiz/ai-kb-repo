"""Markdown note writer."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter

from ai_kb.models import Note, NoteFrontmatter


def slugify(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff._-]+", "-", value).strip("-")
    return safe[:80] or "note"


def note_from_payload(payload: dict[str, Any], source_session: str, host: str | None) -> Note:
    title = str(payload.get("title") or "Untitled")
    fm_payload = payload.get("frontmatter") if isinstance(payload.get("frontmatter"), dict) else {}
    front = NoteFrontmatter.model_validate(
        {
            "title": title,
            "created": fm_payload.get("created") or date.today().isoformat(),
            "source-sessions": fm_payload.get("source-sessions") or [source_session],
            "host": fm_payload.get("host") or host,
            "tags": fm_payload.get("tags") or [],
            "content-type": fm_payload.get("content-type") or "concept",
            "confidence": fm_payload.get("confidence") or "medium",
            **fm_payload,
        }
    )
    return Note(
        frontmatter=front,
        body_markdown=str(payload.get("body_markdown") or ""),
        slug=slugify(title),
    )


def write_note(vault: Path, note: Note) -> Path:
    project = note.frontmatter.project or "未归类"
    if project == "未归类" or "未归类" in project:
        rel_dir = Path("notes") / "_inbox"
    else:
        rel_dir = Path("notes") / "projects" / slugify(project.replace("[[", "").replace("]]", ""))
    target = vault / rel_dir / f"{note.slug}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(note.body_markdown, **note.frontmatter.model_dump(by_alias=True))
    target.write_text(frontmatter.dumps(post), encoding="utf-8")
    return target


def word_count(text: str) -> int:
    ascii_words = re.findall(r"[A-Za-z0-9_]+", text)
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", text)
    return len(ascii_words) + len(cjk_chars)
