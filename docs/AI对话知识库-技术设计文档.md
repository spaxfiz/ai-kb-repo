# 个人 AI 对话知识库 — 技术设计文档

> 版本 v0.1（草案）· 2026-06-16 · 作者协作：Fizzy + Claude
> 配套需求文档：`AI对话知识库-需求文档.md`（v0.3）
> 状态：架构决策已对齐，进入详细设计

---

## 0. 文档说明

本文档把需求文档里的"做什么"翻译成"怎么做"，定义技术栈、模块边界、数据契约、关键算法与目录结构，作为编码的直接依据。需求层面的决策（双层数据模型、九步管线、脱敏策略等）不在此重复论证，只在实现层面展开。

凡需求文档标 **【待实测校准】** 的落盘路径，本文档同样视为运行期配置项，不硬编码。

---

## 1. 架构总览

### 1.1 顶层架构
系统是一个**本地运行的单向数据管线 + Git 同步的云端仓库 + Obsidian 只读/创作终端**。两台机器（macOS / Windows）各跑一份相同的代码，靠本地 config 区分行为，把本机数据加工后推到同一个 GitHub 私有仓库。

```
┌────────────── 每台机器（macOS / Windows）──────────────┐
│                                                          │
│  数据源落盘  ──►  ai-kb CLI 编排器（Python）             │
│  + 网页导出       ├─ collect   采集 → 本地暂存            │
│  投递目录         ├─ clean     清洗（去 thinking）        │
│                   ├─ redact    脱敏（高置信规则）         │
│                   ├─ dedupe    去重                       │
│                   ├─ archive   写原始存档层               │
│                   ├─ filter    筛选（规则+轻量LLM）       │
│                   ├─ distill   蒸馏（LiteLLM）            │
│                   ├─ classify  归类（LiteLLM）            │
│                   ├─ index     生成 MOC / 看板数据         │
│                   ├─ stats     产出 stats.json            │
│                   ├─ evolve    演进提案（低频，LiteLLM）  │
│                   └─ sync      pull --rebase → push       │
│                                                          │
│   工作状态：SQLite（本地，不入 Git）                      │
│   配置：config.local.toml（本地，不入 Git）              │
└────────────────────────┬─────────────────────────────────┘
                         │ git push / pull
                         ▼
              GitHub 私有仓库（知识库 vault）
                         │
                         ▼
              Obsidian（任一机器 pull 后浏览/创作）
```

### 1.2 分层与职责
| 层 | 职责 | 关键产物 |
|---|---|---|
| **Adapter 层** | 把各工具异构落盘格式收敛成标准对话 | `RawConversation` |
| **Processing 层** | 清洗 / 脱敏 / 去重 | `CleanConversation` |
| **Archive 层** | 写原始存档（md+json，按工具/时间） | `archive/**` 文件 |
| **Knowledge 层** | 筛选 / 蒸馏 / 归类 / 演进 | `Note`、`notes/**` 文件 |
| **Index/Stats 层** | MOC、看板数据、统计 | `_moc/**`、`stats.json` |
| **Sync 层** | Git 提交、pull/push、pre-commit | 远端仓库更新 |
| **Orchestration 层** | CLI、阶段串联、状态机、日志 | `ai-kb` 命令 |

### 1.3 核心设计约束
- **幂等**：每个阶段重复运行结果一致；用内容哈希与状态表保证。
- **阶段可单独重跑**：阶段间通过 SQLite 状态 + 暂存文件解耦，任一阶段失败可单独重试，不必从头跑。
- **本地状态不入 Git**：SQLite 与映射表只在本机；进 Git 的只有脱敏后的产物与 JSON 摘要。
- **人在闭环**：归类 `未归类` 兜底、演进提案需人工确认——破坏性/不确定操作不自动落地。
- **可观测**：每次 run 落一条运行记录，stats 汇总进看板。

---

## 2. 技术栈与依赖

