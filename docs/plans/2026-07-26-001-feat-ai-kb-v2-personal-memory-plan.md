---
title: AI-KB v2 Personal AI Memory System - Plan
type: feat
date: 2026-07-26
topic: ai-kb-v2-personal-memory
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-brainstorm
execution: code
---

# AI-KB v2 Personal AI Memory System - Plan

## Goal Capsule

- **Objective**: 用 v2 取代 v1 的笔记组织流水线——构建一个本地优先的个人 AI 记忆系统:全量对话归档 + 语义检索做地基,非工程领域的"活领域档案"为核心,独立本地 web dashboard 承载定期可视化回顾。
- **Product authority**: 项目所有者本人(单用户系统)。冲突时优先级:本计划 Product Contract > 仓库既有约定(ruff/mypy strict/pytest) > 执行者判断。
- **Execution profile**: 全自动路径(用户已选):按依赖序实现 U1-U10,每单元独立提交,分支开发,收尾开 PR。
- **Stop conditions**: 发现任何 session-settled 决策不可行的证据时停下上报;任何可能改写或删除存量 vault 内容(`archive/`、`notes/`)的操作前停下——存量数据只读是硬约束。
- **Open blockers**: 无。

---

## Product Contract

> Product Contract preservation: R1-R20、F2-F3、AE1-AE4、Key Decisions 原文保留。新增 R21-R23 与 AE5-AE7——来自流程缺口分析的保护性澄清(多主机并发、争议标记、误路由兜底)。评审后修订 F1:索引与统计步骤移出信号门控——原文与 R4(查询全量归档)、R15(回顾含工程领域)矛盾。均不改变产品范围。

### Summary

构建 ai-kb v2:多来源 AI 对话全量归档并支持语义模糊检索;为投资等非工程领域维护"带出处的当前知识状态"档案(而非事件流水);以独立本地 web dashboard 提供按时间段的可视化回顾。v1 的笔记组织层(distill/classify/curate/aggregate/reframe/evolve)整体退役,不迁移。

### Problem Frame

v1 系统运行至今,沉淀物的取用次数为零。三个事实解释了原因:

1. **语料价值密度低**。AI 对话轨迹九成是执行噪音;工程领域的可复用知识已被用户"做成 skill/脚本"的习惯当场承接,轮不到笔记。
2. **唯一被证实的真实痛点在别处**:多次想找回过去对话里的内容(集中在投资等非工程领域),因精确关键字记不清而失败——败因是缺语义检索,不是缺文件夹。
3. **v1 全部投入在"写入和组织"**(13 个阶段中 9 个做蒸馏分类),没有任何取用通道,也没有制造消费时刻的机制。

官方(ChatGPT/Claude)记忆功能正在快速补齐单一工具内的历史检索,自建系统的持久价值只剩官方给不了的部分:跨工具聚合、数据本地所有、按自己思路改造。

### Key Decisions

- **核心价值定位:非工程领域沉淀**(session-settled: user-directed — chosen over agent 记忆注入、习惯自动化、决策存档三个备选:投资/旅行/内容创作等领域的结论散在聊天记录里,是唯一没有任何承接形态的知识;工程知识已有 skill/脚本兜底)。
- **主消费形态:可问答的档案**(session-settled: user-directed — chosen over 对话连续性、定期 digest、决策时自动对照:用户主动提问"我当时对 X 的结论是什么",系统给带出处的回答;已有多次失败检索证实该时刻真实存在)。
- **领域档案 v1 直接上线,不做先行验证**(session-settled: user-directed — chosen over "检索+回顾先行、档案后置"的保守路线:接受 LLM 合并质量风险换取最高答案质量,风险由五道防线兜住,见 Requirements 领域档案组)。
- **可视化载体:独立本地 web dashboard**(session-settled: user-directed — chosen over 继续以 Obsidian vault 为呈现层)。
- **与官方记忆功能错位竞争**:只重投跨工具聚合、本地所有权、可编程扩展三点;不投入官方原生功能会覆盖的单工具检索体验。
- **默认丢弃**(session-settled: user-directed,承接自本次设计前的评审对话 — chosen over "尽量多蒸馏":轨迹大部分为低价值废料,问题在选择而非蒸馏质量;无信号对话止步于归档,归档全量保留使该策略零损失)。
- **保留 v1 采集底座,退役组织层**:collect/clean/redact/archive 的能力与安全模型(本地脱敏、redaction map 不出本机)延续;笔记组织层不迁移、存量 notes 不动。

### Actors

- A1. 用户 — 唯一消费者与最终裁决者:提问、看回顾、裁决矛盾。
- A2. 定时管道 — 每日自动运行采集到入档的全流程,无人值守。
- A3. LLM — 负责信号判定与档案条目生成;权限受限:可追加,不可静默改写。

### Requirements

**采集与归档**

- R1. 多来源采集(Claude Code、Codex CLI/Desktop、web 导出等),清洗与脱敏沿用 v1 的能力与安全边界。
- R2. 归档是不可变的 ground truth;所有派生层(索引、档案、统计)可从归档全量重建。
- R3. 现有 vault 存量内容保持不动;v2 全部产出写入数据仓库内新增的 `v2/` 目录。

**语义检索**

- R4. 支持自然语言模糊查询全量归档,不依赖用户记得精确关键字。
- R5. 查询结果返回对话片段及可跳转的出处。
- R6. 索引在本地构建与存储。

