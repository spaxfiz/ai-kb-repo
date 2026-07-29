"""Per-host activity stats: deterministic recompute from the archive (R2).

Each host writes only its own ``v2/stats/<host>.json`` (disjoint writes);
the dashboard merges all hosts at read time. Stats cover *all* archived
conversations — engineering included — independent of signal gating (R15).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_kb.context import Context
from ai_kb.models import CleanConversation, StageResult, model_from_json_file
from ai_kb.v2 import layout


def run(ctx: Context) -> StageResult:
    stats = build_stats(ctx.vault_dir, ctx.config.host)
    path = layout.stats_path(ctx.vault_dir, ctx.config.host)
    layout.atomic_write(path, json.dumps(stats, ensure_ascii=False, indent=1, sort_keys=True))
    return StageResult(
        stage="stats",
        counts={"conversations": int(stats["totals"]["conversations"])},
    )


def build_stats(vault: Path, host: str) -> dict[str, Any]:
    """Deterministic aggregate of this host's archived conversations."""
    days: dict[str, dict[str, int]] = {}
    total = 0
    messages = 0
    archive_root = vault / "archive"
    if archive_root.exists():
        for json_path in sorted(archive_root.rglob("*.json")):
            try:
                conv = model_from_json_file(CleanConversation, json_path)
            except Exception:
                continue
            if conv.host != host:
                continue
            stamp = conv.started_at or conv.ended_at
            day = stamp.date().isoformat() if stamp else "unknown"
            bucket = days.setdefault(day, {})
            bucket[conv.source.value] = bucket.get(conv.source.value, 0) + 1
            total += 1
            messages += conv.message_count
    return {
        "host": host,
        "days": days,
        "totals": {"conversations": total, "messages": messages},
        "generated_at": datetime.now(UTC).isoformat(),
    }


def merged_days(vault: Path) -> dict[str, dict[str, int]]:
    """day -> source -> count across every host's stats file."""
    merged: dict[str, dict[str, int]] = {}
    stats_root = layout.stats_dir(vault)
    if not stats_root.exists():
        return merged
    for file in sorted(stats_root.glob("*.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for day, sources in dict(data.get("days") or {}).items():
            bucket = merged.setdefault(str(day), {})
            for source, count in dict(sources).items():
                bucket[str(source)] = bucket.get(str(source), 0) + int(count)
    return merged


def period_slice(
    days: dict[str, dict[str, int]], start: str, end: str
) -> dict[str, dict[str, int]]:
    return {day: v for day, v in days.items() if start <= day <= end}
