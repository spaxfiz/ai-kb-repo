"""Hybrid note aggregation stage.

Rules choose stable evidence groups. The LLM only synthesizes changed groups
into topic notes, keeping cost and accidental merges under control.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter
from pydantic import BaseModel, Field

from ai_kb.context import Context
from ai_kb.llm.client import call_structured, stderr_progress
from ai_kb.models import Note, NoteFrontmatter, StageResult
from ai_kb.notes.writer import slugify, word_count
from ai_kb.pipeline.batching import file_size_bytes
from ai_kb.taxonomy import canonical_project, canonical_topic_key, infer_project, list_value

TOPIC_DIR_NAME = "_topics"
DEFAULT_TARGET_BYTES = 96_000
MIN_EVIDENCE_NOTES = 2
MAX_BODY_CHARS_PER_NOTE = 3500


class AggregatedTopicPayload(BaseModel):
    title: str
    summary: str = ""
    body_markdown: str
    tags: list[str] = Field(default_factory=list)
    confidence: str = "medium"


@dataclass(frozen=True)
class EvidenceNote:
    path: Path
    slug: str
    title: str
    project: str
    topic_key: str
    content_type: str
    claim_type: str | None
    confidence: str
    tags: tuple[str, ...]
    source_sessions: tuple[str, ...]
    body: str

    @property
    def wiki_link(self) -> str:
        return f"[[{self.path.stem}]]"


@dataclass(frozen=True)
class AggregateGroup:
    project: str
    topic_key: str
    notes: tuple[EvidenceNote, ...]

    @property
    def topic_slug(self) -> str:
        return slugify(self.topic_key)

    @property
    def topic_link(self) -> str:
        return f"[[{self.topic_slug}]]"


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="aggregate", counts={"skipped": 0}, message="LLM disabled")

    evidence = load_evidence_notes(ctx.vault_dir)
    groups = build_groups(evidence)
    processed = 0
    written = 0
    batches = 0
    batch_stats = empty_batch_stats(ctx)
    failed = 0
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    while True:
        pending = [
            group
            for group in groups
            if group_key(group) not in seen and not is_group_current(ctx.vault_dir, group)
        ]
        if not pending:
            break
        selected, batch_stats = select_changed_groups(ctx, pending)
        if not selected:
            break
        batches += 1
        for group in selected:
            seen.add(group_key(group))
            processed += 1
            existing = read_existing_topic(ctx.vault_dir, group)
            prompt = render_prompt(group, existing)
            try:
                payload = call_structured(
                    ctx.config.llm.aggregate_model or ctx.config.llm.distill_model,
                    prompt,
                    AggregatedTopicPayload,
                    ctx.config.llm.temperature,
                    ctx.config.llm.max_retries,
                    thinking_effort=ctx.config.llm.thinking_effort,
                    api_key=ctx.config.llm.api_key,
                    api_base=ctx.config.llm.api_base,
                    timeout_seconds=ctx.config.llm.timeout_seconds,
                    progress=stderr_progress(
                        f"aggregate {group.project}/{group.topic_key}",
                        ctx.state_dir / "llm-progress.log",
                    ),
                )
            except Exception as exc:
                failed += 1
                errors.append(f"{group.topic_key}: {exc}")
                ctx.logger.warning("aggregate_failed", topic_key=group.topic_key, error=str(exc))
                continue
            try:
                target = write_topic_note(ctx, group, payload)
                update_evidence_parents(group, target.stem)
                register_group_notes(ctx, group, target, payload)
                written += 1
            except Exception as exc:
                failed += 1
                errors.append(f"{group.topic_key}: write failed: {exc}")
                ctx.logger.warning(
                    "aggregate_write_failed", topic_key=group.topic_key, error=str(exc)
                )
                continue
    remaining = sum(1 for group in groups if not is_group_current(ctx.vault_dir, group))
    counts = {
        "groups": len(groups),
        "processed": processed,
        "written": written,
        "remaining": remaining,
        "batches": batches,
        "failed": failed,
        **batch_stats,
    }
    return StageResult(stage="aggregate", ok=failed == 0, counts=counts, message="; ".join(errors[:2]))


def status(vault_dir: Path) -> dict[str, int]:
    groups = build_groups(load_evidence_notes(vault_dir))
    pending = sum(1 for group in groups if not is_group_current(vault_dir, group))
    return {
        "groups": len(groups),
        "current": len(groups) - pending,
        "pending": pending,
    }


def load_evidence_notes(vault_dir: Path) -> list[EvidenceNote]:
    roots = [
        vault_dir / "notes" / "projects",
        vault_dir / "notes" / "_inbox",
        vault_dir / "notes" / "_evidence",
    ]
    notes: list[EvidenceNote] = []
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.md")):
            if TOPIC_DIR_NAME in path.parts or "_moc" in path.parts:
                continue
            note = parse_evidence_note(path)
            if note is not None:
                notes.append(note)
    return notes


def parse_evidence_note(path: Path) -> EvidenceNote | None:
    try:
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    content_type = str(post.get("content-type") or "concept")
    if content_type == "topic":
        return None
    title = str(post.get("title") or path.stem)
    body = post.content.strip()
    topic_key = normalize_topic_key(str(post.get("topic-key") or ""), title, post.get("tags"))
    if not topic_key:
        return None
    project = infer_project(str(post.get("project") or ""), title, body, topic_key)
    return EvidenceNote(
        path=path,
        slug=path.stem,
        title=title,
        project=project,
        topic_key=topic_key,
        content_type=content_type,
        claim_type=str(post.get("claim-type") or "") or None,
        confidence=str(post.get("confidence") or "medium"),
        tags=tuple(str(tag) for tag in list_value(post.get("tags"))),
        source_sessions=tuple(str(source) for source in list_value(post.get("source-sessions"))),
        body=body,
    )


def normalize_topic_key(raw: str, title: str, tags: Any) -> str:
    candidates = [raw, *[str(tag) for tag in list_value(tags)], title]
    for candidate in candidates:
        key = canonical_topic_key(candidate)
        if key:
            return key
    return ""


def build_groups(notes: list[EvidenceNote]) -> list[AggregateGroup]:
    buckets: dict[tuple[str, str], list[EvidenceNote]] = {}
    for note in notes:
        project = canonical_project(note.project)
        topic_key = canonical_topic_key(note.topic_key)
        if not topic_key:
            continue
        canonical_note = EvidenceNote(
            path=note.path,
            slug=note.slug,
            title=note.title,
            project=project,
            topic_key=topic_key,
            content_type=note.content_type,
            claim_type=note.claim_type,
            confidence=note.confidence,
            tags=note.tags,
            source_sessions=note.source_sessions,
            body=note.body,
        )
        buckets.setdefault((project, topic_key), []).append(canonical_note)
    groups = []
    for (project, topic_key), members in buckets.items():
        if len(members) < MIN_EVIDENCE_NOTES:
            continue
        groups.append(
            AggregateGroup(
                project=project,
                topic_key=topic_key,
                notes=tuple(sorted(members, key=lambda note: str(note.path))),
            )
        )
    return sorted(groups, key=lambda group: (group.project, group.topic_key))


def select_changed_groups(
    ctx: Context,
    groups: list[AggregateGroup],
    target_bytes: int = DEFAULT_TARGET_BYTES,
) -> tuple[list[AggregateGroup], dict[str, int]]:
    selected: list[AggregateGroup] = []
    total_bytes = 0
    max_items = max(ctx.config.llm.max_items_per_run, 1)
    for group in groups:
        if len(selected) >= max_items:
            break
        size = group_size_bytes(group)
        if selected and total_bytes + size > target_bytes:
            break
        selected.append(group)
        total_bytes += size
        if total_bytes >= target_bytes:
            break
    return selected, {
        "batch_items": len(selected),
        "batch_bytes": total_bytes,
        "batch_target_bytes": target_bytes,
        "batch_max_items": max_items,
    }


def empty_batch_stats(ctx: Context) -> dict[str, int]:
    return {
        "batch_items": 0,
        "batch_bytes": 0,
        "batch_target_bytes": DEFAULT_TARGET_BYTES,
        "batch_max_items": max(ctx.config.llm.max_items_per_run, 1),
    }


def group_key(group: AggregateGroup) -> tuple[str, str]:
    return (group.project, group.topic_key)


def group_size_bytes(group: AggregateGroup) -> int:
    return sum(file_size_bytes(note.path) for note in group.notes)


def is_group_current(vault_dir: Path, group: AggregateGroup) -> bool:
    path = topic_path(vault_dir, group)
    if not path.exists():
        return False
    try:
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    return str(post.get("aggregate-hash") or "") == evidence_hash(group)


def topic_path(vault_dir: Path, group: AggregateGroup) -> Path:
    project_dir = slugify(canonical_project(group.project))
    return vault_dir / "notes" / "projects" / project_dir / TOPIC_DIR_NAME / f"{group.topic_slug}.md"


def read_existing_topic(vault_dir: Path, group: AggregateGroup) -> str:
    path = topic_path(vault_dir, group)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def evidence_hash(group: AggregateGroup) -> str:
    h = hashlib.sha256()
    h.update(group.project.encode("utf-8"))
    h.update(b"\0")
    h.update(group.topic_key.encode("utf-8"))
    for note in sorted(
        group.notes,
        key=lambda item: (
            item.title,
            item.source_sessions,
            hashlib.sha256(item.body.encode("utf-8")).hexdigest(),
        ),
    ):
        h.update(b"\0")
        h.update(note.title.encode("utf-8"))
        h.update(b"\0")
        h.update(",".join(note.source_sessions).encode("utf-8"))
        h.update(b"\0")
        h.update(note.body.encode("utf-8"))
    return h.hexdigest()[:16]


def render_prompt(group: AggregateGroup, existing_topic: str = "") -> str:
    template = Path(__file__).parents[1] / "llm" / "prompts" / "aggregate.txt"
    return (
        template.read_text(encoding="utf-8")
        .replace("{{project}}", group.project)
        .replace("{{topic_key}}", group.topic_key)
        .replace("{{existing_topic_note}}", existing_topic or "(none)")
        .replace("{{evidence_notes}}", render_evidence(group))
    )


def render_evidence(group: AggregateGroup) -> str:
    blocks = []
    for idx, note in enumerate(group.notes, start=1):
        body = note.body[:MAX_BODY_CHARS_PER_NOTE]
        blocks.append(
            "\n".join(
                [
                    f"## Evidence {idx}: {note.title}",
                    f"- path: {note.path.as_posix()}",
                    f"- link: {note.wiki_link}",
                    f"- content_type: {note.content_type}",
                    f"- claim_type: {note.claim_type or ''}",
                    f"- confidence: {note.confidence}",
                    f"- tags: {', '.join(note.tags)}",
                    f"- source_sessions: {', '.join(note.source_sessions)}",
                    "",
                    body,
                ]
            )
        )
    return "\n\n---\n\n".join(blocks)


def write_topic_note(ctx: Context, group: AggregateGroup, payload: AggregatedTopicPayload) -> Path:
    title = payload.title.strip() or group.topic_key
    tags = unique([*payload.tags, *[tag for note in group.notes for tag in note.tags]])
    front = NoteFrontmatter.model_validate(
        {
            "title": title,
            "created": first_created(group),
            "source-sessions": unique(
                [source for note in group.notes for source in note.source_sessions]
            ),
            "host": ctx.config.host,
            "project": group.project,
            "parent": group.topic_link,
            "tags": tags,
            "related": unique([note.wiki_link for note in group.notes]),
            "content-type": "topic",
            "topic-key": group.topic_key,
            "aggregate-hash": evidence_hash(group),
            "evidence-notes": unique([note.wiki_link for note in group.notes]),
            "confidence": normalize_confidence(payload.confidence),
        }
    )
    note = Note(frontmatter=front, body_markdown=normalize_topic_body(payload), slug=group.topic_slug)
    target = topic_path(ctx.vault_dir, group)
    target.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(note.body_markdown, **note.frontmatter.model_dump(by_alias=True))
    target.write_text(frontmatter.dumps(post), encoding="utf-8")
    return target


def normalize_topic_body(payload: AggregatedTopicPayload) -> str:
    body = payload.body_markdown.strip()
    if not body.startswith("#"):
        heading = payload.title.strip() or "Topic"
        body = f"# {heading}\n\n{body}"
    return body + "\n"


def first_created(group: AggregateGroup) -> str:
    for note in group.notes:
        try:
            post = frontmatter.loads(note.path.read_text(encoding="utf-8"))
        except Exception:
            continue
        created = post.get("created")
        if created:
            return str(created)
    return date.today().isoformat()


def update_evidence_parents(group: AggregateGroup, topic_slug: str) -> None:
    topic_link = f"[[{topic_slug}]]"
    for note in group.notes:
        post = frontmatter.loads(note.path.read_text(encoding="utf-8"))
        post["parent"] = topic_link
        related = [str(item) for item in list_value(post.get("related"))]
        if topic_link not in related:
            related.append(topic_link)
        post["related"] = related
        if not post.get("topic-key"):
            post["topic-key"] = group.topic_key
        post["content-type"] = "evidence"
        note.path.write_text(frontmatter.dumps(post), encoding="utf-8")


def register_group_notes(
    ctx: Context,
    group: AggregateGroup,
    topic_target: Path,
    payload: AggregatedTopicPayload,
) -> None:
    ctx.db.register_note(
        topic_target.stem,
        str(topic_target),
        group.project,
        "topic",
        normalize_confidence(payload.confidence),
        word_count(payload.body_markdown),
        first_created(group),
    )
    for note in group.notes:
        ctx.db.register_note(
            note.slug,
            str(note.path),
            note.project,
            note.content_type,
            note.confidence,
            word_count(note.body),
            first_created(AggregateGroup(note.project, note.topic_key, (note,))),
        )


def normalize_confidence(value: str) -> str:
    lowered = value.lower().strip()
    if lowered in {"high", "medium", "low"}:
        return lowered
    return "medium"


def unique(items: list[str] | tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
