from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ai_kb.config import AppConfig
from ai_kb.context import make_context
from ai_kb.models import Note, NoteFrontmatter
from ai_kb.notes.writer import slugify, write_note
from ai_kb.pipeline.stats import build_stats


def test_write_note_to_project_folder(tmp_path: Path) -> None:
    note = Note(
        frontmatter=NoteFrontmatter(
            title="Use SQLite for Local State",
            created="2026-06-17",
            project="[[项目:ai-kb]]",
            parent="[[ai-kb-MOC]]",
            tags=["architecture"],
        ),
        body_markdown="## Core\n\nUse SQLite.",
        slug="use-sqlite",
    )

    target = write_note(tmp_path, note)

    assert target.exists()
    assert "notes" in target.parts
    assert "projects" in target.parts
    text = target.read_text(encoding="utf-8")
    assert "Use SQLite for Local State" in text


def test_slugify_avoids_windows_invalid_filename_edges() -> None:
    assert slugify("CON") == "CON-note"
    assert slugify(" name. ") == "name"
    assert slugify("a/b:c*d?e") == "a-b-c-d-e"


def test_build_stats_counts_conversations_and_notes(tmp_path: Path) -> None:
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
    )
    ctx = make_context(cfg)
    try:
        ctx.db.upsert_conversation(
            "conv-1",
            "claude-code",
            "windows",
            content_hash="abc",
        )
        ctx.db.mark_filtered("conv-1", True, "test")
        ctx.db.register_note(
            "note-1",
            "notes/projects/demo/note-1.md",
            "[[项目:demo]]",
            "decision-log",
            "high",
            12,
            datetime.now().date().isoformat(),
        )

        stats = build_stats(ctx)
    finally:
        ctx.db.close()

    assert stats.scale.conversations_total == 1
    assert stats.scale.notes_total == 1
    assert stats.pipeline_health.filter_pass_rate == 1.0
    assert stats.knowledge_quality.notes_by_project["[[项目:demo]]"] == 1
