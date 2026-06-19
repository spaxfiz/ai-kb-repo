---
title: AI 知识库 MOC
type: moc
---

# AI 知识库 MOC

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
