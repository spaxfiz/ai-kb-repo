"""Pipeline stage registry."""

from collections.abc import Callable

from ai_kb.context import Context
from ai_kb.models import StageResult
from ai_kb.pipeline import archive, clean, collect, dedupe, filter, index, redact, stats

StageFn = Callable[[Context], StageResult]

DAILY_STAGES: dict[str, StageFn] = {
    "collect": collect.run,
    "clean": clean.run,
    "redact": redact.run,
    "dedupe": dedupe.run,
    "archive": archive.run,
    "filter": filter.run,
    "index": index.run,
    "stats": stats.run,
}

__all__ = ["DAILY_STAGES"]