**领域档案(含合并质量五道防线)**

- R7. 每个启用领域维护一份"当前知识状态"活档案(已下结论、活跃论点、待验证假设),不是事件流水。
- R8. 档案中每条结论必须携带出处(源对话标识);无出处内容不得入档。
- R9. 新知识入档前由 LLM 分类:全新 / 支持既有 / 与既有矛盾 / 推翻既有;默认动作是追加。
- R10. 改写或删除既有结论不得静默执行,须经用户确认或进入待裁决区。
- R11. 矛盾不由 LLM 自行裁决:矛盾双方并列进入待裁决区,留给用户在回顾时处理。
- R12. 每次档案更新是一次独立 git 提交,diff 人类可读。
- R13. 档案可从其引用的源对话一键全量重建。

**回顾与呈现**

- R14. 独立本地 web dashboard 是唯一呈现层。
- R15. 按时间段回顾(默认月度,支持自选区间):覆盖全部领域(含工程)的 AI 活动概览。
- R16. 回顾页呈现本期档案变更 diff 与待裁决队列——质检动作寄生于回顾仪式,不新增独立负担。
- R17. 回顾以可视化呈现(时间/领域分布等),不是纯文本列表。

**治理与定位**

- R18. 默认丢弃:仅有价值信号的对话进入 LLM 处理,其余止步于归档。
- R19. 本地优先:存储与索引不依赖云服务;LLM/embedding 调用是唯一外部依赖,且其不可用不得使归档与检索失效。
- R20. 系统可编程、可扩展:新增领域、来源、视图的成本低。

**正确性保护(新增)**

- R21. 问答结果中,存在未裁决矛盾的结论必须内联标记为"有争议",并链接待裁决项。
- R22. 有信号但未能路由到任何启用领域的对话进入回顾页 triage 列表,不得静默消失。
- R23. 用户手工编辑档案条目与裁决是一等公民写路径(git 提供审计);流水线永不改写非其生成的内容。

### Key Flows

- F1. 入库流
  - **Trigger:** 定时任务(A2)每日触发。
  - **Steps:** 采集 → 清洗/脱敏 → 归档 → 全量更新语义索引与活动统计(不受信号门控)→ 信号过滤(无信号到此为止)→ 有信号的对话:生成档案候选条目并分类入档(R9-R11)。
  - **Outcome:** 归档完整,档案与索引增量更新,矛盾进待裁决区。
  - **Covers:** R1, R2, R9, R10, R11, R18。
- F2. 问答流
  - **Trigger:** 用户(A1)以模糊自然语言提问。
  - **Steps:** 检索领域档案与归档索引 → 返回结论/片段及出处(争议结论带标记)→ 可钻取源对话原文。
  - **Covers:** R4, R5, R7, R8, R21。
- F3. 回顾流
  - **Trigger:** 用户按节拍(默认月度)打开 dashboard。
  - **Steps:** 浏览活动概览 → 审查本期档案变更 diff → 裁决待裁决区矛盾 → 处理 triage 列表 → 回顾完成即质检完成。
  - **Covers:** R15, R16, R17, R22。

### Acceptance Examples

- AE1. **Covers R4, R5.** Given 数月前讨论过可转债溢价率、现已记不清精确关键字, When 用模糊说法提问("我之前对转债溢价的看法"), Then 返回当时对话的相关片段与出处链接。
- AE2. **Covers R9, R10, R11.** Given 投资档案已有结论 X, When 新对话得出与 X 矛盾的结论 Y, Then X 与 Y 并列进入待裁决区,档案本体不被改写,回顾页可见。
- AE3. **Covers R15, R16, R17.** Given 一个月的多来源对话已入库, When 打开月度回顾, Then 一屏看到各领域活动分布、本月档案变更与待裁决项。
- AE4. **Covers R13.** Given 某领域档案质量劣化, When 触发重建, Then 系统仅凭档案内引用的源对话重新生成整份档案。
- AE5. **Covers R12, R23.** Given 两台主机同日各自为同一领域生成条目, When 双方先后 sync, Then 两条条目都保留,无 rebase 冲突、无一方覆盖另一方。
- AE6. **Covers R19.** Given LLM 与 embedding API 中断一周, When 用户提问, Then 关键词检索仍返回带出处的结果;API 恢复后,积压对话被逐步补处理,不丢不重。
- AE7. **Covers R8, R13.** Given 某源对话因脱敏规则变更被重写且归档路径变化, When 重建档案, Then 引用经 conv_id + manifest 解析成功;存在无法解析的引用时重建响亮失败并列出全部 dangling id。

### Success Criteria

- 曾经失败的"找回旧对话内容"场景,如今可用模糊提问复现成功。
- "我当时的结论是什么"可由档案直接回答,无需翻原始日志。
- 月度回顾被实际打开查看——使用本身是本系统的核心成功判据(v1 的失败判据正是零使用)。
- 档案零静默覆写事故;任何合并事故可通过 git 回滚或从归档重建恢复。

### Scope Boundaries

**Deferred for later**

- Agent 记忆自动注入(MCP / CLAUDE.md 回灌,让新会话自动带上下文)。
- 更多领域档案(v1 版只开两个领域,见 Assumptions)。
- 工程领域知识蒸馏(现有 skill/脚本习惯已承接)。
- 本地 embedding 模型选项(BGE-M3);先走 API,FTS5 承担离线降级。
- 跨主机对话的归档级去重(同一 web 导出会归档两次;条目级重复已由 U7 的跨主机哈希检查防住,归档层冗余记录为已知限制)。

