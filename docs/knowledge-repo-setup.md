# Knowledge Repo Setup

The code repo and data repo are separate.

The code repo is this project. The data repo is a private Git repository that also acts as the Obsidian vault.

## Recommended Data Repo Creation

Create an empty private repository on GitHub, for example:

```text
ai-knowledge-base
```

Clone it locally:

```powershell
git clone git@github.com:<user>/ai-knowledge-base.git D:\Vaults\ai-knowledge-base
```

Or with HTTPS:

```powershell
git clone https://github.com/<user>/ai-knowledge-base.git D:\Vaults\ai-knowledge-base
```

Initialize a minimal vault structure:

```powershell
New-Item -ItemType Directory -Force D:\Vaults\ai-knowledge-base\archive | Out-Null
New-Item -ItemType Directory -Force D:\Vaults\ai-knowledge-base\notes | Out-Null
New-Item -ItemType Directory -Force D:\Vaults\ai-knowledge-base\meta | Out-Null
@'
# AI Knowledge Base

Private AI conversation knowledge base.
'@ | Set-Content -Encoding UTF8 D:\Vaults\ai-knowledge-base\README.md
git -C D:\Vaults\ai-knowledge-base add .
git -C D:\Vaults\ai-knowledge-base commit -m "chore: initialize vault"
git -C D:\Vaults\ai-knowledge-base push
```

## Connect the Data Repo to This Program

In `config.local.toml`:

```toml
data_repo_path = "D:/Vaults/ai-knowledge-base"
local_state_dir = "D:/LocalState/ai-kb"
```

`ai-kb` writes only safe, redacted artifacts to `data_repo_path`.

It writes local-only operational files to `local_state_dir`, including:

- `state.sqlite3`
- `staging/`
- `redaction_map.jsonl`

Never put `local_state_dir` inside the data repo.

## Generated Data Repo Layout

After a run, the data repo will look like:

```text
ai-knowledge-base/
├── archive/
│   └── claude-code/
│       └── 2026/
│           └── 06/
│               ├── 2026-06-16__<conversation-id>.md
│               └── 2026-06-16__<conversation-id>.json
├── notes/
│   ├── _inbox/
│   ├── _moc/
│   │   ├── AI-KB-MOC.md
│   │   └── _dashboard.md
│   └── projects/
├── meta/
│   ├── stats/
│   │   └── stats.json
│   ├── refactor/
│   │   └── proposals/
│   └── state/
└── README.md
```

## Pre-Commit Secret Gate

Install the hook into the data repo:

```powershell
scripts\install_hooks.ps1 -DataRepoPath D:\Vaults\ai-knowledge-base
```

The hook prefers the project-local scanner:

```powershell
.venv\Scripts\python -m ai_kb.cli secret-scan --staged
```

If the project venv is unavailable, it falls back to `gitleaks` or `detect-secrets` when installed.

## Syncing the Data Repo

Manual sync:

```powershell
.venv\Scripts\python -m ai_kb.cli sync --config config.local.toml
```

Normal safe order:

```text
run/backfill -> inspect if needed -> secret-scan/pre-commit -> git pull --rebase -> git push
```
