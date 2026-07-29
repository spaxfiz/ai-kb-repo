"""Data contracts shared by pipeline stages."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Source(StrEnum):
    claude_code = "claude-code"
    claude_cowork = "claude-cowork"
    codex = "codex"
    codex_desktop = "codex-desktop"
    vscode_claude = "vscode-claude"
    web_claude = "web-claude"
    web_chatgpt = "web-chatgpt"


class Role(StrEnum):
    user = "user"
    assistant = "assistant"
    tool = "tool"


class Message(BaseModel):
    role: Role
    text: str
    ts: datetime | None = None
    tool_name: str | None = None


class RawConversation(BaseModel):
    id: str
    source: Source
    host: str
    model: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    project_hint: str | None = None
    raw_messages: list[dict[str, Any]]
    source_path: str


class CleanConversation(BaseModel):
    id: str
    source: Source
    host: str
    model: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    project_hint: str | None = None
    messages: list[Message]
    content_hash: str
    redacted: bool = False
    message_count: int = 0
    token_estimate: int = 0


class NoteFrontmatter(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str
    type: str = "permanent-note"
    status: str = "active"
    created: str
    source_sessions: list[str] = Field(default_factory=list, alias="source-sessions")
    source_type: str = Field(default="ai-conversation", alias="source-type")
    host: str | None = None
    project: str | None = None
    parent: str | None = None
    tags: list[str] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    conflicts_with: list[str] = Field(default_factory=list, alias="conflicts-with")
    content_type: str = Field(default="concept", alias="content-type")
    topic_key: str | None = Field(default=None, alias="topic-key")
    claim_type: str | None = Field(default=None, alias="claim-type")
    knowledge_kind: str | None = Field(default=None, alias="knowledge-kind")
    subjects: list[str] = Field(default_factory=list)
    contexts: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    taxonomy_version: int | None = Field(default=None, alias="taxonomy-version")
    aggregate_hash: str | None = Field(default=None, alias="aggregate-hash")
    evidence_notes: list[str] = Field(default_factory=list, alias="evidence-notes")
    confidence: str = "medium"


class Note(BaseModel):
    frontmatter: NoteFrontmatter
    body_markdown: str
    slug: str
    rel_path: str | None = None


class RedactionHit(BaseModel):
    kind: str
    placeholder: str
    value_hash: str
    location: str
    secret_value: str | None = None


class FilterDecision(BaseModel):
    keep: bool
    reason: str
    rough_topics: list[str] = Field(default_factory=list)


class ClassificationDecision(BaseModel):
    project: str
    parent: str
    topics: list[str] = Field(default_factory=list)
    confidence: str = "medium"
    reason: str = ""


class RefactorProposal(BaseModel):
    action: str
    confidence: str
    reason: str
    target: str
    into: list[dict[str, str]] = Field(default_factory=list)
    keep_backlink: bool = True
    affected_links: list[str] = Field(default_factory=list)


class EntryKind(StrEnum):
    decision = "decision"
    howto = "howto"
    pitfall = "pitfall"
    fact = "fact"
    preference = "preference"
    snippet = "snippet"


class EntryRelation(StrEnum):
    new = "new"
    supports = "supports"
    contradicts = "contradicts"
    supersedes = "supersedes"


class EntryFrontmatter(BaseModel):
    id: str
    host: str
    domain: str
    kind: EntryKind
    relation: EntryRelation = EntryRelation.new
    targets: list[str] = Field(default_factory=list)
    cites: list[str] = Field(min_length=1)  # R8: no entry without provenance
    hashes: list[str] = Field(default_factory=list)  # content hashes of cited convs (cross-host dedupe)
    created: str
    title: str
    status: str | None = None  # manual override is a first-class write path (R23)


class VerdictDecision(StrEnum):
    keep = "keep"
    supersede = "supersede"
    dismiss = "dismiss"


class VerdictFrontmatter(BaseModel):
    id: str
    host: str
    decision: VerdictDecision
    keep: list[str] = Field(default_factory=list)
    supersede: list[str] = Field(default_factory=list)
    created: str
    note: str = ""


class StageResult(BaseModel):
    stage: str
    ok: bool = True
    counts: dict[str, int] = Field(default_factory=dict)
    message: str = ""


class SourceScale(BaseModel):
    conversations_total: int = 0
    notes_total: int = 0
    by_source: dict[str, int] = Field(default_factory=dict)
    by_host: dict[str, int] = Field(default_factory=dict)
    repo_size_mb: float = 0.0


class PipelineHealth(BaseModel):
    filter_pass_rate: float = 0.0
    distill_yield: float = 0.0
    unclassified_backlog: int = 0
    pending_distill: int = 0
    distill_lag_hours_p50: float = 0.0
    redaction_hits_by_type: dict[str, int] = Field(default_factory=dict)
    per_host_runs: dict[str, dict[str, Any]] = Field(default_factory=dict)


class KnowledgeQuality(BaseModel):
    notes_by_project: dict[str, int] = Field(default_factory=dict)
    orphan_notes: int = 0
    avg_link_density: float = 0.0
    by_content_type: dict[str, int] = Field(default_factory=dict)
    low_confidence_notes: int = 0


class EvolutionStats(BaseModel):
    split_candidates: int = 0
    merge_candidates: int = 0
    open_proposals: int = 0


class CostStats(BaseModel):
    llm_tokens_today: dict[str, int] = Field(
        default_factory=lambda: {"distill": 0, "classify": 0, "evolve": 0}
    )
    llm_cost_usd_today: float = 0.0
    llm_cost_usd_mtd: float = 0.0


class TrendStats(BaseModel):
    note: str = "Pipeline-generated daily snapshots."
    daily: list[dict[str, Any]] = Field(default_factory=list)


class Stats(BaseModel):
    generated_at: datetime
    schema_version: int = 1
    scale: SourceScale = Field(default_factory=SourceScale)
    pipeline_health: PipelineHealth = Field(default_factory=PipelineHealth)
    knowledge_quality: KnowledgeQuality = Field(default_factory=KnowledgeQuality)
    evolution: EvolutionStats = Field(default_factory=EvolutionStats)
    cost: CostStats = Field(default_factory=CostStats)
    trend: TrendStats = Field(default_factory=TrendStats)


def model_to_json_file(model: BaseModel, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model.model_dump_json(indent=2, by_alias=True), encoding="utf-8")


def model_from_json_file[T: BaseModel](model_type: type[T], path: Path) -> T:
    return model_type.model_validate_json(path.read_text(encoding="utf-8"))