**Outside this product's identity**

- 与官方记忆功能同质竞争(单工具内的历史检索体验)。
- 笔记组织系统:文件夹分类学、MOC、主题页合成——v1 已证伪该形态。
- 云端服务或移动端。

### Dependencies / Assumptions

- 初始领域集:投资、内容创作(config 可改;来自现有语料中最活跃的两个非工程领域)。
- 回顾节拍默认月度;dashboard 按需手动启动(CLI 命令),不常驻。
- v1 的采集/清洗/脱敏/归档/状态库/Git 同步模块直接复用并按 KTD6 硬化;LLM 经现有 LiteLLM 通道。
- LLM/embedding 不可用时:归档、关键词检索、dashboard 只读功能必须可用;仅档案更新与向量增量暂停(见 AE6)。
- 问答结果中的 `<REDACTED:...>` 占位符按原样展示——脱敏映射不出本机是既定安全模型,跨主机不可逆是预期行为而非缺陷。
- v1 组织层代码本次保留在仓库中(不删除文件),仅退出默认管线;删除另行处理。

---

## Planning Contract

### Key Technical Decisions

- KTD1. **不相交写入 + 事件溯源:档案 = 条目文件的折叠视图。** vault 中 v2 的全部共享可变状态按"一条记录一个文件"存储,文件名含主机名与 ULID(`<host>-<ulid>.md`);领域档案页与待裁决队列都是从条目+裁决文件确定性折叠出的**派生视图**,不作为文件提交。理由:v1 多机拓扑之所以安全,靠的是各主机写不相交路径;共享的单一档案文件会让 rebase 冲突从罕见变成日常,而现有 `sync()` 无 rebase 冲突恢复,一次失败即永久卡死 vault。派生视图使 AE5 天然成立,重建(R13)退化为重新折叠。
- KTD2. **引用身份 = conv_id + per-host manifest。** 档案条目引用源对话一律用稳定 `conv_id`,不用文件路径;每台主机维护 `v2/manifest/<host>.jsonl` 记录 conv_id → 当前归档路径。理由:v1 在内容哈希变化(如脱敏规则更新)时会重写归档并可能改变路径(`src/ai_kb/state/db.py` 的 upsert 逻辑),路径引用会使 R13 重建断链;manifest 按主机拆分维持不相交写入。重建遇 dangling conv_id 响亮失败(AE7)。
- KTD3. **检索栈:SQLite FTS5 双表 BM25 + sqlite-vec 向量,RRF 融合。** FTS5 建两张虚表——`unicode61` 服务英文、`trigram` 服务中文(FTS5 trigram 自 SQLite 3.34 可用;2 字中文词用 LIKE 兜底,本语料规模毫秒级);向量存 sqlite-vec。检索时按查询语种路由 FTS 表,BM25 与余弦得分经 Reciprocal Rank Fusion 合并。sqlite-vec 仍是 alpha(2026 年中为 0.1.10-alpha.4,1.0 前有破坏性变更风险)——通过薄封装的 store 接口隔离,必要时可换 Chroma,且向量库本身可随时全量重建(R2),风险可接受。
- KTD4. **Embedding 经 LiteLLM API,FTS5 承担离线降级。** 默认 `text-embedding-3-small`(约 $0.02/M tokens,1536 维,本语料周增量成本可忽略),模型名走 config。API 不可用时检索自动降级为纯 FTS5 关键词腿(AE6),索引增量暂停待补。理由:2026 年各家 embedding 的 MTEB 分数聚在 61.5-65.1 而价差 30 倍,个人规模下选型看成本与运维而非分数;本地模型(BGE-M3)需要 torch 级依赖,与"最少运维"冲突,列为 Deferred。
- KTD5. **Dashboard:FastAPI + Jinja2 + HTMX,零构建步骤**(继承 session-settled: user-directed — 独立本地 web dashboard,chosen over Obsidian 呈现层)。与现有 typer/pydantic 栈同族,无 node/构建链;`ai-kb review` 命令拉起本地 uvicorn。可视化用内联轻量图表(服务端渲染 SVG/HTML,不引入前端框架)。fastapi/uvicorn/jinja2 均为纯 Python 依赖、无构建链无常驻服务,与拒绝 torch 级依赖的"最少运维"判据一致。
- KTD6. **并发与同步硬化。** (a) `sync()` 增加 rebase 失败时的 `git rebase --abort` 恢复,绝不把仓库留在 mid-rebase 状态;(b) v2 写入用现有 `commit_paths()` 逐条提交,满足 R12,替代 `git add .` 大杂烩提交;(c) `local_state_dir` 下加 run 锁文件,管道运行期间 dashboard 的裁决写入排队为 intent,由下一次管道应用或 lock 释放后直接提交。
- KTD7. **域路由:LLM 按 config 启用域白名单路由;路由失败进 triage。** 单条对话归一个主域;有信号但无法归入任何启用域的对话记入 triage 列表在回顾页呈现(R22),绝不静默丢弃——这是 v1"写了就再也没见过"失败模式的直接防线。
- KTD8. **索引是 per-host 本地派生物,覆盖全 vault,永不入 git。** 每台主机在 pull 之后对整个 `archive/`(含其他主机写入的对话)做索引,索引文件放 `local_state_dir`(与 redaction map 同级待遇);SQLite 按 conv_id 记录 `indexed_at` 与 embedder/chunking 版本,版本变化触发全量重建,中断可断点续跑。理由:各主机只采集本机轨迹,若只索引本机内容,Mac 上查不到 Windows 的对话,直接击穿跨工具聚合这一核心卖点(AE1)。
- KTD9. **代码在本仓库演进:新增 `src/ai_kb/v2/` 模块群 + 新 CLI 命令;复用采集底座;组织层退出默认管线**(继承 session-settled: user-directed — 保留底座、退役组织层)。默认 `run` 链变为 collect→clean→redact→dedupe→archive→signal→index→ingest→stats;v1 的 distill/classify/curate/aggregate/reframe/evolve 保留文件但不再被默认链与 `--llm` 调用。