| 关注点 | 选型 | 说明 |
|---|---|---|
| 语言 | **Python 3.12** | 双端一致 |
| 依赖/环境管理 | **uv** | 快、可锁定；双端 `uv sync` 即用 |
| CLI 框架 | **Typer** | 阶段即子命令，自带帮助与类型校验 |
| 数据校验 | **Pydantic v2** | 所有数据契约（对话/笔记/stats/config）用 model 定义 |
| 本地状态 | **SQLite**（标准库 `sqlite3`） | 工作索引：去重指纹、水位线、队列、run 记录 |
| LLM 接入 | **LiteLLM** | 统一网关，蒸馏/归类/筛选/演进共用 |
| 配置 | **TOML**（`tomllib` 读 + pydantic 校验） | `config.local.toml` 本地 |
| 密钥扫描 | **detect-secrets** 或 **gitleaks** | pre-commit 闸门，设计阶段二选一（见 §10） |
| 测试 | **pytest** + **pytest-cov** | 单元 + 集成 |
| 质量 | **ruff**（lint+format）、**mypy** | CI 与 pre-commit 双跑 |
| 日志 | **structlog** | 结构化日志，便于排查与 stats |
| Markdown/YAML | **python-frontmatter**、**ruamel.yaml** | 读写带 frontmatter 的笔记 |

依赖原则：能用标准库不引三方；三方依赖在 `pyproject.toml` 锁定版本（呼应需求里"依赖钉版本"）。

---

## 3. 仓库与代码布局

代码与知识库**分两个仓库**：代码仓（本设计的实现）独立，知识库仓是数据产物（需求文档 §9 的布局）。理由：代码迭代与数据积累节奏不同；知识库仓可保持纯净（无 Python 包袱），Obsidian 打开干净。

### 3.1 代码仓布局
```
ai-kb/
├── pyproject.toml                # uv + 依赖锁定
├── README.md
├── config.example.toml           # 配置模板（入 Git）
├── config.local.toml             # 本机实际配置（gitignore）
├── src/ai_kb/
│   ├── __init__.py
│   ├── cli.py                    # Typer 入口，定义各阶段子命令
│   ├── config.py                 # 配置加载与校验（pydantic）
│   ├── models.py                 # 数据契约：RawConversation/CleanConversation/Note/Stats
│   ├── state/
│   │   ├── db.py                 # SQLite 连接、迁移
│   │   └── schema.sql            # 表定义
│   ├── adapters/
│   │   ├── base.py               # SourceAdapter 抽象基类
│   │   ├── claude_code.py
│   │   ├── claude_cowork.py
│   │   ├── codex_cli.py
│   │   ├── codex_desktop.py
│   │   ├── vscode.py
│   │   └── web_export.py         # 网页导出包解析
│   ├── pipeline/
│   │   ├── collect.py
│   │   ├── clean.py
│   │   ├── redact.py
│   │   ├── dedupe.py
│   │   ├── archive.py
│   │   ├── filter.py
│   │   ├── distill.py
│   │   ├── classify.py
│   │   ├── index.py
│   │   ├── stats.py
│   │   └── evolve.py
│   ├── llm/
│   │   ├── client.py             # LiteLLM 封装：重试、结构化输出校验
│   │   └── prompts/              # 四段 prompt 模板（筛选/蒸馏/归类/演进）
│   ├── sync/
│   │   └── git_sync.py           # pull --rebase / push 封装
│   └── notes/
│       ├── writer.py             # 笔记/MOC 读写（frontmatter）
│       └── linkfix.py            # 双链与 frontmatter 链接修复（演进用）
└── tests/
    ├── fixtures/                 # 各工具样例落盘文件
    ├── test_adapters/
    ├── test_pipeline/
    └── test_llm/
```

### 3.2 知识库仓布局
见需求文档 §9（`archive/`、`notes/`、`meta/`）。本机的 SQLite 与映射表**不**放在知识库仓内（避免误提交），放在代码仓外的本地数据目录（见 §5 配置）。

---

## 4. 数据契约（Pydantic 模型）

所有跨阶段传递的数据用 Pydantic v2 model 定义，作为阶段间的硬契约；落盘的 JSON 即 model 的序列化。

