# AI 对话知识库开发状态

更新时间：2026-06-20

## 当前目标

根据《需求文档 v0.3》与《技术设计文档 v0.1》实现并校正本地 Python CLI 管线 `ai-kb`：采集、清洗、脱敏、去重、归档 AI 对话，并接入 LiteLLM 蒸馏/归类、Obsidian 看板与笔记演进。

## 恢复规则

断网/断电/上下文丢失后，先读本文件，再运行：

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ai_kb.cli --help
.venv\Scripts\python -m ai_kb.cli run --dry-run --config config.example.toml
```

项目使用本地 `.venv`，不要用全局 Python。注意：`.venv` 的 editable 安装指向本仓库 `src`。

## 里程碑（按实际状态）

- [x] M0 项目骨架与状态文件
- [x] M1 归集闭环：config、models、state、adapters、collect、clean、redact、dedupe、archive、stats/status
  - 已修复：clean 现在解包真实 Claude `message` 信封；此前只读顶层 `content`，导致真实记录走 `json.dumps` 兜底、thinking 泄漏进正文。已用真实文件与回归测试验证。
- [x] M2 知识层基础：filter、distill、classify、note_writer、LiteLLM 封装
- [x] M3 观测：index、stats.json、Obsidian dashboard（`repo_size_mb` 现已排除 `.git/`）
- [x] M4 演进：propose（人读 md + 机读 yaml）+ `--apply` 完整执行器（split/merge/reorg），正文与 frontmatter 双链修复，仅动 `notes/`、每提案原子 commit
- [x] M5 验证：单元 + 端到端 smoke + 演进 split/apply 测试；ruff / mypy(strict) / pytest 全绿

## CLI（已收敛为 5 个日常命令 + schedule）

`run` / `setup` / `status` / `evolve` / `secret-scan`，外加安装期 `schedule`。

- `run`：collect→…→stats，默认推送；`--no-sync` 不推、`--llm` 加 distill+classify、`--only X` 单阶段、`--from X` 从某阶段续跑、`--dry-run` 只预览不写。
- `setup`：按 OS 复制示例配置为 `config.local.toml` 并 probe 路径。
- `evolve --apply`：**LLM 决策**，自动执行高置信的 split/merge/reorg，不再让用户勾选；LLM 关闭时只写审计日志。
- `schedule`：装每日系统级定时任务（Win schtasks / mac launchd / Linux crontab），**幂等**——已存在则跳过，不重复。
- `secret-scan --staged`：pre-commit 钩子契约，未改；命中时弹桌面通知。

## 冷启动

- `bootstrap.bat` / `bootstrap.sh`：自动检测系统，建 venv、装依赖、配置（除 LLM 外全默认）、装钩子、装每日定时任务。只问 vault 路径。
- 定时任务与钩子安装均幂等，重复跑冷启不产生重复项。

## 通知

- `ai_kb/notify.py`：跨平台桌面通知（mac osascript / Win toast / Linux notify-send），best-effort 不抛错。
- secret-scan 命中（钩子路径）与 sync 推送前复扫命中（无人值守路径）都会弹通知，避免定时任务里静默失败。

## 双端

- Windows：`config.example.toml` + `scripts\install_hooks.ps1`。
- macOS：`config.example.macos.toml`（`~` 路径，值仍标 待实测）+ `scripts/install_hooks.sh`。
- `probe` 输出对未解析的 `%VAR%` 路径标 `unresolved: true`，避免 mac 误用 Windows 配置时静默失败。

## 已知遗留 / 下一步

1. mac 端各源真实路径仍需在真机用 `setup`/`run --dry-run` 校准回填（需求 R1，非阻塞）。
2. distill/classify 的真实 LiteLLM 调用未接真模型测试（设计如此：测试 mock 边界，不打真 API）。
3. `stats` 的 `distill_lag_hours_p50` 仍为占位 0，未计算（P2 增强项）。
4. 跨工具近似去重（minhash）按需求列入 v2，未实现。

## 验证命令记录（2026-06-17）

- `ruff check src tests`：通过。
- `mypy -p ai_kb`（strict）：通过（37 文件；此前从未跑过，修掉 18 个历史类型错误）。
- `pytest -q`：17 passed（含真实信封回归、演进 LLM 决策/无 LLM 回退、scheduler 幂等、notify 不抛错）。
- `run --dry-run` / `run --no-sync`（真实 Claude 文件）：归档无 thinking 残留。
- `schedule` 幂等查询在 Windows 上验证：未安装→可建，已存在→跳过。

## 注意事项

- 曾出现两份代码副本（`D:\Project\...` 与 `C:\Users\...\Documents\Codex\...`），本轮以 D: 为准并把 `.venv` editable 指针重定向到 D:\src。如需合并回 C:，手动复制。
- PowerShell `Set-Content -Encoding UTF8` 可能写 BOM；读取统一用 `utf-8-sig`。
- `redaction_map.jsonl` 含可还原敏感值，只能留本机，绝不提交。

## 2026-06-18 修复记录

- 修复冷启动问题：`ai-kb configure --config <missing>` 现在会在目标配置文件不存在时，自动从当前平台模板创建 `config.local.toml`，再写入 `data_repo_path`、LLM 字段等。
- 修复 `[llm]` 缺少 `api_base` / `api_key` 时的 `KeyError`：`set_config_value(..., section="llm")` 现在会在 section 内缺键时自动插入。
- 加强 bootstrap：`bootstrap.bat` / `bootstrap.sh` 在 setup 未能创建 `config.local.toml` 时会显式失败，不再静默继续到后续配置步骤。
- 新增回归测试：`test_configure_creates_config_when_missing` 与 `test_set_llm_api_fields_insert_when_missing`。
- 验证：`pytest -q` = 23 passed；`ruff check src tests` = passed；真实命令从缺失 config 开始验证通过。

## 2026-06-19 修复记录

- 修复真实 Codex `jsonl` 部分截断导致 `clean failed` 的问题：JSONL 读取现在会跳过坏行并保留同文件中的有效记录；若整份文件没有有效记录，才明确报错。
- 修复失败行无法自动重试的问题：`collect` 遇到上次 `clean` 失败的同指纹文件时会重新置为 `collected`，不需要手工改 SQLite。
- `status` 现在显示 `failed_staging_files`，便于直接看到失败队列；当前真实状态已确认 `count = 0`。
- 修复 `sync` 误报成功：`data_repo_path` 不是有效 Git work tree 时，`sync` 返回 failed，CLI 最终退出码为 1。
- 修复 hook/bootstrap 对 Git 仓库的误判：安装 secret-scan hook 前必须通过 `git rev-parse --is-inside-work-tree`，不会再在普通目录里创建假的 `.git/hooks`。
- 新增 `src/ai_kb/py.typed`，恢复 `.venv\Scripts\python -m mypy -p ai_kb` 对包的检查入口。
- 新增测试：JSONL 坏行容错、失败文件重试、无效 Git 仓库 sync 失败、CLI sync 失败退出码。
- 验证：`pytest -q` = 28 passed；`ruff check src tests` = passed；`mypy -p ai_kb` = passed；真实 `run --no-sync --config config.local.toml` 中 `clean failed` 已从 2 变为 0。
- 当前阻塞：`D:\Project\ai-kb\ai-kb-vault` 仍不是有效 Git 仓库，只有生成的 `archive/`、`notes/`、`meta/` 和一个不完整 `.git/hooks`；需要把它初始化并接远端，或把 `data_repo_path` 指向真正 clone 下来的私有 vault 仓库。

## 2026-06-19 Git 首次推送修复

- 复现用户报错：`sync` 在本地 `main` 已提交、远端 GitHub 空仓库尚无 `refs/heads/main` 时，先执行 `git pull --rebase`，导致 `Your configuration specifies to merge with the ref 'refs/heads/main' from the remote, but no such ref was fetched.`。
- 修复 `sync` 发布逻辑：先 `fetch --prune`，若 `@{u}` 存在则 `pull --rebase && push`；若 upstream 不存在/远端分支缺失，则执行 `git push -u <remote> HEAD:refs/heads/<branch>` 完成首次发布。
- 修复“上次已 commit 但 push 失败后，下次没有暂存变更就直接 no changes”的问题：无暂存变更时仍会进入 `publish()`，可继续补推未发布 commit。
- 新增测试：使用本地 bare repo 模拟空远端，确认已有本地 commit 能自动 `push -u` 创建远端 `main`。
- 验证：`pytest -q` = 29 passed；`ruff check src tests` = passed；`mypy -p ai_kb` = passed。
- 真实验证：`.venv\Scripts\python -m ai_kb.cli run --only sync --config config.local.toml` 已成功创建 GitHub 远端 `main`；随后完整 `run` 成功推送 `0e0ac5c..da2b840 main -> main`，`failed_staging_files.count = 0`。

## 2026-06-19 代码仓库迁移记录

- 用户要求把 `~/Documents/Codex/2026-06-17/files-mentioned-by-the-user-ai` 迁移到 `D:\Project\ai-kb\ai-kb-repo`。
- 目标目录原本是旧版 CLI，`run` 仍使用 `--include-llm` / `--include-sync`，导致用户执行 `.venv/Scripts/python -m ai_kb.cli run --llm` 报 `No such option: --llm`。
- 已将最新可用代码、文档、脚本、测试和状态文件同步到 `D:\Project\ai-kb\ai-kb-repo`，并保留目标目录自己的 `.git`、`.venv`、`config.local.toml`。
- 已重新执行 `.venv\Scripts\python -m pip install -e .[dev]`，editable 安装指向 `D:\Project\ai-kb\ai-kb-repo`。
- 已清理旧仓库历史中误跟踪的 `__pycache__`、`.pyc` 和 `work/tmp` 运行产物，并删除过期调试文件 `relay_check.py`。
- 验证：`.venv\Scripts\python -m ai_kb.cli run --help` 已显示 `--llm`、`--no-sync`、`--only`、`--from`、`--dry-run`；`.venv\Scripts\python -m ai_kb.cli run --llm --no-sync --dry-run --config config.local.toml` 已成功解析并输出计划。

## 2026-06-20 分类与聚合收尾

- 取消 `AI对话知识库` 作为用户可见项目分类；该分类过宽，等价于“未归类”，因为整个 vault 都来自 AI 对话。
- 保留 `AI-KB项目`：只表示本程序/仓库/工作流本身，即“收集 AI 对话并沉淀笔记的项目”，不是泛指 AI 对话内容。
- 收紧分类规则：泛 `LLM`、`Codex`、`Claude`、`Obsidian`、`vault`、`knowledge base` 不再单独触发 AI-KB 项目归类；必须出现 `ai-kb`、`ai_kb`、`data_repo_path`、`distill/classify/curate/aggregate`、`config.local`、`state.sqlite`、`secret-scan` 等项目实现信号。
- 继续拆细顶层主题域，避免“非投资都进 AI-KB”：新增/启用 `内容创作`、`旅行规划`、`职业与收入`、`AI标注与评测`、`软件开发与工具` 等域。已有错误 `project` 字段不再参与信号命中，只作为最后兜底，避免误分类被下一轮 curate 黏住。
- 真实 vault 已重跑 `curate -> index -> stats`，旧目录 `notes/projects/AI对话知识库` 与 `notes/_evidence/AI对话知识库` 均已删除。
- 当前真实 vault：`notes/projects` 共 68 篇用户可见笔记，其中 `AI-KB项目` 44、`投资策略` 16、`内容创作` 2、`旅行规划` 2、`AI标注与评测` 1、`职业与收入` 1、`软件开发与工具` 1、`未归类` 1；`notes/_evidence` 共 260 条证据，其中 `AI-KB项目` 249、`投资策略` 6、`软件开发与工具` 5；`notes/_inbox` 为 0。
- 聚合状态：35 groups，35 current，0 pending。
- 修复运行审计：如果进程中断留下旧的 `running` 行，而同阶段/同主机已有更新的成功或失败记录，`status` 会将旧行标为 `abandoned`，避免误判还有任务运行。
- 验证：`pytest -q` = 59 passed；`ruff check src tests` = passed；`mypy -p ai_kb` = passed。