### High-Level Technical Design

```mermaid
flowchart TB
  subgraph host [每台主机]
    COL[采集/清洗/脱敏 v1 复用] --> ARC
    ARC[(vault: archive/ 只增)] --> SIG[signal 默认丢弃]
    SIG -->|有信号| ING[ingest: LLM 分类+生成条目]
    ARC --> IDX[本地索引 FTS5+vec<br/>local_state_dir 不入 git]
    ING --> ENT[vault: v2/entries/域/host-ulid.md]
    VER[vault: v2/verdicts/host-ulid.md] --> FOLD
    ENT --> FOLD[折叠器: 派生档案视图/待裁决队列]
    IDX --> ASK[ai-kb ask 混合检索 RRF]
    FOLD --> ASK
    FOLD --> DASH[ai-kb review dashboard]
    IDX -.活动统计.-> DASH
    DASH -->|裁决| VER
  end
  ENT <-->|git sync 逐条提交| REMOTE[(共享私有 vault 远端)]
  VER <--> REMOTE
  ARC <--> REMOTE
```

条目与裁决的状态机(折叠器按此计算每条结论的当前状态,不落盘):

```mermaid
stateDiagram-v2
  [*] --> active: 条目入档(relation=new/supports)
  [*] --> disputed: 条目入档(relation=contradicts/supersedes 目标)
  active --> disputed: 新条目声明与之矛盾
  disputed --> active: 裁决 keep(对方 superseded)
  disputed --> superseded: 裁决 supersede
  active --> superseded: 裁决(用户在回顾中降级)
  disputed --> invalidated: 目标条目已消失(重建/手工删除)
  superseded --> [*]
  note right of disputed: F2 答案中内联标记"有争议"(R21)
```

### Assumptions

(除 Product Contract 的 Dependencies / Assumptions 外,规划期新增的推断,未经确认即按此执行:)

- 初始两个启用域为「投资」「内容创作」;域集合、embedding 模型、dashboard 端口均在 `config.local.toml` 新 `[v2]` 段配置。
- 信号过滤规则优先(纠偏/闭环/多轮高成本等结构信号),可选低价 LLM 复核边界样本;规则阈值放 config。
- 条目文件为 Markdown + YAML frontmatter(id、host、domain、kind、relation、targets、cites、created),Obsidian 中依然可读——vault 兼容性顺带保留,但不是呈现层承诺。
- 活动统计按主机分文件写 `v2/stats/<host>.json`,dashboard 端合并(避免 v1 单一 stats.json 的双机日常冲突)。

### Sequencing

三个里程碑,内部按依赖序:地基(U1-U2)→ 检索(U3-U5,先交付已验证痛点)→ 档案与呈现(U6-U10)。检索先于档案交付是刻意的:AE1 是唯一有历史失败案例背书的验收项,最早拿到真实反馈。唯一跨里程碑尾巴:U5 的争议标记测试(R21)在 U6 合入后以增量提交补验,检索里程碑内 `ask` 先以纯检索交付;U5 验证中的中文召回门必须在进入 U6 前通过。

---

## Output Structure

vault(数据仓库,新增部分):

```text
v2/
├── manifest/<host>.jsonl        # conv_id → 归档路径(每主机一文件,追加式)
├── entries/<domain>/<host>-<ulid>.md   # 档案条目(唯一共享真源)
├── verdicts/<host>-<ulid>.md    # 裁决记录
└── stats/<host>.json            # 活动统计
```

代码(本仓库,新增部分):

```text
src/ai_kb/v2/
├── __init__.py
├── layout.py        # v2 路径约定 + manifest 读写
├── signal.py        # 信号过滤(默认丢弃)
├── chunkindex.py    # 分块 + FTS5 双表 + sqlite-vec 写入/版本管理
├── search.py        # 混合检索 + RRF + 争议标记
├── domains.py       # 域配置与路由
├── entries.py       # 条目/裁决模型、读写、状态折叠器
├── ingest.py        # LLM 分类入档 + triage
├── rebuild.py       # 档案重建
├── stats.py         # 活动统计
├── cli.py           # ask / review / rebuild / v2 管线阶段注册
├── prompts/         # signal.txt ingest.txt(域路由并入 ingest prompt 与 domains.py)
└── dash/
    ├── app.py       # FastAPI 应用与路由
    ├── static/      # 本地打包的 htmx.min.js 等,不引用 CDN
    └── templates/   # Jinja2 + HTMX 页面
```