### 4.1 对话模型
```python
# models.py
from pydantic import BaseModel, Field
from datetime import datetime
from enum import StrEnum

class Source(StrEnum):
    claude_code = "claude-code"
    claude_cowork = "claude-cowork"
    codex = "codex"
    codex_desktop = "codex-desktop"
    vscode_claude = "vscode-claude"
    web_claude = "web-claude"
    web_chatgpt = "web-chatgpt"

class Role(StrEnum):
    user = "user"; assistant = "assistant"; tool = "tool"

class Message(BaseModel):
    role: Role
    text: str                       # 清洗后正文（已去 thinking）
    ts: datetime | None = None
    tool_name: str | None = None    # role=tool 时的工具名

class RawConversation(BaseModel):
    """Adapter 输出：尚未清洗/脱敏。"""
    id: str                         # 稳定会话 id（见 §6.2 生成规则）
    source: Source
    host: str                       # macos | windows
    model: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    project_hint: str | None = None # 工作目录/仓库名，供归类参考
    raw_messages: list[dict]        # 保留原始结构，清洗阶段消费
    source_path: str                # 原始文件路径（排查用，不入库）

class CleanConversation(BaseModel):
    """清洗+脱敏+去重后，写入 archive 层的规范形态。"""
    id: str
    source: Source
    host: str
    model: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    project_hint: str | None = None
    messages: list[Message]
    content_hash: str               # 去重指纹（见 §7.4）
    redacted: bool = True
    message_count: int = 0
    token_estimate: int = 0
```

### 4.2 笔记模型
```python
class NoteFrontmatter(BaseModel):
    title: str
    type: str = "permanent-note"        # permanent-note | moc | decision-log
    status: str = "active"              # active|draft|archived|superseded
    created: str                        # YYYY-MM-DD
    source_sessions: list[str] = []     # ["[[2026-06-16__<id>]]"]
    source_type: str = "ai-conversation"
    host: str | None = None
    project: str | None = None          # "[[项目:meal-app]]"，未归类时为 None
    parent: str | None = None           # "[[meal-app-MOC]]"
    tags: list[str] = []
    related: list[str] = []
    conflicts_with: list[str] = Field(default_factory=list, alias="conflicts-with")
    content_type: str = "concept"       # decision-log|comparison|how-to|concept|troubleshooting
    confidence: str = "medium"          # high|medium|low

    model_config = {"populate_by_name": True}  # 支持 conflicts-with 别名

class Note(BaseModel):
    frontmatter: NoteFrontmatter
    body_markdown: str                  # 五段正文（核心观点/背景/详细/决策/关联）
    slug: str                           # 文件名（不含扩展名）
    rel_path: str | None = None         # notes/projects/... 相对路径，归类后填
```

字段与命名严格对齐需求文档附录 B；`conflicts-with` 用别名是因为 Python 标识符不能含连字符，而 Obsidian/Dataview 约定用连字符。

### 4.3 其它模型
- `RedactionHit`：`{kind, placeholder, value_hash, location}` —— 落本地映射表。
- `RefactorProposal`：对齐需求文档 §8a.4，演进阶段产出。
- `Stats`：对齐需求文档附录 D（`scale/pipeline_health/knowledge_quality/evolution/cost/trend`）。
- `RunRecord`：一次 CLI 运行的元数据，落 SQLite。

---

## 5. 配置（config.local.toml）

每台机器一份本地配置，**不入 Git**（仅 `config.example.toml` 入 Git）。Pydantic 校验。

```toml
host = "macos"                          # 标识本机
data_repo_path = "~/vaults/ai-kb"       # 知识库数据仓（vault）本地路径
local_state_dir = "~/.ai-kb"            # SQLite + 脱敏映射表（不入任何仓）

[sources.claude_code]
enabled = true
paths = ["~/.claude/projects"]          # 【待实测校准】，支持多路径
glob = "**/*.jsonl"

[sources.claude_cowork]
enabled = true
paths = ["~/Library/Application Support/Claude"]   # 【待实测】
# Windows 端在 windows.toml 里写 %LOCALAPPDATA%/Claude-3p/... 实测值

[sources.web_export]
enabled = true
inbox = "~/ai-kb-inbox"                 # 网页导出投递目录

[llm]
distill_model = "claude-sonnet-4"       # 经 LiteLLM 路由
classify_model = "claude-haiku-4"
filter_model = "claude-haiku-4"
evolve_model = "claude-sonnet-4"
temperature = 0.2
max_retries = 3

[redaction]
mode = "high-confidence"                # 高置信规则脱敏
extra_patterns = []                     # 自定义正则

[evolve]
split_word_threshold = 800
split_topic_threshold = 3
max_actions_per_run = 10
```

