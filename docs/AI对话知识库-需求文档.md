# 个人 AI 对话知识库 — 需求文档

> 版本 v0.3（草案）· 2026-06-16 · 作者协作：Fizzy + Claude
> 状态：需求对齐完成，待评审后进入设计阶段

---

## 0. 文档说明

本文档定义"把分散在多端、多工具的 AI 对话沉淀为个人知识库"这一系统的需求边界。它**不是**技术设计文档（不含具体代码、库选型的最终决定），而是用来对齐"做什么、不做什么、边界在哪"的依据。设计与实现细节在后续 `设计文档` 中展开。

文档中凡标注 **【待实测校准】** 的内容，表示该路径/格式需要在 Fizzy 的两台真实机器上验证后回填，不应在实现时直接当作事实硬编码。

---

## 1. 背景与动机

Fizzy 是资深后端工程师，重度使用多种 AI 工具进行开发与思考，数据现状是**异构、分散、双端、双系统**：

- **使用的工具**：Claude Cowork（桌面 agent 模式）、Claude Code CLI、Codex CLI、Codex 桌面版、VSCode 中的 Claude/Codex 插件、网页版 Claude、网页版 ChatGPT。
- **双端双系统**：macOS 与 Windows 两台机器长期并行使用，各自承担不同任务，不在同一工作目录下做事。
- **API 来源混杂**：有时用官方 API，更多时候走第三方中转（cc-switch 等路由），导致**目录命名不一致**（例如 Windows 下出现 `Claude-3p` 这类非标准目录）。

这些对话里沉淀了大量决策、解法、调试经验和知识，但目前**散落各处、无法检索、随时可能因工具升级/清理而丢失**。目标是把它们归集、清洗、沉淀成一个可长期积累、可检索、可在 Obsidian 中浏览的个人知识库。

---

## 2. 目标（Goals）

1. **归集**：把上述所有数据源的对话，自动采集到统一的云端仓库（GitHub 私有仓库）。
2. **清洗**：把工具产生的原始轨迹清洗成干净的对话存档——**保留完整对话内容，但去掉思考过程（thinking）等不需要的中间产物**。
3. **脱敏**：在数据离开本地进入仓库前，自动识别并替换高置信度的密钥/凭据类敏感信息。
4. **沉淀**：对**筛选后**有价值的对话，用第三方 LLM（经 LiteLLM 接入）蒸馏成原子笔记/决策记录/知识卡片。
5. **组织**：蒸馏笔记按**项目/主题**组织，供在 Obsidian（免费版、接第三方 LLM）中作为可视化终端浏览与二次创作；并随记录增多由 LLM 驱动笔记的拆分/合并/重组。
6. **同步**：以**定时任务为主、手动触发为辅**，每天把增量改动更新到云端；双端定期拉取。
7. **观测**：管线产出版本化统计数据，在 Obsidian 看板呈现规模、管线健康、知识质量、演进候选与成本，让知识库可被据以行动。

---

## 3. 非目标（Non-Goals）

明确**不做**的事，避免范围蔓延：

- **不做**实时同步 / 秒级更新——按天的增量足够。
- **不做**网页对话的自动化爬取（浏览器自动化抓取脆弱且可能违反 ToS）；网页对话依赖官方导出 + 开源导出工具，由用户定期手动触发导出。
- **不做**多用户/团队协作——纯个人单人知识库。
- **不做**公开分享——仓库为私有，脱敏是为"纵深防御"，不是为转公开做准备。
- **不（在 v1）做**全文搜索引擎/向量检索后端——检索先依赖 Obsidian 自身能力 + Git 全文。向量检索列入未来增强。
- **不做** Obsidian 付费同步（Obsidian Sync）——同步靠 Git。

---

## 4. 术语表

| 术语 | 含义 |
|---|---|
| **数据源 / Source** | 产生对话的工具，如 Claude Code、Codex、网页 ChatGPT 等 |
| **原始轨迹 / Trace** | 工具落盘的原始会话文件（jsonl 等），含 thinking、tool 调用等全部中间产物 |
| **原始存档 / Archive** | 清洗后（去 thinking、去噪、结构化）的完整对话，入库的底层数据 |
| **蒸馏笔记 / Note** | 由 LLM 从有价值对话中提炼的主题笔记/决策记录/知识卡片 |
| **脱敏 / Redaction** | 把密钥等敏感信息替换为占位符的过程 |
| **回填 / Backfill** | 首次部署时一次性采集全部历史对话 |
| **增量 / Incremental** | 日常只处理上次之后新增/变更的对话 |
| **双端 / Dual-host** | macOS + Windows 两台机器 |

---

## 5. 系统总览

整体是一条**单向数据管线**，两端机器各自把本机数据加工后推到同一个 GitHub 私有仓库，Obsidian 通过 Git 拉取仓库作为只读+二次创作的可视化终端。

```
[各数据源原始轨迹]
      │  采集 Collect
      ▼
[本地暂存：原始轨迹副本]
      │  清洗 Clean（去 thinking / 去噪 / 结构化）
      ▼
[标准化对话 JSON]
      │  脱敏 Redact（高置信规则替换密钥）
      ▼
[脱敏后对话]
      │  去重 Dedupe（跨工具/跨机器同会话去重）
      ▼
┌─────────────┴─────────────┐
│ 原始存档层 Archive          │  → 按 工具/时间 归档
│ （完整对话，Markdown+JSON） │
└─────────────┬─────────────┘
      │  筛选 Filter（规则+轻量模型挑"有价值"对话）
      ▼
      │  蒸馏 Distill（LLM via LiteLLM，1段对话→1-3条原子笔记）
      ▼
      │  归类 Classify（LLM 判定所属项目/主题）
      ▼
┌─────────────┴─────────────┐
│ 蒸馏笔记层 Notes            │  → 按 项目/主题 组织 + 双链/标签
└─────────────┬─────────────┘
      │  索引 Index（生成 MOC / 时间线 / 标签索引）
      ▼
[Git commit & push（pre-commit 密钥闸门）] → GitHub 私有仓库 → [双端 git pull] → Obsidian 浏览

  ┄┄┄ 低频维护（独立触发）┄┄┄
  笔记演进 Evolve（LLM 提案拆分/合并/重组 → 人工确认 → 执行 → 修链）→ 只改 notes/ 层
```

