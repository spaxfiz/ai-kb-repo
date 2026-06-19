"""Generate low-frequency note refactor proposals."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ai_kb.context import Context
from ai_kb.llm.client import call_structured
from ai_kb.models import RefactorProposal, StageResult


class ProposalList(RefactorProposal):
    pass


def run(ctx: Context, apply: bool = False) -> StageResult:
    if apply:
        return StageResult(stage="evolve", counts={"applied": 0}, message="Apply is scaffolded")
    candidates = ctx.db.query(
        "SELECT slug, path, word_count FROM notes WHERE word_count > ? ORDER BY word_count DESC",
        [ctx.config.evolve.split_word_threshold],
    )
    target = ctx.vault_dir / "meta" / "refactor" / "proposals" / f"{date.today().isoformat()}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# 笔记演进提案", ""]
    if not candidates:
        lines.append("暂无候选。")
    else:
        for row in candidates[: ctx.config.evolve.max_actions_per_run]:
            lines.extend(
                [
                    "- [ ]",
                    "  action: split",
                    "  confidence: medium",
                    f'  reason: "word_count={row["word_count"]} exceeds threshold"',
                    f'  target: "[[{row["slug"]}]]"',
                    "  into: []",
                    "  keep_backlink: true",
                    "  affected_links: []",
                ]
            )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return StageResult(stage="evolve", counts={"proposals": 1, "candidates": len(candidates)})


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
    )
