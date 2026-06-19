# First-Time Setup

This guide assumes Windows PowerShell. On macOS, use the same CLI commands with the local Python executable for that machine.

## 1. Prepare Python

Use a project-local virtual environment.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e .[dev]
```

Do not use global Python for normal operation.

## 2. Create Local Config

```powershell
Copy-Item config.example.toml config.local.toml
```

Edit these fields first:

- `host`: use `windows` or `macos`; if you have two machines of the same OS, use distinct names such as `windows-workstation`.
- `data_repo_path`: local clone path of the knowledge-base Git repository.
- `local_state_dir`: local runtime state path outside any Git repo.
- `[sources.*].paths`: real local trace paths for this machine.
- `[sources.web_export].inbox`: folder where manual ChatGPT/Claude exports are dropped.

## 3. Probe Source Paths

```powershell
.venv\Scripts\python -m ai_kb.cli probe --config config.local.toml
```

Probe only checks configured paths and whether they exist. Use it to update `config.local.toml` before the first run.

## 4. Run a Non-LLM Backfill

```powershell
.venv\Scripts\python -m ai_kb.cli backfill --config config.local.toml
```

This runs:

```text
collect -> clean -> redact -> dedupe -> archive -> filter -> index -> stats
```

It does not call LiteLLM and is safe to run before API credentials are configured.

## 5. Check Status

```powershell
.venv\Scripts\python -m ai_kb.cli status --config config.local.toml
```

Open the data repo in Obsidian after archive/MOC/stats files are generated.

## 6. Enable LLM Stages Later

After LiteLLM routing and credentials are ready:

```toml
[llm]
enabled = true
```

Then run:

```powershell
.venv\Scripts\python -m ai_kb.cli distill --config config.local.toml
.venv\Scripts\python -m ai_kb.cli classify --config config.local.toml
```

## Required User Inputs

Before a real run, you need:

- A private Git repository for the knowledge base.
- A local clone of that repository.
- A local state folder outside Git.
- Confirmed trace paths for each enabled source.
- Optional LiteLLM credentials and model names if you want distillation/classification.
- Optional manual export inbox for web ChatGPT/Claude exports.
