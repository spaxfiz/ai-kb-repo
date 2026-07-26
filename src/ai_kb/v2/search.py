"""Hybrid retrieval: BM25 + vector legs fused with Reciprocal Rank Fusion.

Answers carry provenance (conv_id resolved through the manifest, entry file
paths for dossier hits) and dossier hits carry their fold status so disputed
conclusions are flagged inline (R21). When the embedding API is unreachable
the vector leg silently drops away and the FTS leg keeps working (AE6).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from ai_kb.context import Context
from ai_kb.v2 import chunkindex, entries, layout

RRF_K = 60
CANDIDATES = 30
SNIPPET_CHARS = 240


@dataclass(frozen=True)
class SearchHit:
    kind: str  # "conv" | "entry"
    ref_id: str
    snippet: str
    source: str
    score: float
    disputed: bool = False
    title: str = ""


def search(ctx: Context, query: str, limit: int = 8) -> tuple[list[SearchHit], bool]:
    """Returns (hits, degraded). degraded=True when the vector leg was unavailable."""
    index = chunkindex.open_index(ctx)
    try:
        fts_rows = index.fts_search(query, limit=CANDIDATES)
        vec_rows: list[sqlite3.Row] = []
        degraded = False
        if index.use_vec and ctx.config.llm.enabled:
            try:
                embedding = chunkindex.embed_texts(ctx, [query])[0]
                vec_rows = index.vec_search(embedding, limit=CANDIDATES)
            except Exception as exc:
                degraded = True
                ctx.logger.warning("search_vector_degraded", error=str(exc))
        merged = _rrf(fts_rows, vec_rows)[:limit]
    finally:
        index.close()
    return _to_hits(ctx, merged), degraded


def _rrf(
    fts_rows: list[sqlite3.Row], vec_rows: list[sqlite3.Row]
) -> list[tuple[dict[str, Any], float]]:
    scored: dict[int, tuple[dict[str, Any], float]] = {}
    for leg in (fts_rows, vec_rows):
        for rank, row in enumerate(leg):
            chunk_id = int(row["id"])
            record = dict(row)
            previous = scored.get(chunk_id)
            score = (previous[1] if previous else 0.0) + 1.0 / (RRF_K + rank + 1)
            scored[chunk_id] = (record, score)
    return sorted(scored.values(), key=lambda item: -item[1])


def _to_hits(ctx: Context, merged: list[tuple[dict[str, Any], float]]) -> list[SearchHit]:
    manifest = layout.load_manifest(ctx.vault_dir)
    disputed_ids: set[str] = set()
    titles: dict[str, str] = {}
    if any(record["kind"] == "entry" for record, _ in merged):
        loaded, _ = entries.load_entries(ctx.vault_dir)
        verdicts, _ = entries.load_verdicts(ctx.vault_dir)
        folded = entries.fold(loaded, verdicts)
        disputed_ids = folded.disputed_ids()
        titles = {e.front.id: e.front.title for e in loaded}

    seen_refs: set[tuple[str, str]] = set()
    hits: list[SearchHit] = []
    for record, score in merged:
        kind = str(record["kind"])
        ref_id = str(record["ref_id"])
        if (kind, ref_id) in seen_refs:
            continue
        seen_refs.add((kind, ref_id))
        source = str(record["source_path"])
        if kind == "conv":
            row = manifest.get(ref_id)
            if row is not None and row.get("md"):
                source = str(row["md"])
        hits.append(
            SearchHit(
                kind=kind,
                ref_id=ref_id,
                snippet=str(record["text"])[:SNIPPET_CHARS],
                source=source,
                score=score,
                disputed=kind == "entry" and ref_id in disputed_ids,
                title=titles.get(ref_id, ref_id),
            )
        )
    return hits


@dataclass(frozen=True)
class SuspectPair:
    """Two active same-domain conclusions with high vector similarity —
    a candidate contradiction the LLM's relation pass may have missed (R9 盲区)."""

    domain: str
    entry_a: str
    title_a: str
    entry_b: str
    title_b: str
    distance: float


def suspect_conflicts(ctx: Context, max_distance: float = 0.35, limit: int = 10) -> list[SuspectPair]:
    """Pairwise vector proximity among active conclusions per domain. Empty
    when vectors are unavailable — the surface degrades, never blocks."""
    loaded, _ = entries.load_entries(ctx.vault_dir)
    verdicts, _ = entries.load_verdicts(ctx.vault_dir)
    folded = entries.fold(loaded, verdicts)
    active = [e for e in loaded if folded.status.get(e.front.id) == entries.STATUS_ACTIVE]
    if len(active) < 2:
        return []
    by_id = {e.front.id: e for e in active}

    index = chunkindex.open_index(ctx)
    pairs: dict[tuple[str, str], SuspectPair] = {}
    try:
        if not index.use_vec:
            return []
        for entry in active:
            row = index.conn.execute(
                "SELECT c.id, v.embedding FROM chunks AS c "
                "JOIN vec_chunks AS v ON v.rowid = c.id "
                "WHERE c.kind = 'entry' AND c.ref_id = ? AND c.seq = 0",
                [entry.front.id],
            ).fetchone()
            if row is None:
                continue
            neighbors = index.conn.execute(
                "SELECT c.ref_id, v.distance FROM vec_chunks AS v "
                "JOIN chunks AS c ON c.id = v.rowid "
                "WHERE v.embedding MATCH ? AND v.k = ? AND c.kind = 'entry'",
                [row["embedding"], 6],
            )
            for neighbor in neighbors:
                other_id = str(neighbor["ref_id"])
                other = by_id.get(other_id)
                if other is None or other_id == entry.front.id:
                    continue
                if other.front.domain != entry.front.domain:
                    continue
                if float(neighbor["distance"]) > max_distance:
                    continue
                key = tuple(sorted((entry.front.id, other_id)))
                if key in pairs:
                    continue
                pairs[(key[0], key[1])] = SuspectPair(
                    domain=entry.front.domain,
                    entry_a=key[0],
                    title_a=by_id[key[0]].front.title,
                    entry_b=key[1],
                    title_b=by_id[key[1]].front.title,
                    distance=float(neighbor["distance"]),
                )
    finally:
        index.close()
    return sorted(pairs.values(), key=lambda p: p.distance)[:limit]


def synthesize(ctx: Context, query: str, hits: list[SearchHit]) -> str | None:
    """Optional LLM answer with citations. Never raises; None means show raw hits."""
    if not ctx.config.llm.enabled or not hits:
        return None
    from pydantic import BaseModel

    from ai_kb.llm.client import call_structured

    class Answer(BaseModel):
        answer: str

    blocks = []
    for i, hit in enumerate(hits, 1):
        flag = "[有争议]" if hit.disputed else ""
        blocks.append(f"[{i}]{flag} ({hit.kind}:{hit.ref_id})\n{hit.snippet}")
    prompt = (
        "根据以下检索片段回答用户问题。只使用片段中的事实,引用时标注 [n]。"
        "被标记[有争议]的结论必须在回答中说明其待裁决状态。"
        '若片段不足以回答,直说。只输出 JSON:{"answer": "..."}\n\n'
        f"[问题] {query}\n\n[片段]\n" + "\n\n".join(blocks)
    )
    try:
        result = call_structured(
            ctx.config.llm.filter_model,
            prompt,
            Answer,
            ctx.config.llm.temperature,
            ctx.config.llm.max_retries,
            api_key=ctx.config.llm.api_key,
            api_base=ctx.config.llm.api_base,
            timeout_seconds=ctx.config.llm.timeout_seconds,
        )
    except Exception:
        return None
    return result.answer
