"""LLM note classification stage."""

from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.context import Context
from ai_kb.llm.client import call_structured, stderr_progress
from ai_kb.models import ClassificationDecision, StageResult
from ai_kb.notes.writer import slugify, word_count
from ai_kb.pipeline.batching import DEFAULT_CLASSIFY_TARGET_BYTES, pick_batch
from ai_kb.taxonomy import canonical_topic_key, infer_project


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="classify", counts={"skipped": 0}, message="LLM disabled")

    classified = 0
    inbox = ctx.vault_dir / "notes" / "_inbox"
    if not inbox.exists():
        return StageResult(stage="classify", counts={"classified": 0})
    failed = 0
    processed = 0
    batches = 0
    seen: set[str] = set()
    errors: list[str] = []
    while True:
        pending_paths = [path for path in sorted(inbox.glob("*.md")) if str(path) not in seen]
        if not pending_paths:
            break
        paths, _batch_stats = pick_batch(
            pending_paths,
            lambda path: path,
            target_bytes=DEFAULT_CLASSIFY_TARGET_BYTES,
            max_items=ctx.config.llm.max_items_per_run,
        )
        if not paths:
            break
        batches += 1
        for path in paths:
            seen.add(str(path))
            processed += 1
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            title = str(post.get("title") or path.stem)
            prompt = render_prompt(ctx, title, post.content)
            try:
                decision = call_structured(
                    ctx.config.llm.classify_model,
                    prompt,
                    ClassificationDecision,
                    ctx.config.llm.temperature,
                    ctx.config.llm.max_retries,
                    thinking_effort=ctx.config.llm.thinking_effort,
                    api_key=ctx.config.llm.api_key,
                    api_base=ctx.config.llm.api_base,
                    timeout_seconds=ctx.config.llm.timeout_seconds,
                    progress=stderr_progress(
                        f"classify {path.name}", ctx.state_dir / "llm-progress.log"
                    ),
                )
            except Exception as exc:
                failed += 1
                errors.append(f"{path.name}: {exc}")
                ctx.logger.warning("classify_failed", path=str(path), error=str(exc))
                continue
            topic_key = canonical_topic_key(str(post.get("topic-key") or ""))
            if not topic_key and decision.topics:
                topic_key = canonical_topic_key(str(decision.topics[0]))
            project = infer_project(decision.project, title, post.content, topic_key)
            post["project"] = project
            post["parent"] = decision.parent
            post["tags"] = decision.topics
            if topic_key:
                post["topic-key"] = topic_key
            post["confidence"] = decision.confidence
            target_dir = ctx.vault_dir / "notes" / "projects" / slugify(project)
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / path.name
            target.write_text(frontmatter.dumps(post), encoding="utf-8")
            path.unlink()
            ctx.db.register_note(
                path.stem,
                str(target),
                project,
                str(post.get("content-type") or "concept"),
                decision.confidence,
                word_count(post.content),
                str(post.get("created") or ""),
            )
            classified += 1
    counts = {
        "classified": classified,
        "failed": failed,
        "processed": processed,
        "remaining": sum(1 for _ in inbox.glob("*.md")),
        "batches": batches,
    }
    return StageResult(stage="classify", ok=failed == 0, counts=counts, message="; ".join(errors[:2]))


def render_prompt(ctx: Context, title: str, body: str) -> str:
    template = Path(__file__).parents[1] / "llm" / "prompts" / "classify.txt"
    registry = ctx.vault_dir / "meta" / "project-registry.yaml"
    known = registry.read_text(encoding="utf-8") if registry.exists() else "[]"
    return (
        template.read_text(encoding="utf-8")
        .replace("{{known_projects_list}}", known)
        .replace("{{note_title_and_body}}", f"# {title}\n\n{body}")
    )
