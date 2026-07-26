"""Pipeline stage registry.

v2 default chain. The v1 organization layer (filter/index/stats rebound to v2
implementations; distill/classify/curate/aggregate/reframe/evolve retired from
the default chain) keeps its files but is only reachable via ``run --only``
for the LLM stages. ``notes/_moc/`` and ``meta/stats/stats.json`` are frozen
as of v2 — existing files stay, nothing updates them.
"""

from collections.abc import Callable

from ai_kb.context import Context
from ai_kb.models import StageResult
from ai_kb.pipeline import archive, clean, collect, dedupe, redact
from ai_kb.v2 import chunkindex as v2_index
from ai_kb.v2 import ingest as v2_ingest
from ai_kb.v2 import signal as v2_signal
from ai_kb.v2 import stats as v2_stats

StageFn = Callable[[Context], StageResult]

DAILY_STAGES: dict[str, StageFn] = {
    "collect": collect.run,
    "clean": clean.run,
    "redact": redact.run,
    "dedupe": dedupe.run,
    "archive": archive.run,
    "signal": v2_signal.run,
    "index": v2_index.run,
    "ingest": v2_ingest.run,
    "stats": v2_stats.run,
}

__all__ = ["DAILY_STAGES"]
