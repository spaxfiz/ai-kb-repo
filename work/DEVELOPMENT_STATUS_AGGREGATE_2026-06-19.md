# Aggregate Stage Recovery Note

Date: 2026-06-19

## What Changed

- Added hybrid `aggregate` stage after `classify`.
- Added non-LLM `curate` stage before `aggregate` in `run --llm`.
- Rule layer groups evidence notes by `project + topic-key`.
- LLM layer writes or updates topic notes.
- Topic notes are written to `notes/projects/<project>/_topics/<topic>.md`.
- Evidence notes are kept under `notes/_evidence/<project>/<topic>/...`.
- Topic notes carry `aggregate-hash`, so unchanged groups are skipped.
- `aggregate-hash` uses stable evidence content, not file paths, so moving evidence does not force redistill.
- `run --llm` now executes `distill -> classify -> curate -> aggregate`.
- `status` now reports aggregate backlog as `aggregate.groups/current/pending`.

## Quality Fixes

- Rewrote `src/ai_kb/llm/prompts/distill.txt` as a clean UTF-8 evidence prompt.
- New distill prompt requires:
  - `content-type: evidence`
  - `topic-key`
  - `claim-type`
  - enough context for later aggregation
- Added topic alias normalization:
  - `CLI` / `cli`
  - `mac` / `macOS` / `macos`
  - `platform` / `cross-platform` / `platform-support` / `跨平台`
  - `ai-kb` / `ai-knowledge-base`
  - `refactor` / `refactoring`
- Added project alias normalization:
  - `ai-kb`
  - `ai-knowledge-base`
  - `AI-KB项目`
  - legacy `AI对话知识库` and `项目-AI对话知识库` values are migrated to `AI-KB项目`
- Added local note-quality gate:
  - keep long standalone notes
  - keep structured notes with closure
  - keep integrated topic notes with multiple evidence links
  - demote low-context fragments to `_evidence`
- `content-type: evidence` is never user-facing even if long.
- LLM stream progress remains enabled but is throttled to reduce noisy logs.
- `aggregate_model` falls back to `distill_model` for older configs.

## 2026-06-20 Taxonomy Correction

- Removed the user-facing `AI对话知识库` project category. It was too broad because every item in this vault originates from AI conversations.
- Kept `AI-KB项目` as a concrete project category for the actual AI-KB application/repository/workflow.
- Tightened AI-KB inference signals to implementation-specific terms such as `ai-kb`, `ai_kb`, `data_repo_path`, `local_state_dir`, `distill`, `classify`, `curate`, `aggregate`, `config.local`, `state.sqlite`, `secret-scan`, and related repo files.
- Removed broad signals such as generic `AI conversation`, `LLM`, `Codex`, `Claude`, `Obsidian`, `vault`, and `knowledge base`; those no longer make a note belong to `AI-KB项目` by themselves.
- Added regression coverage so a generic AI dialogue product/strategy discussion remains `未归类`, while actual AI-KB repository work maps to `AI-KB项目`.
- Added more top-level domains so non-investment material no longer falls into `AI-KB项目` by default: `内容创作`, `旅行规划`, `职业与收入`, `AI标注与评测`, and `软件开发与工具`.
- Project inference no longer uses the existing `project` frontmatter as signal text. This prevents earlier wrong classifications from sticking forever across repeated `curate` runs.
- `status` now abandons stale interrupted `running` audit rows when a newer terminal run for the same stage/host exists.

## Real Vault Result

Command:

```powershell
.venv\Scripts\python -m ai_kb.cli run --only aggregate --no-sync --config config.local.toml
.venv\Scripts\python -m ai_kb.cli run --only curate --no-sync --config config.local.toml
```

Final real status:

```json
{
  "aggregate": {
    "groups": 35,
    "current": 35,
    "pending": 0
  }
}
```

Final vault shape:

- `notes/projects`: 68 user-facing notes
  - `AI-KB项目`: 44
  - `投资策略`: 16
  - `内容创作`: 2
  - `旅行规划`: 2
  - `AI标注与评测`: 1
  - `职业与收入`: 1
  - `软件开发与工具`: 1
  - `未归类`: 1
- `notes/_evidence`: 260 evidence notes
  - `AI-KB项目`: 249
  - `投资策略`: 6
  - `软件开发与工具`: 5
- `notes/_inbox`: 0
- Legacy directories removed:
  - `notes/projects/AI对话知识库`: absent
  - `notes/_evidence/AI对话知识库`: absent

## Verification

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m mypy -p ai_kb
```

Results:

- `pytest -q`: 59 passed
- `ruff check src tests`: passed
- `mypy -p ai_kb`: passed