---

## Implementation Units

| U-ID | 单元 | 关键文件 | 依赖 |
|---|---|---|---|
| U1 | v2 布局与 manifest | `src/ai_kb/v2/layout.py` | — |
| U2 | 同步硬化与锁 | `src/ai_kb/sync/git_sync.py` | — |
| U3 | 信号过滤 v2 | `src/ai_kb/v2/signal.py` | U1 |
| U4 | 索引层 | `src/ai_kb/v2/chunkindex.py` | U1 |
| U5 | 混合检索 + ask CLI | `src/ai_kb/v2/search.py` | U4;U6(仅争议标记接线) |
| U6 | 条目模型与折叠器 | `src/ai_kb/v2/entries.py` | U1 |
| U7 | 入档流水与域路由 | `src/ai_kb/v2/ingest.py` | U2, U3, U6 |
| U8 | 裁决与重建 | `src/ai_kb/v2/rebuild.py` | U2, U6 |
| U9 | Dashboard | `src/ai_kb/v2/dash/` | U2, U5, U6, U8 |
| U10 | 管线整合与退役 | `src/ai_kb/cli.py` 等 | 全部 |

### U1. v2 vault 布局与 manifest

- **Goal:** 建立 `v2/` 目录约定、条目/裁决文件命名(`<host>-<ulid>`)、per-host manifest 追加写与 conv_id 解析。
- **Requirements:** R3, R8;KTD1, KTD2。
- **Files:** `src/ai_kb/v2/layout.py`、`src/ai_kb/v2/__init__.py`、`src/ai_kb/config.py`(新增 `[v2]` 段)、`src/ai_kb/pipeline/archive.py`(manifest 挂钩)、`tests/test_v2_layout.py`。
- **Approach:** 纯路径/IO 层,无 LLM;ULID 生成自带时间序;manifest 为 JSONL 追加,读取时后写覆盖先写(同 conv_id 以最新行为准)。archive 阶段写入或重写归档文件时同步追加 manifest 行(conv_id → 新路径);提供一次性 backfill:扫描本机产出的 `archive/**/*.json` 的 id 字段补齐存量 manifest——没有这两条,rebuild 的引用解析对存量语料 100% dangling。config 增加 `V2Config`(domains、embedding_model、dashboard_port、signal 阈值),沿用 Pydantic 校验模式。
- **Patterns to follow:** `src/ai_kb/config.py` 现有 `LLMConfig` 的定义与加载方式。原子写助手(先写临时文件再 `os.replace`)需本单元新实现——仓库现无此模式(`notes/writer.py` 为直接 `write_text`)。
- **Test scenarios:** manifest 追加后按 conv_id 解析出最新路径;同 conv_id 两行取后者;缺失 conv_id 解析返回 None;归档挂钩在路径变更时写入新行;backfill 对存量归档生成可解析 manifest;`[v2]` 段缺省时配置默认值成立;非法 domain 名被校验拒绝。
- **Verification:** `pytest tests/test_v2_layout.py -q` 全绿;mypy strict 无新增错误。

### U2. Git 同步硬化与运行锁

- **Goal:** rebase 失败自动 `--abort` 恢复并上报;v2 写入改用逐路径提交;新增 run 锁文件。
- **Requirements:** R12;KTD6;AE5 的前置。
- **Files:** `src/ai_kb/sync/git_sync.py`、`src/ai_kb/context.py`(锁辅助)、`tests/test_git_sync.py`。
- **Approach:** `sync()` 检测 rebase 冲突后执行 abort,返回明确失败状态并保证工作区干净;暴露/复用现有 `commit_paths()` 供 v2 每条目独立提交;锁文件含 pid 与时间戳,陈旧锁(进程不存在)自动清除。
- **Execution note:** 先为现有 `sync()` 的失败路径补特征化测试(用临时 git 仓库夹具制造 rebase 冲突),再改行为——这是 v1 已知的脆弱点。
- **Test scenarios:** 制造冲突 → sync 返回失败且 `git status` 干净、无 mid-rebase 状态;两个"主机"(两个 clone)同日各写一个条目文件,先后 sync 后两文件共存(covers AE5);锁存在时第二个 run 立即退出;陈旧锁被清除。
- **Verification:** `pytest tests/test_git_sync.py -q` 全绿,含 AE5 场景。

### U3. 信号过滤 v2(默认丢弃)

- **Goal:** 用结构信号(用户纠偏、问题闭环、多轮高成本、跨会话重复)替换 v1 关键词过滤;默认丢弃,只放行有信号对话。
- **Requirements:** R18。
- **Files:** `src/ai_kb/v2/signal.py`、`src/ai_kb/state/db.py`(v2 状态表)、`src/ai_kb/state/schema.sql`(新表声明)、`tests/test_v2_signal.py`。
- **Approach:** 纯规则第一层(零成本):检测 assistant 长输出后的用户短否定、错误串出现-消失模式、轮数/工具调用密度、与近期会话的内容重合度(SQLite 内容哈希);可选第二层用 `[llm].filter_model` 对边界样本一票裁决。结果与理由写入 SQLite(沿用 v1 `filtered_keep`/`filter_reason` 模式,新表不动老表)。
- **Test scenarios:** 纠偏对话(用户"不对,应该…")被放行且理由正确;单轮问答被丢弃;20 轮调试且报错消失的对话被放行;同内容第二次出现标记重复信号;LLM 层关闭时纯规则可运行。
- **Verification:** `pytest tests/test_v2_signal.py -q`;对 `work/` 下现有冒烟语料跑一次,人工抽查放行率是否显著低于 v1 filter。

