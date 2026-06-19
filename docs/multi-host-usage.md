# Multi-Host Usage

The system is designed for two or more machines, such as Windows and macOS.

Each host runs the same code but has its own `config.local.toml` and `local_state_dir`.

## Mental Model

```text
Windows local traces ─┐
                     ├─ ai-kb on each host ──> same private data repo ──> Obsidian
macOS local traces ──┘
```

Each host:

- Collects only its own local source files.
- Keeps its own SQLite state.
- Keeps its own redaction map.
- Writes redacted archive/notes/meta files to the shared data repo.
- Pulls before pushing.

## Host Identity

Set a distinct host name on each machine:

```toml
host = "windows"
```

```toml
host = "macos"
```

If you have multiple Windows machines, avoid both using `windows`. Use names such as:

```toml
host = "windows-desktop"
host = "windows-laptop"
```

## Recommended Paths

Windows example:

```toml
data_repo_path = "D:/Vaults/ai-knowledge-base"
local_state_dir = "D:/LocalState/ai-kb"
```

macOS example:

```toml
data_repo_path = "/Users/fizzy/Vaults/ai-knowledge-base"
local_state_dir = "/Users/fizzy/.ai-kb"
```

## Daily Operation

On each machine:

```powershell
git -C <data_repo_path> pull --rebase
.venv\Scripts\python -m ai_kb.cli run --config config.local.toml
.venv\Scripts\python -m ai_kb.cli sync --config config.local.toml
```

`run` does not push by default. This lets you inspect generated files before syncing.

Use this if you want one command to include sync:

```powershell
.venv\Scripts\python -m ai_kb.cli run --config config.local.toml --include-sync
```

## Conflict Avoidance

Normal archive paths include source and date, so different machines usually write different files.

Remaining shared files include:

- `notes/_moc/_dashboard.md`
- `notes/_moc/AI-KB-MOC.md`
- `meta/stats/stats.json`

To reduce conflicts:

- Pull before running.
- Push soon after running.
- Avoid simultaneous manual edits to the same note on both machines.
- Keep `host` distinct so future per-host state files can be separated cleanly.

## Scheduling

Windows Task Scheduler can run:

```powershell
<project>\.venv\Scripts\python.exe -m ai_kb.cli run --config <project>\config.local.toml --include-sync
```

macOS `launchd` or cron can run the equivalent Python command.

For the first few days, run manually before enabling scheduling.
