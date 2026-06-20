"""Normalize note taxonomy and hide low-context fragments from user-facing views."""

from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.context import Context
from ai_kb.models import StageResult
from ai_kb.notes.writer import slugify
from ai_kb.taxonomy import (
    CANONICAL_UNKNOWN_PROJECT,
    canonical_project,
    canonical_topic_key,
    infer_project,
    list_value,
    note_quality,
    word_count,
)

TOPIC_DIR_NAME = "_topics"
EVIDENCE_DIR_NAME = "_evidence"


def run(ctx: Context) -> StageResult:
    notes_root = ctx.vault_dir / "notes"
    if not notes_root.exists():
        return StageResult(stage="curate", counts={"scanned": 0})

    scanned = 0
    moved = 0
    updated = 0
    user_facing = 0
    evidence = 0
    topics = 0
    failed = 0
    errors: list[str] = []

    for path in list(iter_note_paths(notes_root)):
        scanned += 1
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            title = str(post.get("title") or path.stem)
            topic_key = best_topic_key(post, title)
            tags_text = " ".join(str(tag) for tag in list_value(post.get("tags")))
            project_body = f"{post.content}\n{tags_text}"
            project = infer_project(str(post.get("project") or ""), title, project_body, topic_key)
            project = canonical_project(project)
            post["project"] = project
            if topic_key:
                post["topic-key"] = topic_key

            is_topic = str(post.get("content-type") or "") == "topic" or TOPIC_DIR_NAME in path.parts
            if not post.get("content-type"):
                post["content-type"] = "topic" if is_topic else default_content_type(path)
            quality = note_quality(post, path)
            if str(post.get("content-type") or "") == "evidence" and not is_topic:
                post["status"] = "evidence"
                target = evidence_path(ctx.vault_dir, path, project, topic_key)
                evidence += 1
            elif quality.keep_user_facing:
                target = user_facing_path(ctx.vault_dir, path, project, topic_key, is_topic)
                if is_topic:
                    topics += 1
                    post["content-type"] = "topic"
                    if target.exists() and target.resolve() != path.resolve():
                        post["content-type"] = "evidence"
                        post["status"] = "evidence"
                        post["curation-reason"] = "duplicate topic alias retained as evidence"
                        target = evidence_path(ctx.vault_dir, path, project, topic_key)
                        evidence += 1
                    else:
                        user_facing += 1
                else:
                    user_facing += 1
            else:
                post["content-type"] = "evidence"
                post["status"] = "evidence"
                post["curation-reason"] = quality.reason
                target = evidence_path(ctx.vault_dir, path, project, topic_key)
                evidence += 1

            final_target = write_or_move(path, target, post)
            if final_target != path:
                moved += 1
            updated += 1
            register_note(ctx, final_target, post, project)
        except Exception as exc:
            failed += 1
            errors.append(f"{path.name}: {exc}")
            ctx.logger.warning("curate_failed", path=str(path), error=str(exc))

    empty_dirs_removed = remove_empty_dirs(notes_root)
    counts = {
        "scanned": scanned,
        "moved": moved,
        "updated": updated,
        "user_facing": user_facing,
        "evidence": evidence,
        "topics": topics,
        "empty_dirs_removed": empty_dirs_removed,
        "failed": failed,
    }
    return StageResult(stage="curate", ok=failed == 0, counts=counts, message="; ".join(errors[:2]))


def iter_note_paths(notes_root: Path) -> list[Path]:
    roots = [
        notes_root / "projects",
        notes_root / "_inbox",
        notes_root / EVIDENCE_DIR_NAME,
    ]
    paths: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.md")):
            if "_moc" in path.parts:
                continue
            paths.append(path)
    return paths


def best_topic_key(post: frontmatter.Post, title: str) -> str:
    raw_topic = canonical_topic_key(str(post.get("topic-key") or ""))
    if raw_topic:
        return raw_topic
    for tag in list_value(post.get("tags")):
        key = canonical_topic_key(str(tag))
        if key and key not in {"Codex", "Claude"}:
            return key
    candidates = [str(post.get("parent") or ""), title]
    for candidate in candidates:
        key = canonical_topic_key(candidate)
        if key:
            return key
    return ""


def user_facing_path(
    vault_dir: Path,
    source_path: Path,
    project: str,
    topic_key: str,
    is_topic: bool,
) -> Path:
    project_dir = vault_dir / "notes" / "projects" / slugify(project)
    if is_topic:
        topic_slug = slugify(topic_key or source_path.stem)
        return project_dir / TOPIC_DIR_NAME / f"{topic_slug}.md"
    return project_dir / source_path.name


def evidence_path(vault_dir: Path, source_path: Path, project: str, topic_key: str) -> Path:
    project_slug = slugify(project or CANONICAL_UNKNOWN_PROJECT)
    topic_slug = slugify(topic_key or "misc")
    return vault_dir / "notes" / EVIDENCE_DIR_NAME / project_slug / topic_slug / source_path.name


def default_content_type(path: Path) -> str:
    return "evidence" if EVIDENCE_DIR_NAME in path.parts else "concept"


def write_or_move(source: Path, target: Path, post: frontmatter.Post) -> Path:
    if source.resolve() != target.resolve():
        target = unique_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(frontmatter.dumps(post), encoding="utf-8")
    if source.resolve() != target.resolve():
        source.unlink()
    return target


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for idx in range(2, 1000):
        candidate = path.with_name(f"{path.stem}-{idx}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"could not find free filename for {path}")


def register_note(ctx: Context, path: Path, post: frontmatter.Post, project: str) -> None:
    ctx.db.register_note(
        path.stem,
        str(path),
        project,
        str(post.get("content-type") or "concept"),
        str(post.get("confidence") or "medium"),
        word_count(post.content),
        str(post.get("created") or ""),
    )


def remove_empty_dirs(notes_root: Path) -> int:
    removable_roots = [
        notes_root / "projects",
        notes_root / "_inbox",
        notes_root / EVIDENCE_DIR_NAME,
    ]
    removed = 0
    for root in removable_roots:
        if not root.exists():
            continue
        dirs = sorted([item for item in root.rglob("*") if item.is_dir()], key=lambda p: len(p.parts), reverse=True)
        for directory in dirs:
            try:
                directory.rmdir()
                removed += 1
            except OSError:
                continue
    return removed
