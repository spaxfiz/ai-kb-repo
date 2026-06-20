from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.config import AppConfig
from ai_kb.context import make_context
from ai_kb.pipeline import curate


def _ctx(tmp_path: Path):
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
    )
    return make_context(cfg)


def _write(path: Path, body: str, **metadata: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(body, **metadata)
    path.write_text(frontmatter.dumps(post), encoding="utf-8")


def test_curate_merges_project_aliases_and_demotes_low_value_notes(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    low_note = vault / "notes" / "projects" / "ai-knowledge-base" / "mac-gap.md"
    _write(
        low_note,
        "用户指出 mac 端路径还没有处理。未来需要调查具体模块。",
        title="macOS 路径处理缺口",
        project="ai-knowledge-base",
        tags=["mac"],
        **{"content-type": "concept", "topic-key": "mac"},
    )

    ctx = _ctx(tmp_path)
    try:
        result = curate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["scanned"] == 1
    assert result.counts["evidence"] == 1
    assert not low_note.exists()
    target = vault / "notes" / "_evidence" / "AI-KB项目" / "macOS" / "mac-gap.md"
    assert target.exists()
    post = frontmatter.loads(target.read_text(encoding="utf-8"))
    assert post["project"] == "AI-KB项目"
    assert post["topic-key"] == "macOS"
    assert post["content-type"] == "evidence"


def test_curate_keeps_integrated_topic_in_canonical_project(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    topic = vault / "notes" / "projects" / "项目-AI对话知识库" / "_topics" / "ai-kb.md"
    _write(
        topic,
        "# AI 知识库\n\n## 结论\n\n需要先归一项目，再聚合证据。\n\n## 关键证据\n\n[[a]]\n[[b]]\n",
        title="AI 知识库",
        project="项目-AI对话知识库",
        tags=["ai-kb"],
        **{
            "content-type": "topic",
            "topic-key": "ai-kb",
            "evidence-notes": ["[[a]]", "[[b]]"],
        },
    )

    ctx = _ctx(tmp_path)
    try:
        result = curate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert not topic.exists()
    target = vault / "notes" / "projects" / "AI-KB项目" / "_topics" / "AI-KB项目.md"
    assert target.exists()
    post = frontmatter.loads(target.read_text(encoding="utf-8"))
    assert post["project"] == "AI-KB项目"
    assert post["topic-key"] == "AI-KB项目"
    assert post["content-type"] == "topic"


def test_curate_moves_evidence_out_of_project_area_even_when_long(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    source = vault / "notes" / "projects" / "AI-KB项目" / "long-evidence.md"
    body = "\n".join(
        [
            "## 背景",
            "这是一段证据摘录，来自聚合前的原子笔记。",
            "## 方案",
            "它可以很长，但仍然不应作为项目阅读区的成品笔记。",
            "## 验证",
            "curate 应该将它移动到 _evidence。",
            *["补充细节、流程、结果、验证和取舍。" for _ in range(50)],
        ]
    )
    _write(
        source,
        body,
        title="长证据也不应留在项目目录",
        project="AI-KB项目",
        **{"content-type": "evidence", "topic-key": "testing"},
    )

    ctx = _ctx(tmp_path)
    try:
        result = curate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert not source.exists()
    target = vault / "notes" / "_evidence" / "AI-KB项目" / "testing" / "long-evidence.md"
    assert target.exists()
    post = frontmatter.loads(target.read_text(encoding="utf-8"))
    assert post["content-type"] == "evidence"


def test_curate_keeps_long_structured_solution_user_facing(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    source = vault / "notes" / "_inbox" / "solution.md"
    body = "\n".join(
        [
            "## 背景",
            "围绕具体需求设计知识库聚合流程。",
            "## 方案",
            "先归一项目和主题，再将低上下文内容作为证据。",
            "## 验证",
            "测试确认项目目录不会被别名拆散。",
            *["补充流程、实现细节、结果和后续操作。" for _ in range(40)],
        ]
    )
    _write(source, body, title="知识库聚合流程", tags=["ai-kb"], **{"content-type": "concept"})

    ctx = _ctx(tmp_path)
    try:
        result = curate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    target = vault / "notes" / "projects" / "AI-KB项目" / "solution.md"
    assert target.exists()
    post = frontmatter.loads(target.read_text(encoding="utf-8"))
    assert post["project"] == "AI-KB项目"
    assert post["content-type"] == "concept"


def test_curate_sets_missing_content_type_for_project_note(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    source = vault / "notes" / "projects" / "ai-kb" / "legacy.md"
    body = "\n".join(
        [
            "## 背景",
            "旧笔记没有 content-type。",
            "## 方案",
            "curate 应显式标成 concept。",
            "## 验证",
            "Dataview 不应再出现 none 类型。",
            *["补充流程、验证、结果、取舍和后续动作。" for _ in range(30)],
        ]
    )
    _write(source, body, title="旧笔记类型补全", tags=["ai-kb"])

    ctx = _ctx(tmp_path)
    try:
        result = curate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    target = vault / "notes" / "projects" / "AI-KB项目" / "legacy.md"
    assert target.exists()
    post = frontmatter.loads(target.read_text(encoding="utf-8"))
    assert post["content-type"] == "concept"
