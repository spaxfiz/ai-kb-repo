---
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
