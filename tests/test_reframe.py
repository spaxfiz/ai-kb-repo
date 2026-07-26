from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.config import AppConfig
from ai_kb.context import make_context
from ai_kb.pipeline import reframe


def write_note(path: Path, title: str, project: str, claim_type: str, topic: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(
        "这条笔记记录了可复用的实现经验。",
        title=title,
        project=project,
        tags=["cli"],
        **{
            "content-type": "evidence",
            "claim-type": claim_type,
            "topic-key": topic,
        },
    )
    path.write_text(frontmatter.dumps(post), encoding="utf-8")


def test_reframe_enriches_notes_and_builds_cross_context_views(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    write_note(vault / "notes" / "_evidence" / "a" / "cli" / "one.md", "命令入口", "项目 A", "implementation", "CLI")
    write_note(vault / "notes" / "_evidence" / "b" / "cli" / "two.md", "命令参数", "项目 B", "decision", "CLI")
    write_note(vault / "notes" / "_evidence" / "c" / "cli" / "three.md", "命令验证", "项目 C", "issue", "CLI")
    cfg = AppConfig(host="windows", data_repo_path=vault, local_state_dir=tmp_path / "state")
    ctx = make_context(cfg)
    try:
        result = reframe.run(ctx, apply=True, min_cluster_notes=3)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["annotated"] == 3
    assert result.counts["clusters"] == 1
    source = frontmatter.loads((vault / "notes" / "_evidence" / "a" / "cli" / "one.md").read_text(encoding="utf-8"))
    assert source["knowledge-kind"] == "method"
    assert source["subjects"] == ["CLI"]
    assert source["contexts"] == ["项目 A"]
    topic = vault / "notes" / "knowledge" / "topics" / "CLI.md"
    assert topic.exists()
    topic_text = topic.read_text(encoding="utf-8")
    assert "跨 3 个上下文沉淀" in topic_text
    assert "[[notes/_evidence/a/cli/one|命令入口]]" in topic_text
    assert "[[能力地图]]" in (vault / "notes" / "_moc" / "知识地图.md").read_text(encoding="utf-8")


def test_reframe_preview_preserves_note_files(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    source = vault / "notes" / "_evidence" / "a" / "cli" / "one.md"
    write_note(source, "命令入口", "项目 A", "implementation", "CLI")
    cfg = AppConfig(host="windows", data_repo_path=vault, local_state_dir=tmp_path / "state")
    ctx = make_context(cfg)
    try:
        result = reframe.run(ctx, apply=False)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["would_annotate"] == 1
    post = frontmatter.loads(source.read_text(encoding="utf-8"))
    assert "knowledge-kind" not in post
    assert not (vault / "notes" / "knowledge").exists()