---

## 6. 数据源清单与采集策略

v1 覆盖**全部数据源**（多选确认结果）：Claude（Cowork/CLI）、Codex（CLI/桌面版）、VSCode 插件、网页 Claude/ChatGPT。

下表给出已知的落盘位置。**所有路径标注 【待实测校准】 的项必须在两台机器实测确认后回填**——尤其是第三方路由（cc-switch）和 Windows 下 `Claude-3p` 这类非标准目录会改变实际路径。

| 数据源 | macOS 路径（估计） | Windows 路径（估计） | 格式 | 采集方式 |
|---|---|---|---|---|
| Claude Code CLI | `~/.claude/projects/<编码项目路径>/*.jsonl` | `%USERPROFILE%\.claude\projects\...` | JSONL | 文件扫描 |
| Claude Cowork（桌面 agent） | `~/Library/Application Support/Claude/...` 【待实测校准】 | `%LOCALAPPDATA%\Claude-3p\local-agent-mode-sessions\...` 【待实测校准】 | JSONL + 附件 | 文件扫描 |
| Codex CLI | `~/.codex/sessions/` 【待实测校准】 | `%USERPROFILE%\.codex\sessions\` 【待实测校准】 | JSON/JSONL【待实测校准】 | 文件扫描 |
| Codex 桌面版 | `~/Library/Application Support/...` 【待实测校准】 | `%APPDATA%\...` / `%LOCALAPPDATA%\...` 【待实测校准】 | 【待实测校准】 | 文件扫描 |
| VSCode Claude/Codex 插件 | `~/Library/Application Support/Code/User/globalStorage/<ext-id>/` 【待实测校准】 | `%APPDATA%\Code\User\globalStorage\<ext-id>\` 【待实测校准】 | JSONL 【待实测校准】 | 文件扫描 |
| 网页 Claude | 无本地落盘 | 无本地落盘 | 导出 JSON | 官方导出 + 开源导出工具，手动触发 |
| 网页 ChatGPT | 无本地落盘 | 无本地落盘 | 导出 JSON | 官方导出 + 开源导出工具，手动触发 |

**采集范围**：首次**全量回填 + 此后增量**（确认结果）。回填一次性扫描全部历史，之后每次只处理 mtime 晚于上次水位线的文件。

**网页对话子流程**：网页版无本地落盘，由用户触发官方 data export 或运行开源导出脚本，把导出包丢进一个**约定的"投递目录"**（如 `~/ai-kb-inbox/`），管线扫描该目录解析入库。

- **v1 只做存量**：先一次性把网页 Claude/ChatGPT 的历史对话全量导出、解析入库。
- **增量留口、暂不实现**：管线在投递目录的扫描/解析逻辑上**预留增量入口**（按导出包时间戳/会话 id 去重，能识别"新导出包里的新增会话"），但 v1 **不实现**自动定期导出的提醒或调度——后续要做增量时，只需补上"定期导出 + 投递"的习惯或脚本，管线侧无需重构。

开源导出工具的具体选型在设计阶段确定并锁版本；需求层面只约定"导出包落到投递目录，管线负责解析"。

> 风险提示：Codex CLI 与 VSCode 插件的落盘格式社区文档不足，且 Claude 桌面版在 Windows（尤其 MSIX 版）历史上有路径/持久化 bug。这些都列为设计阶段的**前置调研项**，需在两台机器上实测。

---

## 7. 数据模型：两层结构

知识库分为职责不同、组织维度也不同的两层。这是整个系统的核心设计。

### 7.1 原始存档层（Archive）

- **内容**：清洗后的完整对话。保留每一轮 user/assistant 的完整正文、必要的工具调用摘要；**去掉 thinking 思考过程**、冗余的工具原始 payload、心跳/系统噪声。
- **组织维度**：**按 工具 / 时间 归档**。这是机器产物，按"哪个工具、什么时候"归档最自然、最稳定，且天然避免双机冲突（不同机器写不同工具子目录）。
- **形态**：每个会话一份。建议同时产出
  - `*.md`：人类可读的对话全文（Obsidian 可直接看）；
  - `*.json`：结构化版本（含元数据：来源工具、机器、时间、模型、会话 id、消息数、token 估算等），供后续蒸馏/检索程序读取。
- **定位**：知识的"原始底稿"，用于按时间线追溯、查证细节。检索靠 Obsidian 全文 + Git。

### 7.2 蒸馏笔记层（Notes）

- **内容**：由第三方 LLM 从**筛选后**的有价值对话中提炼的笔记——决策记录、解法、知识点卡片、踩坑记录等。
- **组织维度**：**按 项目 / 主题 为主线**（确认结果）。每条笔记归到所属项目（如 meal-app、video-pipeline、investment、vps-infra 等），用 Obsidian **双向链接 + 标签**把笔记关联到项目 MOC、关联到原始存档、关联到相关主题。
- **形态**：Markdown，带 YAML frontmatter（标题、项目、标签、来源会话链接、日期、置信度等）。
- **定位**：知识库的"可用层"，是 Fizzy 日常真正翻阅、检索、二次创作的地方。

### 7.3 两层关系

```
Notes（项目/主题视图）  ──双链──>  Archive（工具/时间视图）
   "我对 meal-app 的 pgvector 选型结论"  →  链接回  2026-05/claude-code/<会话>.md