配置加载：`tomllib` 读 → `AppConfig` Pydantic model 校验 → 路径 `expanduser`/`resolve`。缺路径或非法值在启动时即报错，不留到运行中途。

---

## 6. Adapter 层（异构 → 标准对话）

Adapter 是吸收"格式不确定性"的隔离层。新增工具 = 加一个 adapter + 一段配置，不动主干。

### 6.1 抽象基类
```python
# adapters/base.py
from abc import ABC, abstractmethod
from collections.abc import Iterator
from pathlib import Path

class SourceAdapter(ABC):
    source: Source

    @abstractmethod
    def discover(self, since: float | None) -> Iterator[Path]:
        """扫描配置路径，产出 mtime > since 的候选文件。"""

    @abstractmethod
    def parse(self, path: Path) -> Iterator[RawConversation]:
        """解析一个文件 → 一个或多个 RawConversation。"""

    def fingerprint(self, path: Path) -> str:
        """文件级指纹（路径+mtime+size），用于跳过未变更文件。"""
```

注册表：`ADAPTERS: dict[Source, type[SourceAdapter]]`，CLI 按配置里 `enabled` 的源实例化。

### 6.2 各 adapter 要点
- **claude_code**：jsonl，每行一条消息。**清洗在 clean 阶段做**，adapter 只负责把行聚合成会话并保留原始结构。会话 id 用文件名/`sessionId` 字段；缺失则用 `source + 首条消息时间 + 文件路径` 的 sha1。thinking 块识别：content 数组里 `type == "thinking"` 的项（**字段名以实测为准**，见 §6.3）。
- **claude_cowork**：结构近似 claude_code，可能含附件目录；附件路径记进 `project_hint` 或忽略（v1 不入库附件正文）。
- **codex_cli / codex_desktop**：格式【待实测】。adapter 先实现"宽松解析"——能认出的字段填，认不出的进 `raw_messages` 透传，由 clean 阶段决定取舍。
- **vscode**：globalStorage 下的 jsonl/json【待实测】，扩展 id 可配。
- **web_export**：解析官方导出包（ChatGPT 的 `conversations.json` / Claude 导出），一个包可含多会话；按导出包内会话 id 去重，天然支持增量留口（需求 R7）。

### 6.3 应对"路径/格式未知"
`scripts/probe_paths.py` 在两台机器跑，输出各源实际路径、文件样例、字段结构，回填 config 与 adapter。**这是实现的第 0 步**（呼应需求 R1）。每个 adapter 配 `tests/fixtures/` 下的真实样例做快照测试，格式变更能被测试捕获。

---

## 7. 本地状态层（SQLite）

SQLite 文件放 `local_state_dir`，**不入任何 Git 仓**；可随时重建（重扫即可恢复）。双端各自持有，互不干扰。

### 7.1 表结构
```sql
-- state/schema.sql
CREATE TABLE IF NOT EXISTS source_files (    -- 已处理文件，增量跳过
  source TEXT, path TEXT, fingerprint TEXT,
  last_seen REAL, PRIMARY KEY (source, path)
);
CREATE TABLE IF NOT EXISTS conversations (   -- 会话级去重与状态
  conv_id TEXT PRIMARY KEY, source TEXT, content_hash TEXT,
  archived_at REAL, distilled INTEGER DEFAULT 0,
  filtered_keep INTEGER, classified INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_conv_hash ON conversations(content_hash);
CREATE TABLE IF NOT EXISTS notes (           -- 笔记登记（演进/孤儿检测用）
  slug TEXT PRIMARY KEY, project TEXT, content_type TEXT,
  confidence TEXT, word_count INTEGER, created TEXT
);
CREATE TABLE IF NOT EXISTS runs (            -- 每次 CLI 运行记录
  run_id TEXT PRIMARY KEY, stage TEXT, host TEXT,
  started_at REAL, ended_at REAL, status TEXT,
  counts_json TEXT, error TEXT
);
```