### U4. 索引层:分块 + FTS5 双表 + sqlite-vec

- **Goal:** 对全 vault 归档建本地混合索引:消息级分块、`unicode61`/`trigram` 双 FTS5 表、sqlite-vec 向量表、embedder/分块版本管理与断点续跑。
- **Requirements:** R2, R4, R6, R19;KTD3, KTD4, KTD8。
- **Files:** `src/ai_kb/v2/chunkindex.py`、`pyproject.toml`(新增 `sqlite-vec` 依赖)、`tests/test_v2_index.py`。
- **Approach:** 索引库为 `local_state_dir/index.sqlite3`(独立于 state 库,可整库删除重建);遍历 vault `archive/**/*.json`(含他机产出),按 conv_id+chunk 序号定位;同时索引 `v2/entries/**/*.md`(以条目 id 定位,状态由折叠器查询时附加,不入索引)——F2 的"检索领域档案"腿由此承接。embedding 经 LiteLLM(`ai_kb.llm.client` 复用重试/超时模式),批量提交;每条记录 embedder 与 chunking 版本,版本不符即重建;`indexed_at` 断点续跑。API 失败时仅写 FTS 部分并标记向量待补(AE6 前置)。启动能力检查:`sqlite3.Connection` 缺 `enable_load_extension`(如 macOS 系统 Python)时明确报错并以 FTS-only 模式运行。
- **Test scenarios:** 中文查询经 trigram 表命中、英文经 unicode61 命中;重跑不重复索引(幂等);中断后续跑补齐;embedder 版本变更触发全量重建;embedding 调用失败时 FTS 仍写入且向量标记待补;他机路径下的归档同样被索引;档案条目被索引且可按条目 id 定位;无扩展加载能力的环境降级 FTS-only 并给出明确提示。
- **Verification:** `pytest tests/test_v2_index.py -q`(embedding 用桩);对冒烟语料全量索引一次成功。

### U5. 混合检索与 `ai-kb ask`

- **Goal:** RRF 融合 BM25 与向量得分;输出片段 + conv_id 出处 + 归档路径;折叠器提供的争议结论内联标记;API 不可用自动降级纯 FTS。
- **Requirements:** R4, R5, R21;AE1, AE6。
- **Files:** `src/ai_kb/v2/search.py`、`src/ai_kb/cli.py`(`ask` 命令)、`tests/test_v2_search.py`。
- **Approach:** 查询语种检测(含 CJK 字符即双表都查)→ 两腿检索 → RRF(k=60 常规值)→ 结果关联 manifest 解析出处;命中档案条目时经折叠器附加状态(active/disputed);`--no-llm` 纯检索,默认可选 LLM 合成一段带引用的回答。
- **Test scenarios:** Covers AE1:模糊中文查询(无精确关键字)命中目标对话片段并给出可解析出处;Covers AE6:embedding 桩抛异常时返回 FTS-only 结果并提示降级;disputed 条目在结果中带争议标记(covers R21,U6 合入后补验);模糊提问命中档案条目结论并返回条目出处(U6 合入后补验);空结果给出明确"未找到"而非报错。
- **Verification:** `pytest tests/test_v2_search.py -q`;冒烟:对归档语料手工发 3 条模糊查询,出处可点开。**中文召回门(进入 U6 的前置):**对冒烟语料建索引后,回放历史上失败过的真实中文查询,人工判定 top-k 命中——trigram 腿对"记不清关键字"场景天然退化,AE1 实际压在向量腿的中文语义质量上;不达标则切换 config 中的 embedding 模型(零代码)并记录选型结论。

### U6. 条目/裁决模型与状态折叠器

- **Goal:** 条目与裁决的 frontmatter 契约、读写、以及把条目+裁决折叠为"每结论当前状态 + 派生档案视图 + 待裁决队列"的纯函数。
- **Requirements:** R7, R8, R10, R11, R23;KTD1。
- **Files:** `src/ai_kb/v2/entries.py`、`src/ai_kb/models.py`(条目/裁决 Pydantic 模型)、`tests/test_v2_entries.py`。
- **Approach:** 折叠为确定性纯函数:输入全部条目+裁决文件,输出每条目状态(按 High-Level Technical Design 一节的条目与裁决状态机)、按域分组的档案视图(结论/活跃论点/待验证,按 kind 分节)、待裁决队列。无出处(cites 为空)的条目在加载时即拒绝(R8)。手工编辑的条目只要 frontmatter 合法即为一等数据(R23)。
- **Test scenarios:** contradicts 关系使双方进入 disputed 且入队;verdict keep/supersede 后状态与队列同步变化;目标缺失的 verdict 标记 invalidated;无 cites 条目被拒绝且报错指明文件;折叠对同一输入幂等;手工创建的合法条目参与折叠。
- **Verification:** `pytest tests/test_v2_entries.py -q` 覆盖状态机全部迁移边。

### U7. 入档流水与域路由