```

蒸馏笔记**始终保留指向原始存档的链接**，做到"结论可追溯到原文"。这正是"原始存档 + 蒸馏笔记两不耽误"的落点。

---

## 8. 加工管线（Pipeline）

按阶段定义每步的输入、动作、产出。每一步都应**幂等**（重复运行结果一致）且**可单独重跑**（某步出问题不必从头来）。

### 8.1 采集 Collect
- 输入：各数据源落盘目录 + 网页导出投递目录。
- 动作：扫描，按"上次水位线（last-run timestamp）"挑出新增/变更文件，复制到本地暂存区（不直接改动原始文件）。
- 产出：本地暂存的原始轨迹副本 + 本次采集清单。

### 8.2 清洗 Clean
- 动作：解析各工具的原始格式，**去掉 thinking 思考过程**（Claude Code jsonl 中 thinking 通常是 content 数组里 `type:"thinking"` 的块——具体字段名以实测为准），去掉系统噪声、空轮次、超大工具 payload（保留摘要），统一成内部标准对话 JSON schema。
- 产出：标准化对话 JSON。
- **设计要点**：为每个数据源写一个 adapter，把异构格式收敛到统一 schema。新增工具时只加一个 adapter。

### 8.3 脱敏 Redact
- 策略：**高置信度规则脱敏**（确认结果）。详见 §10。
- 动作：正则 + 熵检测识别高置信密钥/token/凭据，替换为占位符；本地另存一份**脱敏映射表（不入库）**供 Fizzy 核对。普通代码字符串不动，降低误伤。
- 产出：脱敏后的对话。**这是允许进入仓库的最低门槛——未脱敏数据绝不 push。**

### 8.4 去重 Dedupe
- 问题：同一会话可能被多次采集（增量重叠），或同一对话经不同工具/路由产生近似副本。
- 动作：用会话 id + 内容指纹（如逐消息 hash / minhash）识别重复，保留最完整的一份。
- 产出：去重后的对话集合 → 写入**原始存档层**。

### 8.5 筛选 Filter
- 策略：**筛选后蒸馏**（确认结果）——不是所有对话都值得蒸馏。
- 动作：先用规则（轮次数、是否含代码/决策关键词、对话长度、是否纯闲聊/纯报错重试）做粗筛，边界用轻量模型判定"是否有沉淀价值"。
- 产出：进入蒸馏队列的对话子集。目的是控制 LLM 成本、提高信噪比。

### 8.6 蒸馏 Distill
- 动作：对入选对话调用**第三方 LLM（经 LiteLLM 接入）**，按附录 B/C 的模板与 prompt 生成笔记（核心观点、背景、详细内容、决策/下一步、关联）。一段对话可产出 1-3 条原子笔记。
- 产出：蒸馏笔记草稿（Markdown + frontmatter，见附录 B.1）。

### 8.7 归类 Classify
- 策略：**全 LLM 分类**（确认结果）——由 LLM 读对话/笔记内容判定所属项目/主题。
- 动作：LLM（经 LiteLLM）按附录 C.3 prompt 输出项目归属 + 主题标签 + parent MOC；写入 frontmatter，生成指向项目 MOC 与原始存档的双链。
- 产出：归好类、可放进 Notes 层的笔记。
- **设计要点**：维护一份"已知项目清单"（`meta/project-registry.yaml`）喂给分类提示词，减少漂移；无法归类的项目字段返回 `未归类` 并打 `#未归类` 待人工处理。

### 8.8 索引 Index
- 动作：生成/更新 MOC（Map of Content）——项目索引页、时间线索引、标签索引，串起两层。
- 产出：Obsidian 里可直接导航的索引笔记。

### 8.9 提交 Commit & Push
- 动作：`git add` 变更 → commit（规范化 message，含来源机器与日期）→ `git pull --rebase`（或 merge）→ `git push`。
- **pre-commit 钩子（硬性）**：push 前必跑一道密钥扫描钩子作为硬闸门，命中疑似未脱敏密钥则**阻断提交**。详见 §10.4。
- 产出：云端仓库更新。详见 §11 同步与双端策略。

### 8.10 笔记演进：拆分与合并（LLM 驱动）
随着记录增多，主题/项目笔记会变大变杂，或出现多条该合并的零碎笔记。这一步由 LLM 周期性地"重构"知识层，让结构跟着内容长。**这是一个独立于日常增量的低频维护阶段**（如每周或手动触发一次），不混在每日管线里跑。详见 §8a。

---

## 8a. 笔记演进机制（拆分 / 合并 / 重组）

> 对应反馈：随记录增加，主题或项目需要拆分或合并，交由 LLM 完成。

### 8a.1 设计原则
- **内容驱动结构**：先有笔记，结构（项目/主题/MOC）随笔记数量与关联密度演化，而非一开始就把分类定死。
- **低频、可回滚、人在闭环**：重构改动面大、易误伤双链，因此**默认产出"重构提案"，经人工确认后才执行**；所有改动走 Git，天然可回滚。
- **链接不断裂优先**：任何拆分/合并都必须同步修复双链与 frontmatter 引用，做到"结构变了，链接还连得上原文"。

### 8a.2 触发信号（规则先筛，LLM 再判）
管线先用规则扫描出"候选"，再交 LLM 判断是否真的该动（采纳调研得到的成熟阈值）：

**拆分候选信号**
- 单条笔记 **> ~800 词** 或 **覆盖 ≥3 个明显不同的子主题**；
- 多条其他笔记只链向这条笔记的**某一小节**（说明该小节应独立成笔记）；
- 一个项目/主题下笔记数膨胀且 MOC 已无法清晰导航。

**合并候选信号**
- 多条**高度相似/重复**的原子笔记（标题、标签、内容指纹相近）；
- 长期**孤立**（几乎不被链接、不被浏览）且能归入某条已有笔记；
- 一组"探索性"笔记最终收敛到一个结论（保留决策笔记，其余降级/归档）。

**重组候选信号**
- 某主题笔记数达到阈值（如 ≥10 条）但无 MOC → 建议新建 MOC；
- 大量笔记被归到 `#未归类` 或同一个过载的项目 → 建议拆出新项目/主题。