### 7.2 水位线与去重
- **增量水位线**：取 `source_files.last_seen` 的每源最大值；discover 只产出 `mtime > 水位线` 或指纹变更的文件。
- **会话去重**：`content_hash` = 规范化消息序列（role+text，去空白/时间戳）的 sha256。入 archive 前查 `conversations` 表；命中则跳过或保留更完整的一版（消息数多者胜）。
- **跨工具近似去重**：v1 仅做精确 hash；近似（minhash）列入 v2，避免过早复杂化。

### 7.3 Git 里的可读摘要
SQLite 不入 Git，但每次 sync 在数据仓写一份人类可读 watermark 摘要到 `meta/state/<host>.json`（最后处理时间、各源计数），按机器名分文件，天然无冲突（呼应需求 §9/§11）。

---

## 8. 管线阶段实现

每个阶段是 `pipeline/` 下一个模块，暴露 `run(ctx: Context) -> StageResult`。`Context` 持有 config、SQLite 连接、logger。阶段读上一阶段的产物（暂存文件或 DB 标记），幂等写出。

### 8.1 collect
按 enabled 源实例化 adapter → `discover(since=水位线)` → 复制命中文件到 `local_state_dir/staging/`（不改原文件）→ 登记 `source_files`。产出本次清单。

### 8.2 clean（去 thinking 是重点）
`RawConversation.raw_messages` → `list[Message]`：
- **去 thinking**：丢弃 `type in {"thinking", "redacted_thinking"}` 的 content 块（**字段以实测为准，按"类型"判断而非硬编码位置**，呼应需求 R4）。
- 工具消息：保留 `tool_name` + 结果摘要，超大 payload（>N KB）截断留首尾。
- 丢弃空轮次、纯系统噪声、心跳。
- 估算 token（`len/4` 粗算或 tiktoken，可选）。
产出 `CleanConversation`（尚未脱敏）。**用快照测试**：fixture 原始 jsonl → 期望清洗结果。

### 8.3 redact（见 §9 详述）
对每条 message.text 跑脱敏规则；命中写本地映射表；产出脱敏后的 `CleanConversation`，`redacted=True`。

### 8.4 dedupe + archive
算 `content_hash` → 查 `conversations` 表 → 新会话或更完整版才写 archive：
- 路径：`archive/<source>/<YYYY>/<MM>/<YYYY-MM-DD>__<conv_id>.md`（+ `.json`）。
- `.md`：人类可读对话全文；`.json`：`CleanConversation` 序列化。
- 登记 `conversations(archived_at, content_hash)`。

### 8.5 filter
对未蒸馏的会话跑筛选：规则粗筛（轮次<2、纯命令无洞见、纯报错重试 → 丢）→ 边界用 `filter_model`（LiteLLM）判 `keep`。结果写 `conversations.filtered_keep`。

### 8.6 distill
对 `filtered_keep=1 AND distilled=0` 的会话调 `distill_model`，按附录 C.2 prompt → 1-3 条 `Note`（草稿，project 留空）。落到暂存，标 `distilled=1`。

### 8.7 classify
对未归类笔记调 `classify_model`（附录 C.3）→ 填 project/parent/tags/confidence；写入 `notes/projects/<项目>/<slug>.md`；未归类落 `notes/_inbox/` 并打 `#未归类`。登记 `notes` 表。

### 8.8 index + stats
- index：刷新 `notes/_moc/` 下项目 MOC（Dataview 块模板）、时间线、`_dashboard.md`。
- stats：聚合 SQLite + 笔记扫描 → 写 `meta/stats/stats.json`（附录 D），追加当日 trend 快照。

### 8.9 sync
`git add` → commit（`feat(archive): ...` / `refactor: ...` 规范）→ `pull --rebase` → push。**push 由 pre-commit 钩子（§9.3）守门**。冲突极少（双端写不同子目录）；真冲突时 rebase 失败则中止并记 run 错误，留人工处理。

---

## 9. 脱敏与密钥闸门

