# AI Conversation Knowledge Base Pipeline

`ai-kb` is a local Python CLI for turning scattered AI conversation traces into a private Git-backed Obsidian knowledge base.

It runs on each machine independently, cleans and redacts local conversations, writes safe artifacts into a shared knowledge-base Git repository, and leaves local-only state outside Git.

## What This Repo Contains

- Code repo: this project, the `ai-kb` CLI implementation.
- Data repo: a separate private Git repository used as the Obsidian vault.
- Local state: SQLite, staging files, and redaction maps under `local_state_dir`; never commit these.

## First-Time Setup

One command does the whole cold start — venv, deps, config (defaults for
everything except LLM), the secret-scan hook, and a daily scheduled task. It
prompts only for your vault path.

```powershell
bootstrap.bat
```

```sh
sh bootstrap.sh        # macOS / Linux
```

Prefer to do it by hand? The equivalent steps:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m ai_kb.cli setup          # config + probe paths
.venv\Scripts\python -m ai_kb.cli schedule       # daily task (idempotent)
```

`setup` copies the right example config for your OS to `config.local.toml` and
prints each source path with whether it resolved. On macOS it picks
`config.example.macos.toml` automatically.

Then read these in order:

1. [Quickstart](docs/quickstart.md)
2. [First-Time Setup](docs/first-time-setup.md)
3. [Knowledge Repo Setup](docs/knowledge-repo-setup.md)
4. [Multi-Host Usage](docs/multi-host-usage.md)
5. [Project Structure](docs/project-structure.md)
6. [Pipeline Flow](docs/pipeline-flow.md)
7. [Testing](docs/testing.md)

## 工作流程 (How It Works)

系统围绕一个原则设计:**归档一切,只蒸馏有信号的,一切派生物可重建**。

```mermaid
flowchart LR
  subgraph daily [每日自动 · 定时任务无人值守]
    A[采集本机 AI 对话轨迹] --> B[清洗 + 本地脱敏]
    B --> C[(archive/ 全量归档<br/>ground truth 不可变)]
    C --> D[本地混合索引<br/>FTS5 + 向量]
    C --> E{信号过滤<br/>默认丢弃}
    E -->|纠偏/调试闭环/高投入/重复| F[LLM 入档 → v2/entries/<br/>矛盾进待裁决队列]
    E -->|九成对话| C
  end
  D --> G[ai-kb ask<br/>随时模糊提问]
  F --> G
  F --> H[ai-kb review<br/>月度可视化回顾]
  D -.活动统计.-> H
```

**1. 每日,无感。** 定时任务跑 `run`:采集本机 Claude Code / Codex / web 导出轨迹,清洗脱敏后全量归档进私有 vault(密钥在本机就被打码,还原映射永不出机器),然后增量更新本地检索索引。九成对话到此为止——只有带结构信号的对话(你纠正过 AI、一场调试收敛了、投入了很多轮、同一件事问了第二遍)才值得花 LLM 钱,被蒸馏成带**逐字锚点和出处**的领域档案条目。与既有结论矛盾的新知识不会覆盖旧结论,而是双方并列进待裁决队列。

**2. 随时,提问。** `ai-kb ask "我之前对转债溢价的看法"`——不需要记得精确关键字,混合检索(中文分词兜底 + 语义向量)同时查原始归档和领域档案,答案带出处链接;有未裁决矛盾的结论会内联标记"有争议"。embedding API 挂了自动降级为关键词检索,照常可用。

**3. 每月,十分钟回顾。** `ai-kb review` 打开本地 dashboard(只绑 127.0.0.1):这个月用 AI 做了什么(全领域活动分布,含工程)、各领域档案新增了什么结论、待裁决的矛盾(一键裁决)、疑似冲突候选(向量相似度找出 LLM 漏判的矛盾)、还有有信号但没归进任何领域的对话。**质检动作寄生在回顾里,不是额外负担。**

**4. 档案劣化时,重建而非修复。** 每条结论强制带源对话 id,`ai-kb rebuild 投资` 仅凭引用的原始对话重新生成整份档案——你做过的裁决作为约束注入,被否决的结论不会复活。归档是 ground truth,所以任何派生层(索引、档案、统计)搞坏了都能推倒重来。

**5. 多主机天然协同。** 每台机器只采集本机轨迹、写自己的文件(`<host>-<ulid>` 命名,永不冲突),经共享私有 Git vault 汇合;每台机器对**全部主机**的归档建本地索引,所以在 Mac 上能搜到 Windows 上的对话。索引和脱敏映射属于本机,永不入 Git。

## Commands

The surface is intentionally small:

```powershell
.venv\Scripts\python -m ai_kb.cli setup          # create config + probe paths
.venv\Scripts\python -m ai_kb.cli run            # daily pipeline, pushes by default
.venv\Scripts\python -m ai_kb.cli ask "..."      # semantic recall with citations
.venv\Scripts\python -m ai_kb.cli review         # local review dashboard (127.0.0.1)
.venv\Scripts\python -m ai_kb.cli rebuild <域名>  # regenerate a domain dossier from sources
.venv\Scripts\python -m ai_kb.cli status         # local state + health
.venv\Scripts\python -m ai_kb.cli schedule       # install/refresh the daily task
.venv\Scripts\python -m ai_kb.cli secret-scan    # used by the pre-commit hook
```

Useful `run` flags:

```powershell
.venv\Scripts\python -m ai_kb.cli run --dry-run  # preview plan + discovered files, write nothing
.venv\Scripts\python -m ai_kb.cli run --no-sync  # run locally, hold back the Git push
.venv\Scripts\python -m ai_kb.cli run --llm      # add the LLM second opinion to signal review
.venv\Scripts\python -m ai_kb.cli run --only clean   # run a single stage for debugging
.venv\Scripts\python -m ai_kb.cli run --from redact  # resume from a stage to the end
```

The v2 flow archives everything, indexes everything (hybrid FTS + vector,
Chinese-aware), and distills only signal-bearing conversations into per-domain
dossier entries with mandatory provenance. Dossiers and the adjudication
queue are derived views over `v2/entries/` + `v2/verdicts/`; see
[Pipeline Flow](docs/pipeline-flow.md). The v1 note-organization layer
(distill/classify/curate/aggregate/reframe/evolve) is retired from the
default chain but still reachable via `run --only <stage>`.

## Validation

```powershell
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m pytest -q
```

Current test suite covers config loading, cleaning (including the real Claude
`message`-envelope format), redaction, secret scanning, note writing, stats
generation, LLM note aggregation, note-evolution split/apply with link repair,
and a non-LLM end-to-end `run --no-sync` smoke test.
