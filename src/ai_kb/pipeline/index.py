"""Generate basic Obsidian index files."""

from __future__ import annotations

from ai_kb.context import Context
from ai_kb.models import StageResult


def run(ctx: Context) -> StageResult:
    moc_dir = ctx.vault_dir / "notes" / "_moc"
    moc_dir.mkdir(parents=True, exist_ok=True)
    dashboard = moc_dir / "_dashboard.md"
    dashboard.write_text(render_dashboard(), encoding="utf-8")
    index = moc_dir / "AI-KB-MOC.md"
    index.write_text(render_index(), encoding="utf-8")
    return StageResult(stage="index", counts={"written": 2})


def render_dashboard() -> str:
    return """---
title: AI Knowledge Base Dashboard
type: moc
---

# AI Knowledge Base Dashboard

```dataviewjs
const statsPath = "meta/stats/stats.json";
const stats = await app.vault.adapter.read(statsPath).then(JSON.parse);
dv.header(2, "规模");
dv.table(["指标", "数值"], [
  ["Conversations", stats.scale.conversations_total],
  ["Notes", stats.scale.notes_total],
  ["Repo MB", stats.scale.repo_size_mb],
]);
dv.header(2, "健康");
dv.table(["指标", "数值"], [
  ["Filter pass rate", stats.pipeline_health.filter_pass_rate],
  ["Pending distill", stats.pipeline_health.pending_distill],
  ["Unclassified", stats.pipeline_health.unclassified_backlog],
]);
```
"""


def render_index() -> str:
    return """---
title: AI 知识库 MOC
type: moc
---

# AI 知识库 MOC

[[知识地图]]

## 项目

```dataview
TABLE project, confidence, created
FROM "notes/projects"
SORT created DESC
```

## 未归类

```dataview
LIST
FROM "notes/_inbox"
SORT created DESC
```
"""