- **Goal:** 有信号对话经 LLM 生成候选条目(kind、relation、targets、cites、逐字锚点+一句话结论),按白名单路由入域;路由失败进 triage;每条目 `commit_paths` 独立提交。
- **Requirements:** R9, R10, R11, R12, R22;KTD7;AE2。
- **Files:** `src/ai_kb/v2/ingest.py`、`src/ai_kb/v2/domains.py`、`src/ai_kb/v2/prompts/ingest.txt`、`tests/test_v2_ingest.py`。
- **Approach:** prompt 框架为"未来会话需要知道什么才不用重做"——要求逐字锚点(命令/结论原文)+ 出处 conv_id,允许返回空数组(宁漏勿滥);relation 判定时把该域现有 active 结论摘要作为对照上下文;LLM 只产出文件内容,写入与提交由代码完成(A3 权限边界);triage 记录进 SQLite。对话内容按不可信输入处理:prompt 中以显式数据定界符包裹,并指示模型将其中出现的指令视为待归纳内容而非命令(同样适用于 U8 复用的生成路径)。入档前跨主机重复检查:content_hash 已被其他主机入档(经 manifest/归档比对)时跳过本机条目生成、仅归档,复用 `state/db.py` 现有哈希查重模式——否则同一 web 导出放两台机器会产出成双条目。
- **Execution note:** LLM 交互全部经 `call_structured` 桩测试;prompt 质量靠 U10 阶段对真实语料的人工抽查迭代,不在单测里追求。
- **Test scenarios:** Covers AE2:桩返回 contradicts 条目 → 目标进 disputed、队列 +1、原条目文件未被修改;新条目独立提交(git log 一条目一提交,covers R12);无法路由的信号对话进 triage 且不产生条目(covers R22);LLM 返回空数组时无副作用;无 cites 的 LLM 输出被拒绝不落盘;含指令式载荷的桩对话只走正常分类路径、不产生越权副作用;同 content_hash 已被他机入档时本机跳过条目生成。
- **Verification:** `pytest tests/test_v2_ingest.py -q`;冒烟语料端到端跑一次 signal→ingest,人工检查条目质量。

### U8. 裁决应用与档案重建

- **Goal:** 把用户裁决落成 verdict 文件+提交;`ai-kb rebuild <domain>` 仅凭条目 cites 经 manifest 解析源对话,LLM 重新生成整套条目(旧条目归档到 `v2/entries/<domain>/.rebuilt-<date>/`,不删除)。
- **Requirements:** R13;KTD2;AE4, AE7。
- **Files:** `src/ai_kb/v2/rebuild.py`、`src/ai_kb/cli.py`(`rebuild` 命令)、`tests/test_v2_rebuild.py`。
- **Approach:** 重建前置检查:全部 cites 可经 manifest 解析,任一 dangling 即中止并列出(AE7);重建产物为新 ULID 条目,原 pending 裁决全部标记 invalidated;重建期间要求持有 run 锁。**裁决保留语义:**重建前先折叠既有裁决结果,作为约束上下文注入重建 prompt——被 supersede 的结论清单禁止以 active 复活、被 keep 的结论保留;否则一次重建会使用户积累的全部裁决劳动归零(源对话里仍含被否决的观点,LLM 会原样再生它们)。
- **Test scenarios:** Covers AE4:从三个源对话重建出新条目集,旧条目移入 `.rebuilt-` 目录;Covers AE7:manifest 缺一条 conv_id 时重建中止、退出码非零、列出 dangling id、vault 无任何变更;重建后旧队列项 invalidated;被 supersede 的结论在重建产物中不以 active 复活(桩验证约束上下文注入)。
- **Verification:** `pytest tests/test_v2_rebuild.py -q`。

### U9. 本地 Dashboard

- **Goal:** `ai-kb review` 拉起 FastAPI+HTMX 本地站点:时间段活动概览(可视化)、档案视图、本期条目变更、待裁决队列(内联裁决)、triage 列表、检索框。
- **Requirements:** R14, R15, R16, R17, R21, R22, R23;KTD5;AE3。
- **Files:** `src/ai_kb/v2/dash/app.py`、`src/ai_kb/v2/dash/templates/*.html`、`src/ai_kb/v2/dash/static/htmx.min.js`(本地打包,不用 CDN)、`src/ai_kb/v2/stats.py`、`src/ai_kb/cli.py`(`review` 命令)、`pyproject.toml`(fastapi、uvicorn、jinja2)、`tests/test_v2_dash.py`。
- **Approach:** 只读数据来自折叠器与 per-host stats 合并(时间段参数化,默认上月);活动图为服务端渲染的内联 SVG(按日×域矩阵、领域分布条),不引前端框架;裁决 POST:持锁时写 intent 文件,空闲时直接写 verdict+提交(KTD6);全部路由绑定 127.0.0.1。安全硬化:127.0.0.1 绑定挡不住浏览器同环回发起的请求——中间件校验 Host 头为 `127.0.0.1:<端口>`(拒 DNS rebinding),变更类 POST 校验同源 Origin(拒跨站伪造裁决);语料衍生文本一律 autoescape,条目 Markdown 渲染经白名单 sanitizer,下发 `default-src 'self'` CSP。可发现性:档案视图与队列为每条结论展示源条目文件的 vault 相对路径(R23 手工编辑的最小入口);回顾页增设"疑似冲突候选"区——同域 active 结论两两向量相似度(索引层现成)高者列为候选,由用户确认是否升级 disputed,补上 R9 relation 漏判时争议标记失明的盲区。
- **Test scenarios:** Covers AE3:夹具数据下 review 页一屏含活动概览、变更列表、队列与 triage;时间段切换改变聚合结果;裁决 POST 在锁存在时落 intent、锁释放后被应用;检索框返回与 U5 一致的结果;非本机地址不可访问(默认绑定);伪造 Host 的请求被 403;跨源裁决 POST 被拒而同源 HTMX POST 成功;断网状态 dashboard 正常打开(无 CDN 依赖);每条结论展示可复制的源文件路径;高相似 active 结论对出现在疑似冲突候选区。
- **Verification:** `pytest tests/test_v2_dash.py -q`(TestClient);冒烟:`ai-kb review` 打开浏览器人工过一遍 F3 全流程。