### 9.1 规则脱敏（管线内，主动替换）
```python
# redact.py 核心
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("OPENAI_KEY",   re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("ANTHROPIC_KEY",re.compile(r"sk-ant-[A-Za-z0-9\-]{20,}")),
    ("AWS_KEY",      re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GITHUB_PAT",   re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("SLACK_TOKEN",  re.compile(r"xox[bpoa]-[A-Za-z0-9\-]{10,}")),
    ("GOOGLE_KEY",   re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("JWT",          re.compile(r"eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")),
    ("PRIVATE_KEY",  re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("DB_URI",       re.compile(r"(postgres|mysql|mongodb)(\+\w+)?://[^\s:@]+:[^\s:@]+@")),
]
# 高熵兜底：仅在 token=/api_key:/password= 等上下文旁，且长度+香农熵超阈值才替换
```
- 替换为 `<REDACTED:KIND:#<value_hash[:4]>>`，同值稳定后缀，便于追踪同一密钥多处出现。
- 命中写本地映射表 `local_state_dir/redaction_map.jsonl`（明文↔占位符），**绝不入库**。
- **保守原则**：普通代码字符串不动；高熵兜底必须有凭据上下文，降低误伤（呼应需求 §10.3）。

### 9.2 与 pre-commit 的关系
管线内脱敏是"主动替换"，pre-commit 是"push 前被动防线"，两者独立、互为保险（需求 §10.4）。即便规则漏了，钩子仍能拦下。

### 9.3 pre-commit 钩子
- 数据仓装 `.pre-commit-config.yaml`，用 **gitleaks**（或 detect-secrets）扫暂存内容；命中即**中止提交**。
- 双端一致：`scripts/install_hooks.sh` 安装；规则与 §9.1 同源，避免两套标准打架。
- 默认禁 `--no-verify`；误判走 baseline/allowlist 白名单，不关钩子。

---

## 10. LLM 层（LiteLLM）

### 10.1 封装
```python
# llm/client.py
import litellm
from pydantic import BaseModel

def call_structured(model: str, prompt: str, schema: type[BaseModel],
                    temperature: float, max_retries: int) -> BaseModel:
    """调 LiteLLM，要求 JSON 输出，用 pydantic 校验；失败重试，超限抛错转人工。"""
    for attempt in range(max_retries):
        resp = litellm.completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            response_format={"type": "json_object"},
        )
        try:
            return schema.model_validate_json(resp.choices[0].message.content)
        except ValidationError:
            if attempt == max_retries - 1:
                raise
```
- 统一走 LiteLLM，模型名在 config 配（可随时切换/换中转），代码不绑定具体厂商。
- **结构化输出强校验**：所有 prompt 要求 JSON，用 Pydantic 校验；解析失败重试，仍失败则跳过该条并记 run 错误（不污染知识库）。
- 记录每次调用的 token 用量 → 汇入 stats 的 cost 段。

### 10.2 prompt 管理
四段 prompt（筛选/蒸馏/归类/演进）模板放 `llm/prompts/*.txt`，与代码分离便于迭代；内容即需求文档附录 C，运行时用变量填充。低温度（0.2）求稳定可复现。

---

## 11. 笔记演进（evolve）

低频、独立触发的维护阶段（需求 §8a）。**不进每日跑批**，单独 `ai-kb evolve` 调起。

### 11.1 流程实现
1. **扫描候选**：查 `notes` 表 —— `word_count > split_word_threshold` 或子标题数 ≥ `split_topic_threshold` → 拆分候选；标题/标签/内容指纹相近 → 合并候选；孤儿（入链=0，从双链图算）→ 合并候选。
2. **LLM 判定**：对候选调 `evolve_model`（附录 C.4），输出 `RefactorProposal[]`。
3. **落提案**：写 `meta/refactor/proposals/<日期>.md`，**不改库**。
4. **人工确认**：Fizzy 在 Obsidian 勾选采纳（提案文件里的 checkbox），再跑 `ai-kb evolve --apply`。
5. **执行**：见 11.2。

### 11.2 执行器与修链（关键风险点）
- 拆分：按提案切分点生成新笔记，原笔记保留指向新笔记的链接。
- 合并：合成目标笔记，被并笔记转**重定向占位**（保留旧文件名 + `已并入 [[新笔记]]`），避免外链 404。
- **修链 linkfix.py**：全库扫 `[[...]]`——正文 wikilink **和** frontmatter 里的链接字段（`parent/related/conflicts-with/source_sessions`）。**不能依赖 Obsidian 自动改名**（frontmatter 链接默认不一定被更新），执行器自己兜底全改。
- 单次限 `max_actions_per_run`，缩小爆炸半径；只动 `notes/`，绝不碰 `archive/`。
- 独立 commit（`refactor:` + 提案号），可回滚。