### 8a.3 执行流程
1. **扫描**：规则层产出候选清单（拆/合/重组三类）。
2. **判定**：LLM 读候选笔记全文 + 其入链出链，输出结构化"重构提案"（见 §8a.4）。
3. **提案落盘**：提案写入 `meta/refactor/proposals/<日期>.md`，**不直接改库**。
4. **人工确认**：Fizzy 在 Obsidian 里过一遍提案，勾选采纳/驳回（默认全部需确认）。
5. **执行**：对已采纳项，执行器做原子操作——
   - 拆分：按 LLM 给的切分点生成新笔记，原笔记保留指向新笔记的链接（仿 Note Composer 的"提取并保留反链"）；
   - 合并：合成目标笔记，被合并笔记转为**重定向占位**（保留旧文件名 + 一行 `已并入 [[新笔记]]`）避免外部链接 404；
   - 重组：移动文件 + 新建/更新 MOC。
6. **修链**：全库扫描 wikilink 与 frontmatter 中的 `[[...]]` 引用，统一改指新目标（**不能只依赖 Obsidian 自动改名——frontmatter 里的链接默认不一定被自动更新**，执行器要自己兜底）。
7. **提交**：作为一次独立 commit（message 标注 `refactor:` + 提案号），便于回溯与回滚。

### 8a.4 重构提案的结构（草案）
```yaml
# meta/refactor/proposals/2026-06-20.md 中的一项
- action: split            # split | merge | reorg
  confidence: high
  reason: "笔记 920 词，覆盖 pgvector 性能/成本/用例 3 个子主题"
  target: "[[pgvector-选型]]"
  into:                    # split 专用
    - title: "pgvector 性能基准"
      slice: "## 性能 段落"
    - title: "pgvector 成本对比"
      slice: "## 成本 段落"
    - title: "pgvector 适用场景"
      slice: "## 用例 段落"
  keep_backlink: true      # 原笔记保留指向新笔记的链接
  affected_links: ["[[meal-app-MOC]]", "[[litellm-路由]]"]  # 需修链的笔记
```
（合并/重组各有对应字段；执行器消费此结构。）

### 8a.5 边界
- LLM **只提议、不自动执行破坏性改动**；执行永远在人工确认之后。
- 单次重构限制改动规模（如一次最多处理 N 条），降低出错爆炸半径。
- 重组不动 `archive/` 原始存档层——**演进只发生在 `notes/` 知识层**，原始底稿永远按工具/时间稳定归档。

---

## 9. 存储与仓库布局

- **存储后端**：GitHub **私有仓库**（确认结果）。
- **隐私模型**：私有仓库访问控制 + 自动脱敏的**双重保险**——即便仓库意外泄露或日后误转公开也安全。

建议仓库目录结构（最终以设计文档为准）：

```
ai-knowledge-base/
├── README.md
├── archive/                      # 原始存档层：按 工具/时间
│   ├── claude-code/
│   │   └── 2026/06/2026-06-16__<会话id>.md (+ .json)
│   ├── claude-cowork/
│   ├── codex/
│   ├── codex-desktop/
│   ├── vscode-claude/
│   ├── web-claude/
│   └── web-chatgpt/
├── notes/                        # 蒸馏笔记层：按 项目/主题
│   ├── projects/
│   │   ├── meal-app/
│   │   ├── video-pipeline/
│   │   ├── investment/
│   │   └── vps-infra/
│   ├── topics/                   # 跨项目主题（如 prompt-eng、llm-infra）
│   └── _moc/                     # 索引页：项目 MOC、时间线、标签、_dashboard.md（统计看板）
├── meta/
│   ├── state/                    # 各机器各数据源的水位线、运行日志
│   │   ├── macos.json
│   │   └── windows.json
│   ├── stats/                    # 统计数据底座（显示层只读）
│   │   └── stats.json
│   ├── refactor/                 # 笔记演进：重构提案（人工确认后执行）
│   │   └── proposals/
│   └── project-registry.yaml     # 已知项目清单（喂给分类器）
├── .pre-commit-config.yaml       # 密钥扫描钩子（双端一致，硬闸门）
└── .obsidian/                    # Obsidian vault 配置（可选纳管）
```

要点：
- `archive/` 与 `notes/` 顶层分离，对应两层数据模型与两套组织维度。
- `meta/state/` **按机器名分文件**，双端各写各的水位线，天然无冲突。
- 整个仓库本身就是一个 **Obsidian vault**，拉下来直接打开即用。

---

## 10. 脱敏规范

策略：**高置信度规则脱敏**（确认结果）——宁可对"明显是密钥"的东西动手，不轻易碰普通代码字符串，避免误伤可读性。

### 10.1 识别范围（高置信优先）
- 常见密钥前缀：`sk-`、`sk-ant-`、`AKIA`（AWS）、`ghp_`/`gho_`/`github_pat_`、`xoxb-`/`xoxp-`（Slack）、`AIza`（Google）等。
- 结构化凭据：JWT（三段 base64）、私钥块（`-----BEGIN ... PRIVATE KEY-----`）、数据库连接串（`postgres://user:pass@host`）。
- 高熵字符串：长度与香农熵超阈值且上下文像凭据赋值（`token=`、`api_key:`、`password=`）的值。
- 第三方路由相关：cc-switch / 中转服务的 base_url + key 配置。

### 10.2 替换方式
- 替换为可识别占位符，保留类型信息便于阅读，如 `<REDACTED:OPENAI_KEY>`、`<REDACTED:JWT>`。
- 同一密钥用稳定 hash 后缀保证可追踪同一个值出现多处：`<REDACTED:AWS_KEY:#a1b2>`。
- 本地保留一份**脱敏映射表**（明文↔占位符），**绝不入库**，仅供 Fizzy 本机核对。

### 10.3 不做与边界
- **不做含 PII 的激进脱敏**（确认结果）：邮箱、IP、路径中的用户名等默认**不**替换，避免误伤代码与示例。若日后发现某类 PII 反复出现且敏感，再按需加规则。
- 误伤兜底：脱敏只替换匹配片段，不改其余正文；高置信规则集保守，倾向"少替换、不误伤"。
- 局限性坦白：规则脱敏**不可能 100% 覆盖**。这是为何仓库必须保持**私有**——脱敏是纵深防御的第二层，不是唯一防线。