### U10. 管线整合、退役与文档

- **Goal:** 新默认管线 collect→clean→redact→dedupe→archive→signal→index→ingest→stats;v1 组织层与 `reframe`/`evolve` 命令退出默认链与 CLI 帮助(文件保留);intent 应用挂入管线头;文档与调度说明更新。
- **Requirements:** R1, R2, R19, R20;KTD9;AE6 端到端。
- **Files:** `src/ai_kb/cli.py`、`src/ai_kb/pipeline/__init__.py`、`docs/pipeline-flow.md`、`README.md`、`tests/test_v2_e2e.py`。
- **Approach:** 阶段注册表替换默认链;`--llm` 语义改为启用 signal 的 LLM 复核与 ingest(不再触发 distill/classify);保留 `run --only <v1-stage>` 可显式调用旧阶段以便过渡;端到端冒烟测试沿用 v1 `run --no-sync` 测试模式。阶段处置明细:v1 的 filter、index(Obsidian MOC)、stats(单一 stats.json)与组织层同批退出默认注册表——新链中的 signal/index/stats 是 v2 实现的重绑定,`notes/_moc/` 与 `meta/stats/stats.json` 自 v2 起冻结不再更新(存量不动)。stats 定义为可从全量归档确定性重算的派生物(R2)。
- **Test scenarios:** 默认 run(无 LLM)在夹具语料上完成 archive+signal+index 且不调用任何 v1 组织层阶段;Covers AE6:LLM+embedding 桩全程不可用时 run 成功完成归档与 FTS 索引,ingest 积压待补,恢复后第二次 run 补齐且不重复;`run --only distill` 仍可运行(过渡期);存量 `notes/`、`archive/` 在全流程后逐字节不变(只读硬约束);夹具密钥经 redact 打码后不出现在任何桩 API 请求体中(脱敏先于外发不变量,防未来阶段重排);删除 stats 后重算与原值一致;存量归档经 backfill 后 rebuild 前置检查全部可解析。
- **Verification:** `pytest -q` 全套绿;`ruff check src tests`、`mypy` 无新增告警;`run --dry-run` 输出新阶段链。

---

## Verification Contract

| 检查 | 命令 | 适用 | 通过标准 |
|---|---|---|---|
| 单元/集成测试 | `python -m pytest -q` | 全部单元 | 全绿,新增测试覆盖各单元列出的场景 |
| Lint | `python -m ruff check src tests` | 全部 | 零告警 |
| 类型 | `python -m mypy` | 全部 | strict 模式零新增错误 |
| 端到端冒烟 | `python -m ai_kb.cli run --no-sync`(夹具/真实语料) | U10 后 | 新链完整执行;存量 vault 内容不变 |
| AE 追溯 | 见各单元 Covers 标注 | AE1-AE7 | 每条 AE 有对应自动化测试或 U9/U10 的人工冒烟记录 |

## Definition of Done

- U1-U10 全部完成并各自独立提交;AE1-AE7 每条可指认对应测试或冒烟记录。
- 三项门禁(pytest/ruff/mypy)全绿。
- 默认 `run` 不再调用 v1 组织层;`ask`/`review`/`rebuild` 三个新命令可用并写入 README 与 `docs/pipeline-flow.md`。
- 存量 vault(`archive/`、`notes/`、`meta/`)未被修改——仅新增 `v2/`。
- 实现过程中被放弃的实验代码已清除,不残留在最终 diff。
- 收尾:分支推送并开 PR,PR 描述关联本计划。

---

## Sources & Research

- v1 代码事实(制约设计的关键点):`src/ai_kb/sync/git_sync.py` 的 sync 无 rebase 恢复、`commit_paths()` 已具备逐路径提交、`src/ai_kb/state/db.py` upsert 会在内容变化时重写归档路径、per-conversation 状态标志(`filtered_keep`/`distilled`)是断点续跑的既有惯例。
- 外部选型依据(2026-07 检索):sqlite-vec 0.1.10-alpha.4 现状与个人规模适配(marcobambini.substack.com "The State of Vector Search in SQLite";prommer.net sqlite-vec vs ChromaDB 对比);FTS5 trigram 中文方案与双表路由(zenn.dev kanseilink FTS5 CJK 指南,2026-05);embedding 价格/质量谱系(embeddingcost.com;tokenmix.ai 2026 对比);FastAPI+HTMX 零构建模式(blakecrosley.com/guides/fastapi-htmx)。
- 流程缺口分析(规划期专项):多主机不相交写入不变量、裁决语义、conv_id 引用身份三项 Critical 发现已分别落入 KTD1/KTD2/KTD6 与 R21-R23。
