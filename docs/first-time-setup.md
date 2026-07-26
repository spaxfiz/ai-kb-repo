# First-Time Setup

Commands are shown for Windows PowerShell and macOS/Linux. On each machine, use
that machine's project-local Python.

## 1. Prepare Python

Use a project-local virtual environment.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e .[dev]
```

macOS / Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[dev]'
```

Do not use global Python for normal operation.

## 2. Create Config and Probe Paths in One Step

`setup` copies the example config for this OS to `config.local.toml` (if it does
not already exist), then prints each source path and whether it exists.

Windows:

```powershell
.venv\Scripts\python -m ai_kb.cli setup
```

macOS / Linux (this picks `config.example.macos.toml` automatically):

```sh
.venv/bin/python -m ai_kb.cli setup
```

Then edit `config.local.toml`:

- `host`: `windows` or `macos`; for two machines of the same OS use distinct
  names such as `windows-workstation`.
- `data_repo_path`: local clone of the knowledge-base Git repository.
- `local_state_dir`: runtime state outside any Git repo.
- `[sources.*].paths`: real local trace paths for this machine.
- `[sources.web_export].inbox`: folder where manual ChatGPT/Claude exports land.

Re-run `setup` after editing to confirm paths resolve. Any path still showing
`"unresolved": true` means an environment token (for example `%USERPROFILE%`)
did not expand on this OS — replace it with a real path or `~`.

## 3. First Run Without Pushing

Until you trust the output, run locally and hold back the Git push:

Windows:

```powershell
.venv\Scripts\python -m ai_kb.cli run --no-sync
```

macOS / Linux:

```sh
.venv/bin/python -m ai_kb.cli run --no-sync
```

Preview what a run would do without writing anything:

```sh
.venv/bin/python -m ai_kb.cli run --dry-run
```

A normal `run` executes `collect -> clean -> redact -> dedupe -> archive ->
filter -> index -> stats` and then syncs. It does not call LiteLLM unless you
pass `--llm`, so it is safe before API credentials exist.

## 4. Check Status

```sh
.venv/bin/python -m ai_kb.cli status
```

Open the data repo in Obsidian once archive/MOC/stats files are generated.

## 5. Enable LLM Stages Later

After LiteLLM routing and credentials are ready, set in `config.local.toml`:

```toml
[llm]
enabled = true
thinking_effort = "max"  # forwarded as LiteLLM `reasoning_effort`
```

Then include the LLM stages in a run:

```sh
.venv/bin/python -m ai_kb.cli run --llm
```

This adds `distill -> classify -> aggregate`: conversations become evidence
notes, evidence notes move into projects, and related evidence is synthesized
into topic notes.

## 6. Install the Secret-Scan Hook in the Data Repo

Windows:

```powershell
scripts\install_hooks.ps1 -DataRepoPath <data_repo_path>
```

macOS / Linux:

```sh
scripts/install_hooks.sh <data_repo_path>
```

## Required User Inputs

Before a real run, you need:

- A private Git repository for the knowledge base, cloned locally.
- A local state folder outside Git.
- Confirmed trace paths for each enabled source.
- Optional LiteLLM credentials and model names for distillation/classification/aggregation.
- Optional manual export inbox for web ChatGPT/Claude exports.