> 安全声明：自动脱敏存在漏网风险。务必保持仓库私有，不要在此基础上转公开。若未来要公开任何内容，需对该子集做人工复核。

### 10.4 pre-commit 密钥闸门（硬性需求）
脱敏是管线内的"主动替换"，pre-commit 钩子是"push 前的最后一道被动防线"，**两者都要**。

- **定位**：每次 commit 前自动运行，对**暂存区内容**做密钥扫描；命中疑似未脱敏密钥则**中止提交**，打印命中位置。
- **实现方向**（设计阶段定具体工具）：用成熟的密钥扫描器（如 gitleaks / detect-secrets 一类）配 `.pre-commit` 钩子；规则集与 §10.1 的脱敏规则保持同源，避免两套标准打架。
- **双端一致**：Mac 与 Windows 都装同一套钩子配置，纳入仓库（如 `.pre-commit-config` + 安装脚本），换机即用。
- **绕过策略**：默认**不允许** `--no-verify` 跳过；确需放行（如脱敏占位符被误判）走显式白名单/baseline，而非关闭钩子。

---

## 11. 同步与双端策略

- **触发机制**：**定时任务为主 + 手动补**（确认结果）。
  - macOS：`launchd` / `cron` 每日定时跑管线。
  - Windows：任务计划程序（Task Scheduler）每日定时跑。
  - 两端都提供一个手动触发入口（脚本/命令），需要时即时跑一次。
- **双端分工**：两台机器**做不同的任务、不在同一文件夹里工作**，各自只采集并加工**本机**数据源，推到仓库不同子目录（按工具/机器隔离）。
- **冲突处理**：因为两端写不同路径，正常情况下不冲突。提交流程统一为 **先 `pull --rebase` 再 `push`**，足以覆盖偶发交叉。`meta/state/` 按机器分文件进一步消除水位线冲突。
- **Obsidian 浏览**：任一机器 `git pull` 后用 Obsidian 打开仓库 vault 浏览/二次创作；Obsidian 内的手动编辑也作为一次正常 commit 同步回去。

> 说明：因蒸馏笔记是"知识层"、可能在任一端被人工编辑，约定**编辑前先 pull、编辑后及时 commit**，把交叉编辑窗口降到最小。

---

## 12. Obsidian 终端使用方式

- **版本**：Obsidian 免费版（个人使用免费），同步靠 Git 而非 Obsidian Sync。
- **LLM 接入**：管线侧的蒸馏/归类/演进统一经 **LiteLLM** 调用；Obsidian 端通过支持第三方 LLM 的社区插件（如 Copilot / Smart Connections 一类，设计阶段选）接入，可共用 LiteLLM 网关。
- **核心用法**：
  - 以 `notes/projects/*/` 下的项目 MOC 为入口，顺双链进到具体笔记与原始存档。
  - 用标签（`#工具`、`#项目`、`#主题`）做横切检索。
  - Graph view 看知识关联；本地全文搜索做兜底检索。
  - 在笔记上直接做二次创作（补充、提炼、合并），编辑结果随 Git 回流入库。
- **建议插件方向**（设计阶段确认）：Dataview（按 frontmatter 聚合项目笔记）、Git 插件（在 Obsidian 内一键 pull/commit/push）、LLM 对话插件。

---

## 12a. 统计与可观测性

知识库需要一个统计界面，既看"积累了多少"，也充当**管线健康面板**和**演进操作台**——把指标和 §8a 演进、§8.7 归类、§10 脱敏机制接起来，让面板可被据以行动，而非只看数字。

### 12a.1 设计原则：算与显示分离
- **计算**在管线内完成（每日跑批的最后一步），产出版本化的 `meta/stats/stats.json` 并提交进 Git。
- **显示层只读** `stats.json`，与计算解耦。好处：
  - 计算逻辑与语言无关、可单测；
  - `stats.json` 进 Git 后天然获得**历史趋势**（每日一个快照 / 从 git log 回溯），显示层无需自己存历史；
  - 显示层可替换（Obsidian 看板、独立 HTML、未来的 artifact）而底层只有一份真相。

### 12a.2 展示形式：Obsidian 原生看板（确认结果）
- 主选 **Obsidian 原生看板**：在 vault 内做一个 `notes/_moc/_dashboard.md`，用 Dataview 计数 + Dataview JS / Obsidian Charts 画图；趋势类图表读 `meta/stats/stats.json` 喂数据。
- 活在日常使用的地方、零额外服务、随笔记更新。
- **已知约束**：Dataview 不自存历史（趋势靠 stats.json 补）；大库后 Dataview 查询会变慢——届时把重计算挪到管线侧、看板只读结果。
- 独立 HTML 报告 / Cowork artifact 作为**未来可选**展示层，共用同一份 `stats.json`，不在 v1 强制。

### 12a.3 指标清单（四类全收，标优先级）
**A. 管线健康（P0，最该盯）**
- 蒸馏产率、筛选通过率（留存/丢弃比——接近 0 或 100% 都说明筛选器标定歪了）。
- `#未归类` 积压数（涨 = 归类器漂移，该更新 `project-registry`）。
- 待蒸馏积压数 + 时滞（对话入 archive 到蒸馏的延迟）。
- 双机运行状态：每台机器上次成功跑批时间、解析失败数（专治"计划任务悄悄挂了"）。
- 脱敏命中数（按类型；某类突增 = 规则要补 / 安全信号）。

**B. 知识结构质量（P1）**
- 每项目/主题笔记数（知识往哪聚）。
- 孤儿笔记数 + 平均链接密度（密度低 = `related`/`parent` 没填，图没成网）。
- content-type 分布、低 confidence 笔记数（待验证结论堆了多少）。

