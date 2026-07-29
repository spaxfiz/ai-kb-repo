"""Dossier rebuild: regenerate one domain's entries solely from cited sources.

Preconditions are loud: every cite must resolve through the manifest — any
dangling conv_id aborts before the vault is touched (AE7). Prior verdicts are
folded into a constraint context so user-superseded conclusions cannot
resurrect as active (the adjudication labor survives the rebuild). Old
entries are archived under ``.rebuilt-<date>/``, never deleted.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from ai_kb.context import Context, RunLock
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.sync.git_sync import commit_paths
from ai_kb.v2 import entries as entries_mod
from ai_kb.v2 import layout
from ai_kb.v2.ingest import IngestPayload, validate_candidate


def run(ctx: Context, domain: str) -> StageResult:
    if not ctx.config.llm.enabled:
        return StageResult(stage="rebuild", ok=False, message="LLM disabled")
    domain = layout.validate_domain(domain)

    lock = RunLock(ctx.state_dir)
    if not lock.acquire():
        return StageResult(stage="rebuild", ok=False, message="another run holds the lock")
    try:
        return _rebuild(ctx, domain)
    finally:
        lock.release()


def _rebuild(ctx: Context, domain: str) -> StageResult:
    loaded, load_errors = entries_mod.load_entries(ctx.vault_dir)
    scoped = [e for e in loaded if e.front.domain == domain]
    if not scoped:
        return StageResult(stage="rebuild", ok=False, message=f"no entries in domain {domain}")
    verdicts, _ = entries_mod.load_verdicts(ctx.vault_dir)
    folded = entries_mod.fold(loaded, verdicts)

    cites = sorted({c for e in scoped for c in e.front.cites})
    manifest = layout.load_manifest(ctx.vault_dir)
    dangling = [c for c in cites if _resolve(ctx.vault_dir, manifest, c) is None]
    if dangling:
        return StageResult(
            stage="rebuild",
            ok=False,
            counts={"dangling": len(dangling)},
            message="dangling cites, vault untouched: " + ", ".join(dangling),
        )

    superseded_titles = [
        e.front.title
        for e in scoped
        if folded.status.get(e.front.id) == entries_mod.STATUS_SUPERSEDED
    ]
    kept_titles = [
        e.front.title
        for e in scoped
        if folded.status.get(e.front.id) == entries_mod.STATUS_ACTIVE
    ]

    from ai_kb.llm.client import call_structured, stderr_progress

    new_paths: list[Path] = []
    generated = 0
    known_ids = {e.front.id for e in loaded}
    for conv_id in cites:
        path = _resolve(ctx.vault_dir, manifest, conv_id)
        assert path is not None  # precheck above
        conv = model_from_json_file(CleanConversation, path)
        prompt = render_prompt(domain, conv, superseded_titles, kept_titles)
        payload = call_structured(
            ctx.config.llm.distill_model,
            prompt,
            IngestPayload,
            ctx.config.llm.temperature,
            ctx.config.llm.max_retries,
            thinking_effort=ctx.config.llm.thinking_effort,
            api_key=ctx.config.llm.api_key,
            api_base=ctx.config.llm.api_base,
            timeout_seconds=ctx.config.llm.timeout_seconds,
            progress=stderr_progress(f"rebuild {domain}/{conv_id}", ctx.state_dir / "llm-progress.log"),
        )
        for candidate in payload.entries:
            candidate.domain = domain
            candidate.relation = "new"
            if validate_candidate(candidate, [domain], known_ids):
                continue
            if _matches_any(candidate.title, superseded_titles):
                ctx.logger.warning(
                    "rebuild_blocked_resurrection", domain=domain, title=candidate.title
                )
                continue
            new_path = entries_mod.write_entry(
                ctx.vault_dir,
                host=ctx.config.host,
                domain=domain,
                kind=candidate.kind,
                title=candidate.title,
                body=candidate.body,
                cites=[conv.id],
                relation="new",
                hashes=[conv.content_hash],
            )
            new_paths.append(new_path)
            generated += 1

    # Archive the previous generation only after new entries are written.
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    retired_dir = layout.entries_dir(ctx.vault_dir, domain) / f".rebuilt-{stamp}"
    retired_dir.mkdir(parents=True, exist_ok=True)
    moved: list[Path] = []
    for entry in scoped:
        target = retired_dir / entry.path.name
        entry.path.rename(target)
        moved.append(target)
        moved.append(entry.path)

    commit_paths(
        ctx.vault_dir,
        [*new_paths, *moved, retired_dir],
        f"v2: rebuild {domain} ({generated} entries, {len(scoped)} retired)",
    )
    counts = {
        "sources": len(cites),
        "generated": generated,
        "retired": len(scoped),
        "load_errors": len(load_errors),
    }
    return StageResult(stage="rebuild", counts=counts)


def _resolve(vault: Path, manifest: dict[str, dict[str, object]], conv_id: str) -> Path | None:
    record = manifest.get(conv_id)
    if record is None:
        return None
    path = vault / str(record.get("json") or "")
    return path if path.exists() else None


def _matches_any(title: str, blocked: list[str]) -> bool:
    normalized = _norm(title)
    return any(_norm(b) == normalized for b in blocked if b.strip())


def _norm(text: str) -> str:
    return re.sub(r"[\s,。;;,.]+", "", text.casefold())


def render_prompt(
    domain: str, conv: CleanConversation, superseded: list[str], kept: list[str]
) -> str:
    template = Path(__file__).parent / "prompts" / "rebuild.txt"
    conversation = "\n\n".join(f"{m.role.value}: {m.text}" for m in conv.messages)
    return (
        template.read_text(encoding="utf-8")
        .replace("{{domain}}", domain)
        .replace("{{superseded}}", "\n".join(f"- {t}" for t in superseded) or "(无)")
        .replace("{{kept}}", "\n".join(f"- {t}" for t in kept) or "(无)")
        .replace("{{conv_id}}", conv.id)
        .replace("{{conversation}}", conversation[:60_000])
    )
