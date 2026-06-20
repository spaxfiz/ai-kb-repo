from __future__ import annotations

from pathlib import Path

from ai_kb.config import AppConfig
from ai_kb.context import make_context
from ai_kb.models import RefactorProposal
from ai_kb.notes.linkfix import replace_links
from ai_kb.pipeline import evolve


def _ctx(tmp_path: Path, llm_enabled: bool = False):
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
    )
    cfg.llm.enabled = llm_enabled
    return make_context(cfg)


def test_replace_links_rewrites_body_and_frontmatter(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.md").write_text(
        "---\ntitle: A\nrelated:\n  - '[[old-note]]'\nparent: '[[old-note]]'\n---\n\nSee [[old-note]] here.\n",
        encoding="utf-8",
    )

    changed = replace_links(notes, {"old-note": "new-note"})

    assert changed == 1
    text = (notes / "a.md").read_text(encoding="utf-8")
    assert "[[old-note]]" not in text
    assert text.count("[[new-note]]") == 3  # body + related + parent


def test_execute_split_keeps_backlinks_and_spares_archive(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    notes = vault / "notes" / "projects" / "demo"
    notes.mkdir(parents=True)
    archive = vault / "archive" / "claude-code"
    archive.mkdir(parents=True)
    archive_file = archive / "orig.md"
    archive_file.write_text("untouched archive body\n", encoding="utf-8")

    big_body = "## 性能\n\n" + ("性能 " * 300) + "\n\n## 成本\n\n" + ("成本 " * 300) + "\n"
    (notes / "pgvector.md").write_text(
        f"---\ntitle: pgvector\ntype: permanent-note\ncreated: 2026-06-17\n---\n\n{big_body}",
        encoding="utf-8",
    )

    proposal = RefactorProposal(
        action="split",
        confidence="high",
        reason="too long",
        target="[[pgvector]]",
        into=[
            {"title": "pgvector 性能", "slice": "## 性能"},
            {"title": "pgvector 成本", "slice": "## 成本"},
        ],
    )
    touched = evolve.execute_split(vault / "notes", proposal)

    assert (notes / "pgvector-性能.md").exists()
    assert (notes / "pgvector-成本.md").exists()
    orig = (notes / "pgvector.md").read_text(encoding="utf-8")
    assert "[[pgvector-性能]]" in orig and "[[pgvector-成本]]" in orig
    assert archive_file.read_text(encoding="utf-8") == "untouched archive body\n"
    assert touched  # non-empty so a commit would be made


def test_evolve_apply_is_llm_decided_no_checkbox(tmp_path: Path, monkeypatch) -> None:
    """With LLM enabled, evolve --apply executes the model's high-confidence
    decision directly — no human checkbox step."""
    ctx = _ctx(tmp_path, llm_enabled=True)
    vault = ctx.vault_dir
    notes = vault / "notes" / "projects" / "demo"
    notes.mkdir(parents=True)
    big_body = "## 性能\n\n" + ("perf " * 500) + "\n\n## 成本\n\n" + ("cost " * 500) + "\n"
    note_path = notes / "pgvector.md"
    note_path.write_text(
        f"---\ntitle: pgvector\ncreated: 2026-06-17\n---\n\n{big_body}", encoding="utf-8"
    )

    decision = RefactorProposal(
        action="split",
        confidence="high",
        reason="covers 性能 and 成本",
        target="[[pgvector]]",
        into=[
            {"title": "pgvector perf", "slice": "## 性能"},
            {"title": "pgvector cost", "slice": "## 成本"},
        ],
    )
    # Stand in for the LLM call so the test never hits the network.
    monkeypatch.setattr(evolve, "llm_propose", lambda ctx, text: decision)

    try:
        from ai_kb.notes.writer import word_count

        ctx.db.register_note(
            "pgvector",
            str(note_path),
            "[[项目:demo]]",
            "concept",
            "medium",
            word_count(big_body),
            "2026-06-17",
        )
        result = evolve.run(ctx, apply=True)
    finally:
        ctx.db.close()

    assert result.counts["applied"] == 1
    assert (notes / "pgvector-perf.md").exists()
    assert (notes / "pgvector-cost.md").exists()


def test_evolve_apply_without_llm_only_writes_audit(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, llm_enabled=False)
    vault = ctx.vault_dir
    notes = vault / "notes" / "projects" / "demo"
    notes.mkdir(parents=True)
    note_path = notes / "big.md"
    note_path.write_text("---\ntitle: big\n---\n\n" + ("word " * 900), encoding="utf-8")
    try:
        from ai_kb.notes.writer import word_count

        ctx.db.register_note(
            "big", str(note_path), None, "concept", "medium", word_count("word " * 900), "2026-06-17"
        )
        result = evolve.run(ctx, apply=True)
    finally:
        ctx.db.close()

    assert result.counts["applied"] == 0
    assert (vault / "meta" / "refactor" / "proposals").exists()
    # Note left untouched (only audit written).
    assert note_path.read_text(encoding="utf-8").startswith("---\ntitle: big")
