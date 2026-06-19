"""Generate stats.json for the Obsidian dashboard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ai_kb.context import Context
from ai_kb.models import (
    CostStats,
    EvolutionStats,
    KnowledgeQuality,
    PipelineHealth,
    SourceScale,
    StageResult,
    Stats,
    TrendStats,
)


def run(ctx: Context) -> StageResult:
    stats = build_stats(ctx)
    target = ctx.vault_dir / "meta" / "stats" / "stats.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(stats.model_dump_json(indent=2, by_alias=True), encoding="utf-8")
    return StageResult(stage="stats", counts={"written": 1})


def build_stats(ctx: Context) -> Stats:
    conv_total = int(ctx.db.one("SELECT COUNT(*) AS c FROM conversations")["c"])
    notes_total = int(ctx.db.one("SELECT COUNT(*) AS c FROM notes")["c"])
    by_source = {
        str(row["source"]): int(row["c"])
        for row in ctx.db.query("SELECT source, COUNT(*) AS c FROM conversations GROUP BY source")
    }
    by_host = {
        str(row["host"]): int(row["c"])
        for row in ctx.db.query("SELECT host, COUNT(*) AS c FROM conversations GROUP BY host")
    }
    filtered_total = int(
        ctx.db.one("SELECT COUNT(*) AS c FROM conversations WHERE filtered_keep IS NOT NULL")["c"]
    )
    filter_kept = int(
        ctx.db.one("SELECT COUNT(*) AS c FROM conversations WHERE filtered_keep = 1")["c"]
    )
    pending_distill = int(
        ctx.db.one(
            "SELECT COUNT(*) AS c FROM conversations WHERE filtered_keep = 1 AND distilled = 0"
        )["c"]
    )
    unclassified = int(
        ctx.db.one(
            "SELECT COUNT(*) AS c FROM notes WHERE project IS NULL OR project LIKE '%未归类%'"
        )["c"]
    )
    redaction_hits = {
        str(row["kind"]): int(row["c"])
        for row in ctx.db.query("SELECT kind, COUNT(*) AS c FROM redaction_hits GROUP BY kind")
    }
    per_host_runs = {}
    for row in ctx.db.query(
        """
        SELECT host, MAX(ended_at) AS last_success_at,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS parse_failures
        FROM runs
        GROUP BY host
        """
    ):
        per_host_runs[str(row["host"])] = {
            "last_success_at": row["last_success_at"],
            "parse_failures": int(row["parse_failures"] or 0),
        }
    notes_by_project = {
        str(row["project"] or "未归类"): int(row["c"])
        for row in ctx.db.query("SELECT project, COUNT(*) AS c FROM notes GROUP BY project")
    }
    by_content_type = {
        str(row["content_type"] or "concept"): int(row["c"])
        for row in ctx.db.query(
            "SELECT content_type, COUNT(*) AS c FROM notes GROUP BY content_type"
        )
    }
    low_confidence = int(
        ctx.db.one("SELECT COUNT(*) AS c FROM notes WHERE confidence = 'low'")["c"]
    )
    split_candidates = int(
        ctx.db.one(
            "SELECT COUNT(*) AS c FROM notes WHERE word_count > ?",
            [ctx.config.evolve.split_word_threshold],
        )["c"]
    )
    return Stats(
        generated_at=datetime.now().astimezone(),
        scale=SourceScale(
            conversations_total=conv_total,
            notes_total=notes_total,
            by_source=by_source,
            by_host=by_host,
            repo_size_mb=repo_size_mb(ctx.vault_dir),
        ),
        pipeline_health=PipelineHealth(
            filter_pass_rate=(filter_kept / filtered_total) if filtered_total else 0.0,
            distill_yield=(notes_total / filter_kept) if filter_kept else 0.0,
            unclassified_backlog=unclassified,
            pending_distill=pending_distill,
            redaction_hits_by_type=redaction_hits,
            per_host_runs=per_host_runs,
        ),
        knowledge_quality=KnowledgeQuality(
            notes_by_project=notes_by_project,
            by_content_type=by_content_type,
            low_confidence_notes=low_confidence,
        ),
        evolution=EvolutionStats(split_candidates=split_candidates),
        cost=CostStats(),
        trend=TrendStats(
            daily=[
                {
                    "date": datetime.now().date().isoformat(),
                    "conversations_total": conv_total,
                    "notes_total": notes_total,
                    "unclassified_backlog": unclassified,
                }
            ]
        ),
    )


def repo_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
    return round(total / 1024 / 1024, 3)
