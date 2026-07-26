"""Ingest: signal-passed conversations become dossier entries.

The LLM only proposes JSON payloads; writing files and committing is code's
job (A3 boundary). Append is the default; contradictions land in the queue,
never as silent rewrites. Unroutable-but-signal conversations go to triage so
they never vanish (R22). Each entry is its own git commit (R12).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from ai_kb.context import Context
from ai_kb.llm.client import call_structured, stderr_progress
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.sync.git_sync import commit_paths
from ai_kb.v2 import domains as domains_mod
from ai_kb.v2 import entries as entries_mod

MAX_CONV_CHARS = 60_000


class EntryPayload(BaseModel):
    domain: str
    kind: str
    relation: str = "new"
    targets: list[str] = Field(default_factory=list)
    title: str
    body: str


class IngestPayload(BaseModel):
    entries: list[EntryPayload] = Field(default_factory=list)
    unroutable: str = ""


def run(ctx: Context) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="ingest", counts={"skipped": 0}, message="LLM disabled")

    enabled = domains_mod.enabled_domains(ctx.config)
    loaded, load_errors = entries_mod.load_entries(ctx.vault_dir)
    verdicts, _ = entries_mod.load_verdicts(ctx.vault_dir)
    folded = entries_mod.fold(loaded, verdicts)
    known_ids = {e.front.id for e in loaded}
    known_hashes = {h for e in loaded for h in e.front.hashes}

    written = 0
    triaged = 0
    dup_skipped = 0
    processed = 0
    failed = 0
    errors: list[str] = list(load_errors[:1])

    pending = ctx.db.conversations_needing_ingest()[: ctx.config.llm.max_items_per_run]
    for row in pending:
        conv = model_from_json_file(CleanConversation, Path(str(row["redacted_path"])))
        processed += 1
        if conv.content_hash in known_hashes:
            # Another host already ingested identical content (e.g. the same
            # web export dropped on both machines): archive only, no twin entry.
            ctx.db.mark_ingested(conv.id, 0)
            dup_skipped += 1
            continue
        try:
            payload = call_structured(
                ctx.config.llm.distill_model,
                render_prompt(ctx, conv, loaded, folded, enabled),
                IngestPayload,
                ctx.config.llm.temperature,
                ctx.config.llm.max_retries,
                thinking_effort=ctx.config.llm.thinking_effort,
                api_key=ctx.config.llm.api_key,
                api_base=ctx.config.llm.api_base,
                timeout_seconds=ctx.config.llm.timeout_seconds,
                progress=stderr_progress(f"ingest {conv.id}", ctx.state_dir / "llm-progress.log"),
            )
        except Exception as exc:
            failed += 1
            errors.append(f"{conv.id}: {exc}")
            ctx.logger.warning("ingest_failed", conv_id=conv.id, error=str(exc))
            continue

        wrote_any = False
        for candidate in payload.entries:
            problem = validate_candidate(candidate, enabled, known_ids)
            if problem:
                ctx.logger.warning("ingest_rejected", conv_id=conv.id, reason=problem)
                continue
            path = entries_mod.write_entry(
                ctx.vault_dir,
                host=ctx.config.host,
                domain=candidate.domain,
                kind=candidate.kind,
                title=candidate.title,
                body=candidate.body,
                cites=[conv.id],
                relation=candidate.relation,
                targets=[t for t in candidate.targets if t in known_ids],
                hashes=[conv.content_hash],
            )
            commit_paths(ctx.vault_dir, [path], f"v2: entry {path.stem} ({candidate.domain})")
            known_ids.add(path.stem)
            written += 1
            wrote_any = True
        if not wrote_any and payload.unroutable:
            ctx.db.record_triage(conv.id, payload.unroutable[:200])
            triaged += 1
        known_hashes.add(conv.content_hash)
        ctx.db.mark_ingested(conv.id, len(payload.entries))

    remaining = len(ctx.db.conversations_needing_ingest())
    counts = {
        "written": written,
        "triaged": triaged,
        "dup_skipped": dup_skipped,
        "processed": processed,
        "failed": failed,
        "remaining": remaining,
    }
    return StageResult(stage="ingest", ok=failed == 0, counts=counts, message="; ".join(errors[:2]))


def validate_candidate(
    candidate: EntryPayload, enabled: list[str], known_ids: set[str]
) -> str | None:
    if candidate.domain not in enabled:
        return f"domain not enabled: {candidate.domain}"
    if candidate.kind not in {"decision", "howto", "pitfall", "fact", "preference", "snippet"}:
        return f"invalid kind: {candidate.kind}"
    if candidate.relation not in {"new", "supports", "contradicts", "supersedes"}:
        return f"invalid relation: {candidate.relation}"
    if candidate.relation in {"contradicts", "supersedes"} and not any(
        t in known_ids for t in candidate.targets
    ):
        return "relation requires an existing target"
    if not candidate.title.strip() or not candidate.body.strip():
        return "empty title or body"
    return None


def render_prompt(
    ctx: Context,
    conv: CleanConversation,
    loaded: list[entries_mod.Entry],
    folded: entries_mod.Fold,
    enabled: list[str],
) -> str:
    template = Path(__file__).parent / "prompts" / "ingest.txt"
    conversation = "\n\n".join(f"{m.role.value}: {m.text}" for m in conv.messages)
    return (
        template.read_text(encoding="utf-8")
        .replace("{{domains}}", "\n".join(f"- {d}" for d in enabled))
        .replace("{{active_summary}}", domains_mod.active_summary(loaded, folded, enabled))
        .replace("{{conv_id}}", conv.id)
        .replace("{{conversation}}", conversation[:MAX_CONV_CHARS])
    )
