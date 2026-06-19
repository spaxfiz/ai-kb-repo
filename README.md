# AI Conversation Knowledge Base Pipeline

`ai-kb` is a local Python CLI for turning scattered AI conversation traces into a private Git-backed Obsidian knowledge base.

It runs on each machine independently, cleans and redacts local conversations, writes safe artifacts into a shared knowledge-base Git repository, and leaves local-only state outside Git.

## What This Repo Contains

- Code repo: this project, the `ai-kb` CLI implementation.
- Data repo: a separate private Git repository used as the Obsidian vault.
- Local state: SQLite, staging files, and redaction maps under `local_state_dir`; never commit these.

## First-Time Setup

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
Copy-Item config.example.toml config.local.toml
.venv\Scripts\python -m ai_kb.cli --help
```

Then read these in order:

1. [First-Time Setup](docs/first-time-setup.md)
2. [Knowledge Repo Setup](docs/knowledge-repo-setup.md)
3. [Multi-Host Usage](docs/multi-host-usage.md)
4. [Project Structure](docs/project-structure.md)
5. [Pipeline Flow](docs/pipeline-flow.md)
6. [Testing](docs/testing.md)

## Daily Commands

```powershell
.venv\Scripts\python -m ai_kb.cli probe --config config.local.toml
.venv\Scripts\python -m ai_kb.cli backfill --config config.local.toml
.venv\Scripts\python -m ai_kb.cli run --config config.local.toml
.venv\Scripts\python -m ai_kb.cli status --config config.local.toml
```

LLM stages are opt-in. After LiteLLM is configured and `[llm].enabled = true`:

```powershell
.venv\Scripts\python -m ai_kb.cli distill --config config.local.toml
.venv\Scripts\python -m ai_kb.cli classify --config config.local.toml
.venv\Scripts\python -m ai_kb.cli evolve --config config.local.toml
```

## Validation

```powershell
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m pytest -q
```

Current test suite covers config loading, cleaning, redaction, secret scanning, note writing, stats generation, and a non-LLM end-to-end backfill smoke test.
