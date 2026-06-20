from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.config import AppConfig
from ai_kb.context import make_context
from ai_kb.pipeline import aggregate


def _write_note(path: Path, title: str, body: str, topic_key: str = "macOS 路径处理") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(
        body,
        title=title,
        created="2026-06-19",
        project="项目-AI对话知识库",
        tags=["跨平台", "路径"],
        **{
            "content-type": "concept",
            "topic-key": topic_key,
            "source-sessions": ["[[session-1]]"],
        },
    )
    path.write_text(frontmatter.dumps(post), encoding="utf-8")


def _ctx(tmp_path: Path):
    cfg = AppConfig(
        host="windows",
        data_repo_path=tmp_path / "vault",
        local_state_dir=tmp_path / "state",
    )
    cfg.llm.enabled = True
    cfg.llm.api_key = "sk-test"
    cfg.llm.aggregate_model = "mock"
    cfg.llm.max_retries = 1
    cfg.llm.max_items_per_run = 10
    return make_context(cfg)


def test_aggregate_groups_evidence_and_skips_unchanged(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    project_dir = vault / "notes" / "projects" / "项目-AI对话知识库"
    _write_note(
        project_dir / "mac-path-1.md",
        "发现 macOS 端路径处理尚未实现",
        "用户指出 mac 端路径还没有处理。",
    )
    _write_note(
        project_dir / "mac-path-2.md",
        "代码仓库尚未实现 macOS 路径处理",
        "审查时发现部分路径逻辑仍偏 Windows。",
    )

    calls = {"count": 0}

    def fake_call_structured(*args, **kwargs):
        calls["count"] += 1
        return aggregate.AggregatedTopicPayload(
            title="macOS 路径处理与跨平台支持",
            summary="整合 macOS 路径处理缺口。",
            body_markdown=(
                "# macOS 路径处理与跨平台支持\n\n"
                "## 结论\n\n当前需要补跨平台路径处理。\n\n"
                "## 证据链接\n\n[[mac-path-1]]\n[[mac-path-2]]"
            ),
            tags=["跨平台", "路径"],
            confidence="high",
        )

    monkeypatch.setattr(aggregate, "call_structured", fake_call_structured)
    ctx = _ctx(tmp_path)
    try:
        result = aggregate.run(ctx)
        second = aggregate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["groups"] == 1
    assert result.counts["written"] == 1
    assert second.counts["processed"] == 0
    assert second.counts["remaining"] == 0
    assert calls["count"] == 1

    topic = vault / "notes" / "projects" / "AI-KB项目" / aggregate.TOPIC_DIR_NAME / "macOS-路径处理.md"
    assert topic.exists()
    topic_post = frontmatter.loads(topic.read_text(encoding="utf-8"))
    assert topic_post["content-type"] == "topic"
    assert topic_post["aggregate-hash"]
    assert topic_post["evidence-notes"] == ["[[mac-path-1]]", "[[mac-path-2]]"]

    evidence_post = frontmatter.loads((project_dir / "mac-path-1.md").read_text(encoding="utf-8"))
    assert evidence_post["content-type"] == "evidence"
    assert evidence_post["parent"] == "[[macOS-路径处理]]"


def test_aggregate_requires_at_least_two_evidence_notes(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    project_dir = vault / "notes" / "projects" / "项目-AI对话知识库"
    _write_note(project_dir / "only-one.md", "单条证据", "只有一条不聚合。")

    monkeypatch.setattr(
        aggregate,
        "call_structured",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("LLM should not run")),
    )
    ctx = _ctx(tmp_path)
    try:
        result = aggregate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["groups"] == 0
    assert result.counts["processed"] == 0


def test_aggregate_normalizes_common_topic_aliases(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    project_dir = vault / "notes" / "projects" / "项目-AI对话知识库"
    _write_note(project_dir / "mac-1.md", "mac", "mac body", "mac")
    _write_note(project_dir / "macos-1.md", "macOS", "macos body", "macOS")
    _write_note(project_dir / "platform-1.md", "platform", "platform body", "platform")
    _write_note(project_dir / "cross-1.md", "cross", "cross body", "cross-platform")

    groups = aggregate.build_groups(aggregate.load_evidence_notes(vault))

    assert [(group.topic_key, len(group.notes)) for group in groups] == [
        ("macOS", 2),
        ("跨平台支持", 2),
    ]


def test_evidence_hash_ignores_path_moves(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    first_dir = vault / "notes" / "projects" / "ai-kb"
    second_dir = vault / "notes" / "_evidence" / "AI-KB项目" / "macOS"
    _write_note(first_dir / "mac-1.md", "mac 1", "mac body 1", "mac")
    _write_note(first_dir / "mac-2.md", "mac 2", "mac body 2", "mac")
    first_group = aggregate.build_groups(aggregate.load_evidence_notes(vault))[0]
    first_hash = aggregate.evidence_hash(first_group)

    for path in list(first_dir.glob("*.md")):
        second_dir.mkdir(parents=True, exist_ok=True)
        path.rename(second_dir / path.name)

    second_group = aggregate.build_groups(aggregate.load_evidence_notes(vault))[0]

    assert aggregate.evidence_hash(second_group) == first_hash


def test_aggregate_loops_until_all_groups_are_current(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    project_dir = vault / "notes" / "projects" / "项目-AI对话知识库"
    _write_note(project_dir / "mac-path-1.md", "mac 1", "mac body 1", "macOS 路径处理")
    _write_note(project_dir / "mac-path-2.md", "mac 2", "mac body 2", "macOS 路径处理")
    _write_note(project_dir / "cli-1.md", "cli 1", "cli body 1", "CLI")
    _write_note(project_dir / "cli-2.md", "cli 2", "cli body 2", "CLI")

    calls = {"count": 0}

    def fake_call_structured(*args, **kwargs):
        calls["count"] += 1
        return aggregate.AggregatedTopicPayload(
            title=f"topic {calls['count']}",
            body_markdown=f"# topic {calls['count']}\n\nbody",
            confidence="high",
        )

    monkeypatch.setattr(aggregate, "call_structured", fake_call_structured)
    ctx = _ctx(tmp_path)
    ctx.config.llm.max_items_per_run = 1
    try:
        result = aggregate.run(ctx)
    finally:
        ctx.db.close()

    assert result.ok
    assert result.counts["groups"] == 2
    assert result.counts["processed"] == 2
    assert result.counts["written"] == 2
    assert result.counts["remaining"] == 0
    assert result.counts["batches"] == 2
    assert calls["count"] == 2
