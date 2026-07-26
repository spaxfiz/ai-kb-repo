"""Low-frequency note refactor: the LLM decides, then we execute.

Two modes (requirements §8a — content drives structure, never touch archive/):

- ``ai-kb evolve``         scans candidates and writes an audit pair
                           (``<date>.md`` + ``<date>.yaml``) describing what
                           would be done. No changes to notes.
- ``ai-kb evolve --apply`` with ``[llm].enabled``: asks the model to decide
                           split/merge/reorg/none per candidate and executes the
                           high-confidence decisions directly — no manual
                           checkbox. The audit pair is still written as a log.
                           Without LLM it falls back to writing proposals only.

Only ``notes/`` is ever modified; ``archive/`` is never touched.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter
from ruamel.yaml import YAML

from ai_kb.context import Context
from ai_kb.llm.client import call_structured, stderr_progress
from ai_kb.models import RefactorProposal, StageResult
from ai_kb.notes.linkfix import replace_links
from ai_kb.notes.writer import slugify
from ai_kb.sync.git_sync import commit_paths

_yaml = YAML()
_yaml.default_flow_style = False


def run(ctx: Context, apply: bool = False) -> StageResult:
    candidates = scan_candidates(ctx)
    write_audit(ctx, candidates)
    if not apply:
        return StageResult(
            stage="evolve",
            counts={"candidates": len(candidates)},
            message="audit written; run evolve --apply to execute",
        )
    if not ctx.config.llm.enabled:
        return StageResult(
            stage="evolve",
            counts={"candidates": len(candidates), "applied": 0},
            message="LLM disabled; wrote audit only (no auto-apply)",
        )
    return apply_decided(ctx, candidates)


# --------------------------------------------------------------------------- #
# candidate scan + audit log
# --------------------------------------------------------------------------- #


def scan_candidates(ctx: Context) -> list[dict[str, Any]]:
    threshold = ctx.config.evolve.split_word_threshold
    cap = ctx.config.evolve.max_actions_per_run
    rows = ctx.db.query(
        "SELECT slug, path, word_count FROM notes WHERE word_count > ? ORDER BY word_count DESC",
        [threshold],
    )
    return [dict(row) for row in rows[:cap]]


def write_audit(ctx: Context, candidates: list[dict[str, Any]]) -> None:
    proposal_dir = ctx.vault_dir / "meta" / "refactor" / "proposals"
    proposal_dir.mkdir(parents=True, exist_ok=True)
    stamp = date.today().isoformat()
    lines = ["# 笔记演进审计", "", f"候选 {len(candidates)} 条（演进由 LLM 决策，此处仅记录）。", ""]
    for c in candidates:
        lines.append(f"- {c['slug']} — word_count={c['word_count']}")
    if not candidates:
        lines.append("暂无候选。")
    (proposal_dir / f"{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (proposal_dir / f"{stamp}.yaml").open("w", encoding="utf-8") as handle:
        _yaml.dump({"candidates": candidates}, handle)


# --------------------------------------------------------------------------- #
# LLM-decided apply
# --------------------------------------------------------------------------- #


def apply_decided(ctx: Context, candidates: list[dict[str, Any]]) -> StageResult:
    notes_root = ctx.vault_dir / "notes"
    cap = ctx.config.evolve.max_actions_per_run
    applied = 0
    skipped = 0
    failed = 0
    for candidate in candidates:
        if applied >= cap:
            break
        note_path = Path(str(candidate["path"]))
        if not note_path.exists():
            skipped += 1
            continue
        try:
            proposal = decide(ctx, candidate, note_path)
        except Exception as exc:  # one bad LLM call must not sink the batch
            failed += 1
            ctx.logger.warning("evolve_decide_failed", slug=candidate["slug"], error=str(exc))
            continue
        if proposal.action == "none" or proposal.confidence != "high":
            skipped += 1
            continue
        try:
            touched = execute_proposal(notes_root, proposal)
            if touched:
                commit_paths(
                    ctx.vault_dir,
                    touched,
                    f"refactor: {proposal.action} {candidate['slug']}",
                )
                applied += 1
        except Exception as exc:
            failed += 1
            ctx.logger.warning("evolve_apply_failed", slug=candidate["slug"], error=str(exc))
    return StageResult(
        stage="evolve",
        counts={"candidates": len(candidates), "applied": applied, "skipped": skipped, "failed": failed},
    )


def decide(ctx: Context, candidate: dict[str, Any], note_path: Path) -> RefactorProposal:
    body = note_path.read_text(encoding="utf-8")
    context_block = f"slug: {candidate['slug']}\nword_count: {candidate['word_count']}\n\n{body}"
    return llm_propose(ctx, context_block)


def execute_proposal(notes_root: Path, proposal: RefactorProposal) -> list[Path]:
    if proposal.action == "split":
        return execute_split(notes_root, proposal)
    if proposal.action == "merge":
        return execute_merge(notes_root, proposal)
    if proposal.action == "reorg":
        return execute_reorg(notes_root, proposal)
    raise ValueError(f"unknown action: {proposal.action}")


def execute_split(notes_root: Path, proposal: RefactorProposal) -> list[Path]:
    """Split a note into child notes by ``into[].slice`` heading; keep backlinks
    from the original to each child."""
    source = find_note(notes_root, link_slug(proposal.target))
    if source is None or not proposal.into:
        return []
    post = frontmatter.loads(source.read_text(encoding="utf-8"))
    sections = split_by_heading(post.content)

    touched = [source]
    backlinks: list[str] = []
    for spec in proposal.into:
        title = spec.get("title") or "untitled"
        child_slug = slugify(title)
        slice_key = spec.get("slice", "")
        body = sections.get(slice_key.strip(), "")
        child = frontmatter.Post(
            body,
            title=title,
            type="permanent-note",
            status="active",
            created=str(post.metadata.get("created") or date.today().isoformat()),
            parent=post.metadata.get("parent"),
        )
        child_path = source.parent / f"{child_slug}.md"
        child_path.write_text(frontmatter.dumps(child), encoding="utf-8")
        touched.append(child_path)
        backlinks.append(f"- [[{child_slug}]]")

    if proposal.keep_backlink:
        post.content = post.content.rstrip() + "\n\n## 已拆分为\n" + "\n".join(backlinks) + "\n"
        source.write_text(frontmatter.dumps(post), encoding="utf-8")
    return touched


def execute_merge(notes_root: Path, proposal: RefactorProposal) -> list[Path]:
    """Merge sources into the target; leave redirect stubs behind so external
    links never 404."""
    target = find_note(notes_root, link_slug(proposal.target))
    if target is None:
        return []
    target_slug = target.stem
    touched = [target]
    mapping: dict[str, str] = {}
    merged_bodies: list[str] = []
    for link in proposal.affected_links:
        slug = link_slug(link)
        src = find_note(notes_root, slug)
        if src is None or src == target:
            continue
        src_post = frontmatter.loads(src.read_text(encoding="utf-8"))
        merged_bodies.append(f"\n\n## 并入自 {slug}\n\n{src_post.content.strip()}")
        stub = frontmatter.Post(
            f"已并入 [[{target_slug}]]",
            title=str(src_post.metadata.get("title") or slug),
            status="superseded",
        )
        src.write_text(frontmatter.dumps(stub), encoding="utf-8")
        touched.append(src)
        mapping[slug] = target_slug

    if merged_bodies:
        tgt_post = frontmatter.loads(target.read_text(encoding="utf-8"))
        tgt_post.content = tgt_post.content.rstrip() + "".join(merged_bodies) + "\n"
        target.write_text(frontmatter.dumps(tgt_post), encoding="utf-8")

    # Repoint every reference to a merged note at the surviving target, but do
    # not rewrite the redirect stubs we just wrote.
    replace_links(notes_root, mapping)
    return touched


def execute_reorg(notes_root: Path, proposal: RefactorProposal) -> list[Path]:
    """Move the target note to a new project folder named by into[0].title."""
    source = find_note(notes_root, link_slug(proposal.target))
    if source is None or not proposal.into:
        return []
    dest_project = proposal.into[0].get("title", "")
    if not dest_project:
        return []
    dest_dir = notes_root / "projects" / slugify(dest_project)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    if dest == source:
        return []
    source.replace(dest)
    return [source, dest]


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def link_slug(link: str) -> str:
    return link.replace("[[", "").replace("]]", "").strip()


def find_note(notes_root: Path, slug: str) -> Path | None:
    for path in notes_root.rglob(f"{slug}.md"):
        return path
    return None


def split_by_heading(body: str) -> dict[str, str]:
    """Map each ``## heading`` (and its key forms) to the text under it."""
    sections: dict[str, str] = {}
    current_key: str | None = None
    buffer: list[str] = []
    for line in body.splitlines():
        heading = re.match(r"^#{1,6}\s+(.*)$", line)
        if heading:
            if current_key is not None:
                sections[current_key] = "\n".join(buffer).strip()
            current_key = heading.group(1).strip()
            buffer = [line]
        else:
            buffer.append(line)
    if current_key is not None:
        sections[current_key] = "\n".join(buffer).strip()
    # Also index by the full heading line so proposals can reference either form.
    for key in list(sections):
        sections.setdefault(f"## {key}", sections[key])
        sections.setdefault(f"{key} 段落", sections[key])
    return sections


def llm_propose(ctx: Context, candidate_text: str) -> RefactorProposal:
    template = Path(__file__).parents[1] / "llm" / "prompts" / "evolve.txt"
    prompt = template.read_text(encoding="utf-8").replace(
        "{{candidate_notes_with_links}}", candidate_text
    )
    return call_structured(
        ctx.config.llm.evolve_model,
        prompt,
        RefactorProposal,
        ctx.config.llm.temperature,
        ctx.config.llm.max_retries,
        thinking_effort=ctx.config.llm.thinking_effort,
        api_key=ctx.config.llm.api_key,
        api_base=ctx.config.llm.api_base,
        timeout_seconds=ctx.config.llm.timeout_seconds,
        progress=stderr_progress("evolve", ctx.state_dir / "llm-progress.log"),
    )
