# Quickstart

Commands shown for Windows; macOS/Linux equivalents use `.venv/bin/python` and
the `.sh` scripts.

## Cold Start (once per machine)

One command sets up everything with defaults except LLM config. It prompts only
for your knowledge-base vault path.

```powershell
bootstrap.bat
```

```sh
sh bootstrap.sh
```

It will:

1. Create `.venv` and install dependencies.
2. Create `config.local.toml` from the right OS template.
3. **Set up the vault repo**: if `gh` is installed and logged in, it creates the
   private `ai-kb-vault` repo on GitHub and clones it; otherwise it guides you to
   create the repo manually and paste the clone URL. Default clone location is
   `~/ai-kb-vault` (Windows: `%USERPROFILE%\ai-kb-vault`) — press Enter to accept.
4. **LLM (optional)**: asks whether to enable it now; if yes, prompts for
   `api_base` (blank for the provider default, fill for a third-party gateway),
   `api_key`, and one primary model. The key is written to `config.local.toml`,
   which is gitignored. filter/classify/aggregate/evolve keep their defaults.
5. Install the secret-scan pre-commit hook into the vault.
6. Install a daily system scheduled task at 21:00 that runs the pipeline and
   pushes. Idempotent — re-running is safe and never duplicates it.

After it finishes, open `config.local.toml` and confirm each `[sources.*].paths`
points at this machine's real trace locations (anything showing
`"unresolved": true` in the probe output needs a real path).

To change LLM settings later:

```powershell
.venv\Scripts\python -m ai_kb.cli configure --llm-enabled --api-key <key> --api-base <url> --model <name>
```

## Daily Use

The scheduled task runs automatically. To run manually:

```powershell
.venv\Scripts\python -m ai_kb.cli run            # full pipeline + push
.venv\Scripts\python -m ai_kb.cli run --no-sync  # run locally, no push
.venv\Scripts\python -m ai_kb.cli run --dry-run  # preview only, write nothing
.venv\Scripts\python -m ai_kb.cli run --llm      # include LLM distill + classify + aggregate
.venv\Scripts\python -m ai_kb.cli status         # state + health
```

Debug a single stage with `run --only <stage>`; resume from one with
`run --from <stage>`.

## Note Evolution

Low-frequency, LLM-decided. The model decides whether to split/merge/reorg each
oversized note; you do not hand-pick.

```powershell
.venv\Scripts\python -m ai_kb.cli evolve            # write audit log of candidates
.venv\Scripts\python -m ai_kb.cli evolve --apply    # LLM decides + applies (needs [llm].enabled)
```

Evolution only touches `notes/`; the `archive/` layer is never modified, and
each applied refactor is its own commit, so anything is revertible.

## Security

- The pre-commit hook blocks commits containing high-confidence secrets.
- `run` re-scans staged files and aborts the push if any are found.
- On a hit you get a desktop notification (so unattended scheduled runs are not
  silent).
- `local_state_dir/redaction_map.jsonl` holds reversible plaintext — it stays on
  the machine and must never be committed.
