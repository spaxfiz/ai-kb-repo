"""Domain whitelist helpers and the active-conclusion context for routing."""

from __future__ import annotations

from ai_kb.config import AppConfig
from ai_kb.v2.entries import STATUS_ACTIVE, Entry, Fold


def enabled_domains(config: AppConfig) -> list[str]:
    return list(config.v2.domains)


def active_summary(entries: list[Entry], folded: Fold, domains: list[str], limit: int = 30) -> str:
    """Per-domain list of active conclusions (id + title) the LLM classifies
    new knowledge against — recall of this context bounds contradiction
    detection, so keep it tight but current."""
    lines: list[str] = []
    for domain in domains:
        scoped = [
            e
            for e in entries
            if e.front.domain == domain and folded.status.get(e.front.id) == STATUS_ACTIVE
        ]
        scoped = sorted(scoped, key=lambda e: e.front.created, reverse=True)[:limit]
        lines.append(f"### {domain}")
        if not scoped:
            lines.append("(暂无结论)")
        for entry in scoped:
            lines.append(f"- {entry.front.id}: {entry.front.title}")
        lines.append("")
    return "\n".join(lines).strip()