**C. 演进可操作（P1，对接 §8a）**
- 待拆分笔记数（>800 词 / ≥3 主题）、待合并候选数。
- 看板从这里**一键触发**重构提案生成（§8a.3 步骤 1-2）。

**D. 规模趋势与成本（P2）**
- 对话/笔记总数，按 工具 / 机器 / 时间 的增长趋势。
- 仓库体积。
- LiteLLM token / 费用（蒸馏 + 归类 + 演进，按天累计）。

### v1（先打通端到端）
- 数据源全部接入（确认结果）：Claude Cowork/CLI、Codex CLI、Codex 桌面版、VSCode 插件、网页 Claude/ChatGPT（网页仅做**存量一次性导入**，增量留口不实现）。
- 完整管线：采集→清洗（去 thinking）→高置信脱敏→去重→原始存档层。
- 筛选 + LLM 蒸馏 + 全 LLM 归类 → 蒸馏笔记层（项目/主题组织）。
- 笔记演进机制（拆分/合并/重组，LLM 提案 + 人工确认）。
- 全量回填 + 每日增量；定时任务 + 手动补；双端 Git 同步。
- pre-commit 密钥闸门（硬性）。
- 管线产出 `meta/stats/stats.json`；Obsidian 原生看板（`_dashboard.md`，Dataview + Charts）展示统计与可观测性。
- Obsidian vault 可用，含项目 MOC 与基本索引。
- LLM 接入统一走 **LiteLLM** 集成（蒸馏/归类/演进共用，不自建路由）。

### v2（增强）
- 网页对话**增量自动导出**（补上定期导出 + 投递的调度/提醒，管线侧已预留入口）。
- 浏览器自动化采集（若届时仍有手动导出痛点，再评估 ToS 风险）。
- 向量检索 / 语义搜索后端（本地或服务化），增强跨库检索。
- 更智能的去重与跨工具会话合并（同一问题在不同工具的讨论聚合）。
- 蒸馏质量评估与人工复核回路。
- 自动主题聚类、知识图谱增强（实体-关系抽取，超出 frontmatter+Dataview 的层级）。

---

## 14. 风险与开放问题

| # | 风险/问题 | 影响 | 处置 |
|---|---|---|---|
| R1 | Codex / VSCode 插件 / Codex 桌面版落盘路径与格式社区文档不足 | 采集 adapter 写不准 | **交实施者在两台机器上实测并改成有效路径**，回填 §6 路径表；adapter 路径可配置 |
| R2 | Windows 下第三方路由（cc-switch）与 `Claude-3p` 等非标准目录 | 路径漂移、漏采 | adapter 支持可配置多路径 + 通配扫描 |
| R3 | Claude 桌面版 Windows（MSIX）持久化 bug | 部分会话采不到 | 实测确认；必要时切 Win32 版 |
| R4 | thinking 字段名/结构跨版本变化 | 清洗漏删思考过程 | 清洗按"类型块"而非硬编码字段；加回归校验 |
| R5 | 脱敏漏网 | 密钥进仓库 | 保持私有仓库；高置信规则 + 本地映射表核对；**pre-commit 密钥闸门（硬性，见 §10.4）** |
| R6 | LLM 蒸馏/归类/演进成本与质量 | 成本上升或归类漂移 | 筛选后再蒸馏；维护项目清单；`#未归类` 兜底；演进走人工确认 |
| R7 | 网页导出靠手动 | 网页对话增量缺失 | **v1 只做存量一次性导入；增量留口不实现**，v2 再补调度 |
| R8 | 开源导出工具失效/格式变更 | 网页对话解析失败 | 锁版本；解析失败保留原始包不丢数据 |
| R9 | 笔记演进误伤双链 | 链接断裂、结构错乱 | 提案+人工确认；执行器兜底修 frontmatter 链接；限单次规模；不动 archive 层 |

**已拍板的决策（原开放问题）**：
1. **第三方 LLM 选型与中转**：用 **LiteLLM** 这类集成品统一接入，不自建路由；蒸馏/归类/演进共用。具体模型与预算实施时按 LiteLLM 配置灵活切换。
2. **蒸馏笔记模板字段**：基于 PKM 调研已定，见附录 B（永久笔记五要素 + frontmatter 字段）。
3. **网页对话导出**：v1 一次性存量导入，增量留口不实现（见 R7、§13）。
4. **pre-commit 密钥闸门**：**确定要做**，硬性需求（见 §10.4）。

**仍待实施阶段细化（非阻塞）**：
- 各数据源的真实落盘路径与格式（交实施者实测回填，见 R1）。
- LiteLLM 具体模型选择与成本上限（运行时可调）。
- 开源网页导出工具的最终选型与锁定版本。

---

## 15. 验收标准

v1 视为达成，当且仅当：

1. 在两台机器上各跑一次回填，各数据源（含 Codex CLI 与桌面版）的历史对话都进入 `archive/`，且**抽查无 thinking 残留**；网页对话完成**存量一次性导入**。
2. 抽查若干含已知密钥的对话，确认密钥已被替换为占位符且**本地映射表**能还原；**pre-commit 闸门**能拦下一个故意混入的明文密钥。
3. 有价值对话被蒸馏成原子笔记（一段对话按主题拆成 1-3 条），落在正确的 `notes/projects/*`，每条**能双链回原始存档**，frontmatter 符合附录 B。
4. 触发一次**笔记演进**：管线产出拆分/合并提案到 `meta/refactor/`，人工确认后执行，且执行后**双链无断裂**。
5. 定时任务在两端按日触发；手动触发入口可用；LLM 调用经 LiteLLM。
6. 任一机器 `git pull` 后用 Obsidian 打开，能从项目 MOC（Dataview 动态列表）导航到笔记再到原文，标签检索可用。
7. 跑批后生成 `meta/stats/stats.json`，Obsidian 看板能展示规模/健康/质量/演进/成本五类指标，且健康类指标（如 `#未归类` 积压、双机上次跑批时间）数值正确。
8. 连续运行数日，增量只处理新增对话，**无重复入库**，双端无 Git 冲突。

