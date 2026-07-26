"""Build a project-independent knowledge view from note metadata.

The pipeline keeps project folders as provenance. This stage adds a stable
knowledge role plus open subjects and contexts to every existing note, then
generates cross-context topic pages and MOC lenses from those annotations.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import frontmatter

from ai_kb.context import Context
from ai_kb.models import StageResult
from ai_kb.notes.writer import slugify
from ai_kb.taxonomy import CANONICAL_UNKNOWN_PROJECT, alias_key, canonical_topic_key, list_value

GENERATED_BY = "ai-kb-reframe-v1"
MIN_CLUSTER_NOTES = 12
MIN_CLUSTER_CONTEXTS = 3

SUBJECT_ALIASES = {
    "backend": "后端开发",
    "后端": "后端开发",
    "front-end": "前端开发",
    "frontend": "前端开发",
    "前端": "前端开发",
    "cross-platform": "跨平台支持",
    "platform": "跨平台支持",
    "platform-support": "跨平台支持",
    "testing": "测试与验证",
    "test": "测试与验证",
    "测试": "测试与验证",
    "review": "代码审查",
    "code-review": "代码审查",
    "代码审查": "代码审查",
    "refactor": "重构",
    "refactoring": "重构",
    "configuration": "配置管理",
    "config": "配置管理",
    "environment": "环境配置",
    "llm": "LLM",
    "cli": "CLI",
    "macos": "macOS",
    "mac-os": "macOS",
    "automation": "自动化",
    "scheduling": "任务调度",
    "schedule": "任务调度",
    "architecture": "架构设计",
    "bug": "故障诊断",
    "bugfix": "故障修复",
    "documentation": "文档管理",
    "pipeline": "工作流设计",
    "rubric": "评估标准",
    "agents.md": "智能体协作规范",
    "工程流程": "工程流程规范",
}

KIND_BY_CLAIM = {
    "decision": "decision",
    "implementation": "method",
    "finding": "observation",
    "issue": "question",
    "todo": "question",
    "question": "question",
    "fix": "method",
}

GENERIC_SUBJECTS = {"evidence", "decision", "issue", "todo", "feature", "ecom618case"}


@dataclass(frozen=True)
class KnowledgeNote:
    path: Path
    relative_path: Path
    title: str
    kind: str
    subjects: tuple[str, ...]
    contexts: tuple[str, ...]


@dataclass(frozen=True)
class SubjectCluster:
    subject: str
    notes: tuple[KnowledgeNote, ...]

    @property
    def contexts(self) -> tuple[str, ...]:
        return tuple(sorted({context for note in self.notes for context in note.contexts}))

    def notes_of_kind(self, kinds: set[str]) -> tuple[KnowledgeNote, ...]:
        return tuple(note for note in self.notes if note.kind in kinds)


def run(ctx: Context, apply: bool, min_cluster_notes: int = MIN_CLUSTER_NOTES) -> StageResult:
    if min_cluster_notes < 2:
        return StageResult(stage="reframe", ok=False, message="min_cluster_notes must be at least 2")

    notes, updated, errors = load_and_annotate(ctx.vault_dir, apply)
    clusters = build_clusters(notes, min_cluster_notes)
    generated = generated_file_count(clusters)
    if apply:
        generated = write_knowledge_views(ctx.vault_dir, clusters)

    counts = {
        "scanned": len(notes),
        "annotated": updated if apply else 0,
        "would_annotate": updated if not apply else 0,
        "clusters": len(clusters),
        "generated": generated,
        "failed": len(errors),
    }
    return StageResult(
        stage="reframe",
        ok=not errors,
        counts=counts,
        message="; ".join(errors[:2]),
    )


def iter_note_paths(vault_dir: Path) -> list[Path]:
    notes_root = vault_dir / "notes"
    paths: list[Path] = []
    for path in sorted(notes_root.rglob("*.md")):
        if "_moc" in path.parts or "knowledge" in path.parts:
            continue
        paths.append(path)
    return paths


def load_and_annotate(vault_dir: Path, apply: bool) -> tuple[list[KnowledgeNote], int, list[str]]:
    notes: list[KnowledgeNote] = []
    updated = 0
    errors: list[str] = []
    for path in iter_note_paths(vault_dir):
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            changed = enrich_post(post)
            if changed:
                updated += 1
                if apply:
                    path.write_text(frontmatter.dumps(post), encoding="utf-8")
            notes.append(note_from_post(path, vault_dir, post))
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return notes, updated, errors


def enrich_post(post: frontmatter.Post) -> bool:
    changed = False
    project = str(post.get("project") or "").strip()
    existing_contexts = values(post.get("contexts"))
    contexts = unique([*existing_contexts, *([project] if project and project != CANONICAL_UNKNOWN_PROJECT else [])])
    if post.get("contexts") != contexts:
        post["contexts"] = contexts
        changed = True

    existing_projects = values(post.get("projects"))
    projects = unique([*existing_projects, *([project] if project and project != CANONICAL_UNKNOWN_PROJECT else [])])
    if post.get("projects") != projects:
        post["projects"] = projects
        changed = True

    subjects = normalized_subjects([*values(post.get("subjects")), *derived_subjects(post, project)], project)
    if post.get("subjects") != subjects:
        post["subjects"] = subjects
        changed = True

    kind = str(post.get("knowledge-kind") or derive_kind(post))
    if post.get("knowledge-kind") != kind:
        post["knowledge-kind"] = kind
        changed = True

    if post.get("taxonomy-version") != 1:
        post["taxonomy-version"] = 1
        changed = True
    return changed


def derived_subjects(post: frontmatter.Post, project: str) -> list[str]:
    candidates = [str(post.get("topic-key") or ""), *values(post.get("tags"))]
    subjects: list[str] = []
    for candidate in candidates:
        subject = canonical_subject(candidate)
        if not subject or subject in GENERIC_SUBJECTS or subject == project:
            continue
        subjects.append(subject)
        if len(subjects) == 4:
            break
    return subjects


def normalized_subjects(candidates: list[str], project: str) -> list[str]:
    subjects: list[str] = []
    for candidate in candidates:
        subject = canonical_subject(candidate)
        if not subject or subject in GENERIC_SUBJECTS or subject == project:
            continue
        subjects.append(subject)
        if len(subjects) == 4:
            break
    return unique(subjects)


def canonical_subject(value: str) -> str:
    topic = canonical_topic_key(value)
    if not topic:
        return ""
    return SUBJECT_ALIASES.get(alias_key(topic), topic)


def derive_kind(post: frontmatter.Post) -> str:
    content_type = str(post.get("content-type") or "concept")
    if content_type == "topic":
        return "reference"
    claim_type = str(post.get("claim-type") or "").strip().casefold()
    if claim_type in KIND_BY_CLAIM:
        return KIND_BY_CLAIM[claim_type]
    if content_type == "concept":
        return "idea"
    return "observation"


def note_from_post(path: Path, vault_dir: Path, post: frontmatter.Post) -> KnowledgeNote:
    title = str(post.get("title") or path.stem)
    return KnowledgeNote(
        path=path,
        relative_path=path.relative_to(vault_dir).with_suffix(""),
        title=title,
        kind=str(post.get("knowledge-kind") or derive_kind(post)),
        subjects=tuple(values(post.get("subjects"))),
        contexts=tuple(values(post.get("contexts"))),
    )


def build_clusters(notes: list[KnowledgeNote], min_cluster_notes: int) -> list[SubjectCluster]:
    buckets: dict[str, list[KnowledgeNote]] = defaultdict(list)
    for note in notes:
        for subject in note.subjects:
            buckets[subject].append(note)
    clusters = [
        SubjectCluster(subject, tuple(items))
        for subject, items in buckets.items()
        if len(items) >= min_cluster_notes
        and len({context for item in items for context in item.contexts}) >= MIN_CLUSTER_CONTEXTS
    ]
    return sorted(clusters, key=lambda item: (-len(item.notes), item.subject))


def generated_file_count(clusters: list[SubjectCluster]) -> int:
    return len(clusters) + 5


def write_knowledge_views(vault_dir: Path, clusters: list[SubjectCluster]) -> int:
    topic_dir = vault_dir / "notes" / "knowledge" / "topics"
    topic_dir.mkdir(parents=True, exist_ok=True)
    planned = {topic_path(topic_dir, cluster).name for cluster in clusters}
    remove_stale_generated_topics(topic_dir, planned)
    for cluster in clusters:
        topic_path(topic_dir, cluster).write_text(render_topic(cluster), encoding="utf-8")

    moc_dir = vault_dir / "notes" / "_moc"
    moc_dir.mkdir(parents=True, exist_ok=True)
    moc_dir.joinpath("知识地图.md").write_text(render_map(clusters), encoding="utf-8")
    moc_dir.joinpath("能力地图.md").write_text(render_lens("能力地图", clusters, {"method", "idea"}), encoding="utf-8")
    moc_dir.joinpath("问题地图.md").write_text(render_lens("问题地图", clusters, {"question"}), encoding="utf-8")
    moc_dir.joinpath("方法库.md").write_text(render_lens("方法库", clusters, {"method"}), encoding="utf-8")
    moc_dir.joinpath("决策库.md").write_text(render_lens("决策库", clusters, {"decision"}), encoding="utf-8")
    return generated_file_count(clusters)


def remove_stale_generated_topics(topic_dir: Path, planned: set[str]) -> None:
    for path in topic_dir.glob("*.md"):
        if path.name in planned:
            continue
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if post.get("generated-by") == GENERATED_BY:
            path.unlink()


def topic_path(topic_dir: Path, cluster: SubjectCluster) -> Path:
    return topic_dir / f"{slugify(cluster.subject)}.md"


def render_topic(cluster: SubjectCluster) -> str:
    sections = [
        ("决策", {"decision"}),
        ("方法与实现", {"method"}),
        ("问题", {"question"}),
        ("观察与参考", {"observation", "idea", "reference"}),
    ]
    lines = [
        "---",
        f"title: {yaml_scalar(cluster.subject)}",
        "type: moc",
        f"generated-by: {GENERATED_BY}",
        "knowledge-kind: reference",
        "subjects:",
        f"  - {yaml_scalar(cluster.subject)}",
        "contexts:",
        *[f"  - {yaml_scalar(context)}" for context in cluster.contexts],
        "---",
        "",
        f"# {cluster.subject}",
        "",
        f"跨 {len(cluster.contexts)} 个上下文沉淀，汇集 {len(cluster.notes)} 条相关笔记。",
        "",
        "## 上下文",
        "",
        *[f"- {context}" for context in cluster.contexts],
    ]
    for heading, kinds in sections:
        matched = cluster.notes_of_kind(kinds)
        if not matched:
            continue
        lines.extend(["", f"## {heading}", "", *[f"- {note_link(note)}" for note in matched]])
    return "\n".join(lines).rstrip() + "\n"


def render_map(clusters: list[SubjectCluster]) -> str:
    lines = moc_header("知识地图")
    lines.extend(
        [
            "# 知识地图",
            "",
            "这里按跨上下文复用的主题组织知识；项目目录继续承担来源和案例索引。",
            "",
            "## 导航镜头",
            "",
            "- [[能力地图]]",
            "- [[问题地图]]",
            "- [[方法库]]",
            "- [[决策库]]",
            "",
            "## 跨上下文主题",
            "",
            "| 主题 | 笔记 | 上下文 |",
            "| --- | ---: | ---: |",
        ]
    )
    for cluster in clusters:
        lines.append(f"| {cluster_link(cluster)} | {len(cluster.notes)} | {len(cluster.contexts)} |")
    return "\n".join(lines).rstrip() + "\n"


def render_lens(title: str, clusters: list[SubjectCluster], kinds: set[str]) -> str:
    selected = [(cluster, cluster.notes_of_kind(kinds)) for cluster in clusters]
    selected = [(cluster, notes) for cluster, notes in selected if notes]
    lines = moc_header(title)
    lines.extend(
        [
            f"# {title}",
            "",
            "以下主题来自多个上下文的重复出现，页面保留到原始证据和项目笔记的链接。",
            "",
            "| 主题 | 对应笔记 | 上下文 |",
            "| --- | ---: | ---: |",
        ]
    )
    for cluster, notes in selected:
        lines.append(f"| {cluster_link(cluster)} | {len(notes)} | {len(cluster.contexts)} |")
    return "\n".join(lines).rstrip() + "\n"


def moc_header(title: str) -> list[str]:
    return [
        "---",
        f"title: {title}",
        "type: moc",
        f"generated-by: {GENERATED_BY}",
        "related:",
        "  - '[[知识地图]]'",
        "---",
        "",
    ]


def cluster_link(cluster: SubjectCluster) -> str:
    return f"[[notes/knowledge/topics/{slugify(cluster.subject)}|{cluster.subject}]]"


def note_link(note: KnowledgeNote) -> str:
    target = note.relative_path.as_posix()
    title = note.title.replace("|", "-")
    return f"[[{target}|{title}]]"


def values(value: Any) -> list[str]:
    return [str(item).strip() for item in list_value(value) if str(item).strip()]


def unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def yaml_scalar(value: str) -> str:
    return repr(value)