---

## 12. CLI 设计（Typer）

```
ai-kb run            # 跑完整每日管线：collect→...→sync（cron 调用）
ai-kb run --stage clean        # 只跑某阶段（调试/重跑）
ai-kb collect|clean|redact|dedupe|archive|filter|distill|classify|index|stats|sync
                     # 各阶段可单独调用，便于排查
ai-kb evolve         # 生成演进提案（低频，手动）
ai-kb evolve --apply # 执行已确认的提案
ai-kb probe          # 跑路径探路脚本，输出各源实测路径/样例
ai-kb status         # 看本机水位线、各源计数、上次 run 状态
ai-kb backfill       # 全量回填（首次部署）
```
- 全局选项：`--config`、`--dry-run`（只算不写）、`--verbose`。
- `run` 串联各阶段，任一阶段抛错则停止并记 `runs` 表，下次可从该阶段续跑（幂等保证安全）。

---

## 13. 调度与双端部署

- **macOS**：`launchd` plist 或 `cron`，每日定时 `ai-kb run`。
- **Windows**：任务计划程序触发 `ai-kb run`（同一套代码，`config.local.toml` 里 `host="windows"` + 实测路径）。
- **手动补**：随时 `ai-kb run`。
- **演进**：不入定时，需要时手动 `ai-kb evolve`。
- 部署：`git clone 代码仓` → `uv sync` → 写 `config.local.toml` → `ai-kb probe` 校准路径 → `scripts/install_hooks.sh` 装钩子到数据仓 → 配置调度。

---

## 14. 测试、错误处理与可观测

### 14.1 测试策略
- **adapter / clean / redact**：快照测试（fixture 原始文件 → 期望输出），格式漂移或 thinking 残留能被 CI 抓到。
- **dedupe / state**：用临时 SQLite 测幂等与水位线。
- **llm**：mock LiteLLM 返回，测结构化校验与重试；不打真实 API。
- **evolve linkfix**：构造含双链的临时 vault，测拆分/合并后链接无断裂。
- 覆盖率门槛：核心（clean/redact/dedupe/linkfix）≥ 90%。

### 14.2 错误处理
- 阶段级 try/except → 记 `runs` 表（status=failed, error）→ 继续可独立重跑。
- 单条会话/笔记处理失败**隔离**：跳过并记录，不让一条坏数据拖垮整批。
- LLM 解析失败：重试 → 仍失败则跳过该条，绝不写半成品进知识库。
- 网页导出包解析失败：保留原始包不删，记录待人工。

### 14.3 可观测
- `structlog` 结构化日志，每阶段输出处理计数。
- `runs` 表 + `stats.json` 双重留痕；`ai-kb status` 快速查看。
- 健康指标（需求 §12a 的 P0）直接由 SQLite 聚合得出。

---

## 15. 依赖清单（pyproject 草案）

```toml
[project]
requires-python = ">=3.12"
dependencies = [
  "typer>=0.12", "pydantic>=2.7", "litellm>=1.40",
  "python-frontmatter>=1.1", "ruamel.yaml>=0.18", "structlog>=24.1",
]
[dependency-groups]
dev = ["pytest>=8", "pytest-cov", "ruff", "mypy", "detect-secrets"]
```
（`sqlite3`、`tomllib`、`re`、`hashlib` 走标准库。gitleaks 作为 pre-commit 外部工具，非 pip 依赖。版本钉死，呼应需求"依赖钉版本"。）

---

## 16. 实现里程碑（建议顺序）

1. **M0 探路**：`ai-kb probe` + 各 adapter 的 fixtures —— 摸清真实路径与格式（解锁一切）。
2. **M1 归集闭环**：models + state + adapters + collect/clean/redact/dedupe/archive + sync + pre-commit。能把对话安全归档进私有仓。
3. **M2 知识层**：filter/distill/classify + note_writer + LiteLLM。产出蒸馏笔记。
4. **M3 观测**：index/stats + Obsidian 看板模板。
5. **M4 演进**：evolve + linkfix（最易出错，放最后，且默认人工确认）。
6. **M5 双端固化**：调度、backfill、双机联调。

每个里程碑可独立验收（对应需求 §15 的验收项）。