---

## 附录 A：内部标准对话 schema（草案）

```json
{
  "id": "稳定会话id",
  "source": "claude-code | claude-cowork | codex | codex-desktop | vscode-claude | web-claude | web-chatgpt",
  "host": "macos | windows",
  "model": "如 claude-opus-4 / gpt-4o，尽力提取",
  "started_at": "ISO8601",
  "ended_at": "ISO8601",
  "project_hint": "采集时能拿到的工作目录/仓库名（供归类参考）",
  "messages": [
    { "role": "user|assistant|tool", "text": "清洗后正文（已去 thinking）", "ts": "ISO8601" }
  ],
  "meta": { "message_count": 0, "redacted": true, "token_estimate": 0 }
}
```

## 附录 B：蒸馏笔记模板与 frontmatter

> 基于 PKM 调研（Zettelkasten 原子笔记 + LYT/MOC + Obsidian Properties/Dataview 实践）设计。原则：原子化（一条笔记一个想法）、永久笔记五要素（核心观点 / 背景 / 关联 / 出处 / 可检索）、结构化关系放 frontmatter 供 Dataview 聚合。

### B.1 笔记正文模板
```markdown
---
title: {{核心想法，一句话}}
type: permanent-note            # permanent-note | moc | decision-log
status: active                  # active | draft | archived | superseded
created: {{YYYY-MM-DD}}
source-sessions:                # 双链回原始存档（可多条）
  - "[[2026-06-16__<会话id>]]"
source-type: ai-conversation
host: macos                     # macos | windows
project: "[[项目:meal-app]]"
parent: "[[meal-app-MOC]]"      # 所属 MOC（导航上位）
tags: [backend, pgvector]
related: ["[[litellm-路由选型]]"]   # 同类/相关横向关联
conflicts-with: []              # 对立/被取代的方案（可空）
content-type: decision-log      # decision-log | comparison | how-to | concept | troubleshooting
confidence: high                # high | medium | low（结论是否还需验证）
---

## 核心观点
{{用自己的语言，1-3 句话讲清这条笔记唯一的那个想法}}

## 背景 / 为什么重要
{{问题从哪来、在项目里的角色、为什么值得记}}

## 详细内容
{{对话里的关键细节、对比、取舍、代码片段——剪裁过的，不是全文转录}}

## 决策 / 下一步
{{决策类：最终结论 + 理由；探索类：悬而未决的点 + 下一步动作}}

## 关联
- 原文：{{source-sessions 双链}}
- 相关：{{related 双链}}
```

### B.2 frontmatter 字段说明
| 字段 | 必填 | 作用 | 备注 |
|---|---|---|---|
| `title` | ✓ | 笔记标题=核心想法 | 一句话，避免泛标题 |
| `type` | ✓ | 笔记种类 | 区分普通笔记 / MOC / 决策日志 |
| `status` | ✓ | 生命周期 | `superseded` 用于被合并/取代的笔记 |
| `created` | ✓ | 创建日期 | `YYYY-MM-DD`，Dataview 可排序 |
| `source-sessions` | ✓ | 回溯原始存档 | 双链数组，保证可追溯 |
| `project` | ✓ | 所属项目 | 全 LLM 归类产出 |
| `parent` | ✓ | 所属 MOC | 导航上位，Dataview 按此分组 |
| `tags` | ✓ | 横切维度 | 跨项目检索 |
| `related` | – | 横向同类关联 | 表达"相关但非上下位" |
| `conflicts-with` | – | 对立/取代关系 | 便于对比与演进追踪 |
| `content-type` | ✓ | 内容形态 | 驱动 MOC 里的分组查询 |
| `confidence` | ✓ | 结论可信度 | `low`=待验证，提醒复查 |

### B.3 关系类型约定（怎么连知识）
- **上下位（导航）→ `parent`**：笔记 → 其 MOC，MOC → 更上层 MOC。
- **横向同类 → `related` + `tags`**：两条都讲某主题的笔记互相 `related`，并共享标签，靠 Dataview 聚合成"系列"。
- **对立/取代 → `conflicts-with` + `status: superseded`**：方案 A 被 B 取代时，A 标 superseded 并 `conflicts-with: [[B]]`。
- **原子粒度**：单条笔记 > ~800 词或覆盖 ≥3 个子主题就该拆（见 §8a）。

### B.4 MOC 模板（项目/主题索引页，type: moc）
```markdown
---
title: meal-app 项目 MOC
type: moc
project: "[[项目:meal-app]]"
created: {{YYYY-MM-DD}}
---

## 决策
```dataview
TABLE confidence, created
WHERE contains(project, "meal-app") AND content-type = "decision-log"
SORT created DESC
```

## 对比分析
```dataview
TABLE related
WHERE contains(project, "meal-app") AND content-type = "comparison"
```

## 全部笔记
```dataview
LIST WHERE contains(project, "meal-app") SORT created DESC
```

## 未决项
- [ ] {{待办}}
```
MOC 框架由管线创建，内容用 Dataview 动态填充，免去手工维护链接列表。

---

## 附录 C：各阶段 LLM Prompt 设计

> 模型统一走 LiteLLM 接入。以下为 prompt 骨架，实施时按所选模型微调；均要求**结构化输出（JSON/YAML）**便于管线消费，并强调"用自己的话、可追溯、不臆造"。

### C.1 筛选 Prompt（判断对话是否值得蒸馏）
```
你是知识库的筛选器。判断下面这段 AI 对话是否包含值得长期沉淀的知识。

值得沉淀：包含明确的决策与理由、可复用的解法、踩坑与排查过程、概念澄清、选型对比。
不值得：纯闲聊、一次性事务、反复试错无结论、纯命令执行无洞见。

只输出 JSON：
{"keep": true/false, "reason": "一句话", "rough_topics": ["..."]}

【对话】
{{cleaned_conversation}}
```

