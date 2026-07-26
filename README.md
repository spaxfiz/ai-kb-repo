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

## Commands

The surface is intentionally small:

```powershell
.venv\Scripts\python -m ai_kb.cli setup          # create config + probe paths
.venv\Scripts\python -m ai_kb.cli run            # full pipeline, pushes by default
.venv\Scripts\python -m ai_kb.cli status         # local state + health
.venv\Scripts\python -m ai_kb.cli evolve         # note refactor (LLM-decided with --apply)
.venv\Scripts\python -m ai_kb.cli reframe        # preview cross-project knowledge views
.venv\Scripts\python -m ai_kb.cli schedule       # install/refresh the daily task
.venv\Scripts\python -m ai_kb.cli secret-scan    # used by the pre-commit hook
```

Useful `run` flags:

```powershell
.venv\Scripts\python -m ai_kb.cli run --dry-run  # preview plan + discovered files, write nothing
.venv\Scripts\python -m ai_kb.cli run --no-sync  # run locally, hold back the Git push
.venv\Scripts\python -m ai_kb.cli run --llm      # also distill, classify, curate, aggregate, and reframe (needs [llm].enabled)
.venv\Scripts\python -m ai_kb.cli run --only clean   # run a single stage for debugging
.venv\Scripts\python -m ai_kb.cli run --from redact  # resume from a stage to the end
```

Build the project-independent knowledge layer for existing notes:

```powershell
.venv\Scripts\python -m ai_kb.cli reframe --apply
```

`reframe` keeps project folders as provenance, adds `knowledge-kind`, `subjects`, and
`contexts` metadata to source notes, then generates cross-context topic pages and MOC
views under `notes/knowledge/` and `notes/_moc/`.

## Validation

```powershell
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m pytest -q
```

Current test suite covers config loading, cleaning (including the real Claude
`message`-envelope format), redaction, secret scanning, note writing, stats
generation, LLM note aggregation, note-evolution split/apply with link repair,
and a non-LLM end-to-end `run --no-sync` smoke test.
