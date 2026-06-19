# AI 对话知识库开发状态

更新时间：2026-06-17

## 当前目标

根据用户提供的《个人 AI 对话知识库》需求文档与技术设计文档，实现一个本地运行的 Python CLI 管线 `ai-kb`，用于采集、清洗、脱敏、去重、归档 AI 对话，并为 LiteLLM 蒸馏、归类、Obsidian 看板和笔记演进预留完整结构。

## 恢复规则

如果发生断网、停电或上下文丢失，先阅读本文件，再运行：

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ai_kb.cli --help
.venv\Scripts\python -m ai_kb.cli status --config config.example.toml
```

项目使用本地 `.venv`，不要使用全局 Python 跑测试或 CLI。

## 里程碑

- [x] M0 项目骨架与状态文件
- [x] M1 归集闭环：config、models、state、adapters、collect、clean、redact、dedupe、archive、stats/status
- [x] M2 知识层基础：filter、distill、classify、note_writer、LiteLLM 封装
- [x] M3 观测：index、stats.json、Obsidian dashboard
- [x] M4 演进：proposal、linkfix 与 apply 入口脚手架
- [x] M5 验证：单元测试、端到端 smoke test、文档

## 已完成

- 已读两份 UTF-8 文档并确认 v1 范围。
- 已按用户要求创建并使用项目内 `.venv`。
- 已实现 `ai-kb` Python CLI：`run/collect/clean/redact/dedupe/archive/filter/distill/classify/index/stats/sync/backfill/evolve/probe/status/secret-scan`。
- 已实现本地 SQLite 状态层、可恢复 staging、BOM 兼容的 TOML/JSON/JSONL 读取。
- 已实现高置信脱敏与本地 `redaction_map.jsonl`，并增加内置 `secret-scan` 作为 pre-commit 兜底。
- 已实现 Obsidian dashboard/MOC 与 `meta/stats/stats.json` 生成。
- 已实现 LiteLLM 结构化调用封装、prompt 模板、笔记 writer、分类和演进提案基础结构。
- 已添加 smoke test，覆盖 thinking 删除、密钥脱敏、archive/stats/dashboard 生成。
- 已补齐 `docs/` 文档：首次使用、多端使用、知识库 Git 仓创建与融合、项目结构、管线流程、测试说明。
- 已扩展测试到 9 个用例，覆盖 config、clean、redact、secret-scan、note writer、stats、端到端 backfill。

## 进行中

无。

## 下一步

1. 复制 `config.example.toml` 为 `config.local.toml`。
2. 运行 `.venv\Scripts\python -m ai_kb.cli probe --config config.local.toml` 校准真实路径。
3. 根据 probe 结果更新 `config.local.toml`。
4. 运行 `.venv\Scripts\python -m ai_kb.cli backfill --config config.local.toml` 做首次非 LLM 回填。
5. 配好 LiteLLM 后设置 `[llm].enabled = true`，再运行 `distill/classify`。
6. 在数据仓执行 `scripts\install_hooks.ps1 -DataRepoPath <vault>` 安装 pre-commit 密钥闸门。

## 验证命令记录

- `.venv\Scripts\python -m pip install -e .[dev]`：通过。
- `.venv\Scripts\python -m ruff check src tests`：通过。
- `.venv\Scripts\python -m pytest -q`：9 passed。
- `.venv\Scripts\python -m ai_kb.cli --help`：通过，所有 CLI 命令可见。
- `.venv\Scripts\python -m ai_kb.cli backfill --config work\tmp\sample-config.toml`：通过，生成 archive、MOC、stats。
- `.venv\Scripts\python -m ai_kb.cli secret-scan work\tmp\vault`：通过，无明文密钥。

## 注意事项

- Windows PowerShell 的 `Set-Content -Encoding UTF8` 可能写入 BOM；实现已使用 `utf-8-sig` 兼容 TOML/JSON/JSONL。
- PowerShell 当前输出编码可能把中文显示成乱码；文件本身按 UTF-8 写入，必要时用 Python `Path(...).read_text(encoding="utf-8")` 检查。
- `redaction_map.jsonl` 位于 `local_state_dir`，包含可还原敏感值，只能留在本机，不能提交。
