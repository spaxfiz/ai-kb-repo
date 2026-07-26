# Project Structure

This repository is the code repo.

```text
.
├── src/ai_kb/
│   ├── cli.py
│   ├── config.py
│   ├── context.py
│   ├── models.py
│   ├── adapters/
│   ├── pipeline/
│   ├── llm/
│   ├── notes/
│   ├── security/
│   ├── state/
│   └── sync/
├── tests/
├── scripts/
├── docs/
├── config.example.toml
├── pyproject.toml
└── README.md
```

## Code Modules

`cli.py`

Typer command entrypoint. Exposes `run` (with `--only`/`--from`/`--llm`/`--no-sync`/`--dry-run`), `setup`, `status`, `evolve`, `reframe`, `schedule`, and `secret-scan`. `configure` supports the bootstrap workflow.

`config.py`

Loads `config.local.toml`, expands Windows/macOS paths, and validates config with Pydantic.

`models.py`

Shared Pydantic contracts:

- `RawConversation`
- `CleanConversation`
- `Message`
- `Note`
- `Stats`
- `RefactorProposal`

`adapters/`

Reads tool-specific local traces and returns `RawConversation`.

Current adapters:

- Claude Code
- Claude Cowork
- Codex CLI
- Codex Desktop
- VSCode
- web export inbox

`pipeline/`

One module per stage:

```text
collect -> clean -> redact -> dedupe -> archive -> filter -> distill -> classify -> curate -> aggregate -> reframe -> index -> stats
```

`llm/`

LiteLLM structured-call wrapper and prompt templates.

`notes/`

Markdown/frontmatter note writer and wikilink maintenance helpers.

`security/`

Internal high-confidence secret scanner used by the CLI and pre-commit hook.

`state/`

SQLite schema and state-store methods.

`sync/`

Non-interactive Git wrapper for `add`, `commit`, `pull --rebase`, and `push`.

## Runtime Directories

`data_repo_path`

The private Git-backed Obsidian vault. Safe redacted outputs go here.

`local_state_dir`

Local operational state. Do not commit. Contains SQLite, staging files, and reversible redaction maps.

`work/`

Development scratch and smoke-test outputs for this workspace.