### C.2 蒸馏 Prompt（对话 → 一条或多条原子笔记）
```
你是 Zettelkasten 蒸馏助手。把下面这段 AI 对话提炼成原子永久笔记。

规则：
1. 一条笔记只讲一个想法。若对话含多个不同主题/决策，拆成多条（通常 1-3 条）。
2. 单条笔记正文控制在 ~500 词内；超 800 词或混了 ≥3 个子主题必须再拆。
3. 用你自己的话重述，禁止整段复制对话原文。
4. 区分「已确定的决策」与「仍在探索的想法」：探索类 confidence 标 medium/low。
5. 涉及方案对比时，每个被对比对象可独立成笔记，并用 related 互链。
6. 不要臆造对话里没有的结论；信息不足就如实写在「下一步」。

每条笔记按附录 B.1 模板输出（YAML frontmatter + 正文五段）。
project 字段留空（由下游归类填）。source-sessions 用占位 {{SESSION_REF}}。

只输出一个 JSON 数组，每个元素：
{"title": "...", "frontmatter": {...}, "body_markdown": "..."}

【项目背景提示】{{project_hint}}
【对话】{{cleaned_conversation}}
```

### C.3 归类 Prompt（全 LLM 判定项目/主题）
```
你是知识库归类器。给下面这条笔记判定所属项目与主题标签。

可选项目（来自 project-registry）：
{{known_projects_list}}

规则：
1. 优先归入已知项目；都不贴合时 project 返回 "未归类"（不要硬塞）。
2. 可同时给 1-3 个主题标签（topics），用于横切检索。
3. 给出 parent MOC 建议（通常是 "<项目>-MOC"）。
4. 输出归类置信度。

只输出 JSON：
{"project": "[[项目:xxx]]", "parent": "[[xxx-MOC]]", "topics": ["..."], "confidence": "high|medium|low", "reason": "一句话"}

【笔记】
{{note_title_and_body}}
```

### C.4 演进 Prompt（拆分/合并/重组提案）
```
你是知识库重构顾问。基于候选笔记及其入链/出链，提出重构建议。只提议，不执行。

判断标准：
- 拆分：单条 >800 词或覆盖 ≥3 个子主题；或多条笔记只引用其某一小节。
- 合并：内容高度重复；或长期孤立且可并入某条已有笔记；或一组探索笔记已收敛到结论。
- 重组：某主题笔记 ≥10 条但无 MOC（建新 MOC）；或某项目过载（拆新项目/主题）。

对每条建议给出 confidence 与 reason；拆分要给切分点，合并要指明保留哪条、其余转重定向，重组要给目标结构。
保护规则：只动 notes/ 知识层，不动 archive/；列出所有需要修链的笔记。

只输出 JSON 数组，每个元素按附录 §8a.4 的提案结构。

【候选笔记（含全文与链接关系）】
{{candidate_notes_with_links}}
```

### C.5 Prompt 设计通则
- **结构化输出**：一律 JSON/YAML，禁止自由散文，方便管线解析与校验（解析失败则重试或转人工）。
- **可追溯**：蒸馏笔记必须带 `source-sessions`，杜绝"无源结论"。
- **反臆造**：明确指示"信息不足就说不足"，宁缺毋造。
- **人在闭环**：归类的 `未归类` 与演进的"提案不自动执行"都是有意的安全阀。
- **低温度**：蒸馏/归类/演进用较低 temperature，求稳定可复现。

---

## 附录 D：统计数据 `stats.json`（草案）

管线每日跑批末尾生成，写入 `meta/stats/stats.json` 并提交进 Git；显示层（Obsidian 看板）只读此文件。趋势数据可由每日快照累积，或显示层从 git 历史回溯。

```json
{
  "generated_at": "2026-06-16T23:30:00+08:00",
  "schema_version": 1,
  "scale": {
    "conversations_total": 0,
    "notes_total": 0,
    "by_source": { "claude-code": 0, "claude-cowork": 0, "codex": 0, "codex-desktop": 0, "vscode-claude": 0, "web-claude": 0, "web-chatgpt": 0 },
    "by_host": { "macos": 0, "windows": 0 },
    "repo_size_mb": 0
  },
  "pipeline_health": {
    "filter_pass_rate": 0.0,
    "distill_yield": 0.0,
    "unclassified_backlog": 0,
    "pending_distill": 0,
    "distill_lag_hours_p50": 0,
    "redaction_hits_by_type": { "openai_key": 0, "aws_key": 0, "jwt": 0, "private_key": 0, "db_uri": 0 },
    "per_host_runs": {
      "macos":   { "last_success_at": "ISO8601", "parse_failures": 0 },
      "windows": { "last_success_at": "ISO8601", "parse_failures": 0 }
    }
  },
  "knowledge_quality": {
    "notes_by_project": { "meal-app": 0, "video-pipeline": 0, "investment": 0, "vps-infra": 0, "未归类": 0 },
    "orphan_notes": 0,
    "avg_link_density": 0.0,
    "by_content_type": { "decision-log": 0, "comparison": 0, "how-to": 0, "concept": 0, "troubleshooting": 0 },
    "low_confidence_notes": 0
  },
  "evolution": {
    "split_candidates": 0,
    "merge_candidates": 0,
    "open_proposals": 0
  },
  "cost": {
    "llm_tokens_today": { "distill": 0, "classify": 0, "evolve": 0 },
    "llm_cost_usd_today": 0.0,
    "llm_cost_usd_mtd": 0.0
  },
  "trend": {
    "note": "可选：内嵌最近 N 天的关键指标快照数组，免去显示层回溯 git",
    "daily": [ { "date": "2026-06-15", "conversations_total": 0, "notes_total": 0, "unclassified_backlog": 0 } ]
  }
}
```

字段对应 §12a.3 的四类指标（scale=D规模 / pipeline_health=A健康 / knowledge_quality=B质量 / evolution=C演进 / cost=D成本）。实施时按需增删，`schema_version` 用于显示层兼容判断。


