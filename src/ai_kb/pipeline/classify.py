"""LLM note classification stage."""

from __future__ import annotations

from pathlib import Path

import frontmatter

from ai_kb.context import Context
from ai_kb.llm.client import call_structured
from ai_kb.models import ClassificationDecision, StageResult
from ai_kb.notes.writer import slugify, word_count


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="classify", counts={"skipped": 0}, message="LLM disabled")

    classified = 0
    inbox = ctx.vault_dir / "notes" / "_inbox"
    if not inbox.exists():
        return StageResult(stage="classify", counts={"classified": 0})
    for path in inbox.glob("*.md"):
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
        prompt = render_prompt(ctx, str(post.get("title") or path.stem), post.content)
        decision = call_structured(
            ctx.config.llm.classify_model,
            prompt,
            ClassificationDecision,
            ctx.config.llm.temperature,
            ctx.config.llm.max_retries,
        )
        post["project"] = decision.project
        post["parent"] = decision.parent
        post["tags"] = decision.topics
        post["confidence"] = decision.confidence
        target_dir = ctx.vault_dir / "notes" / "projects" / slugify(decision.project)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / path.name
        target.write_text(frontmatter.dumps(post), encoding="utf-8")
        path.unlink()
        ctx.db.register_note(
            path.stem,
            str(target),
            decision.project,
            str(post.get("content-type") or "concept"),
            decision.confidence,
            word_count(post.content),
            str(post.get("created") or ""),
        )
        classified += 1
    return StageResult(stage="classify", counts={"classified": classified})


def render_prompt(ctx: Context, title: str, body: str) -> str:
    template = Path(__file__).parents[1] / "llm" / "prompts" / "classify.txt"
    registry = ctx.vault_dir / "meta" / "project-registry.yaml"
    known = registry.read_text(encoding="utf-8") if registry.exists() else "[]"
    return (
        template.read_text(encoding="utf-8")
        .replace("{{known_projects_list}}", known)
        .replace("{{note_title_and_body}}", f"# {title}\n\n{body}")
    )
