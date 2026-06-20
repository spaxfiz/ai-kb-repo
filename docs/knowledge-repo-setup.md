# Knowledge Repo Setup

The code repo and data repo are separate.

The code repo is this project. The data repo is a private Git repository named
`ai-kb-vault` that also acts as the Obsidian vault.

> The cold-start scripts (`bootstrap.bat` / `bootstrap.sh`) do all of this for
> you — with `gh` they create and clone `ai-kb-vault` automatically. The steps
> below are the manual equivalent if you prefer to do it yourself.

## Recommended Data Repo Creation

With the GitHub CLI:

```sh
gh repo create ai-kb-vault --private --clone=false
git clone https://github.com/<user>/ai-kb-vault.git ~/ai-kb-vault
```

Or create a private repo named `ai-kb-vault` in the GitHub web UI, then clone:

```powershell
git clone https://github.com/<user>/ai-kb-vault.git %USERPROFILE%\ai-kb-vault
```

The pipeline creates `archive/`, `notes/`, and `meta/` on first run, so an empty
repo is fine. Point the config at it:

```powershell
.venv\Scripts\python -m ai_kb.cli configure --data-repo-path %USERPROFILE%\ai-kb-vault
```

## Connect the Data Repo to This Program

In `config.local.toml`:

```toml
data_repo_path = "D:/ai-kb-vault"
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
ai-kb-vault/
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
scripts\install_hooks.ps1 -DataRepoPath D:\Vaults\ai-kb-vault
```

```sh
scripts/install_hooks.sh ~/ai-kb-vault   # macOS / Linux
```

The hook prefers the project-local scanner:

```powershell
.venv\Scripts\python -m ai_kb.cli secret-scan --staged
```

If the project venv is unavailable, it falls back to `gitleaks` or `detect-secrets` when installed.

## Syncing the Data Repo

`run` commits, pulls `--rebase`, and pushes by default, so normal use needs no
separate sync step. To run without pushing, use `run --no-sync` and push later.

Normal safe order:

```text
run --no-sync -> inspect if needed -> run (pushes; pre-commit gate runs) 
```

The push path re-scans staged files for secrets and aborts the push if any are
found, independent of the pre-commit hook (defense in depth).

## Repair: data_repo_path Is Not a Git Work Tree

If `run` reports:

```text
sync: failed ... is not a git work tree
```

then `data_repo_path` points to a normal folder, not a real Git clone. A folder
that only contains `.git/hooks` is still not a repository.

Check it with:

```powershell
git -C D:\Project\ai-kb\ai-kb-vault rev-parse --is-inside-work-tree
```

If the remote private repo already exists and is empty, convert the current
folder into the vault repo:

```powershell
cd D:\Project\ai-kb\ai-kb-vault
Remove-Item -Recurse -Force .git
git init
git branch -M main
git remote add origin https://github.com/<you>/ai-kb-vault.git
git add archive meta notes
git commit -m "chore: initial ai-kb vault"
git push -u origin main
```

If the remote already has files, clone it to a clean folder instead, then point
the program there:

```powershell
git clone https://github.com/<you>/ai-kb-vault.git D:\Project\ai-kb\ai-kb-vault-real
.venv\Scripts\python -m ai_kb.cli configure --data-repo-path D:\Project\ai-kb\ai-kb-vault-real
```

After repair:

```powershell
.venv\Scripts\python -m ai_kb.cli run --only sync --config config.local.toml
```
