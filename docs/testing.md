# Testing

Run tests from the project virtual environment:

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check src tests
```

## Current Coverage Areas

The test suite includes:

- Config loading and Windows BOM compatibility.
- Source cleaning and thinking removal, including the real Claude `message`-envelope format.
- High-confidence redaction and reversible local mapping.
- Secret scanner behavior.
- Note writer frontmatter output.
- Stats generation.
- LLM aggregation: rule grouping, topic-note creation, and unchanged-group skip.
- Note evolution: split proposal -> apply, with body + frontmatter link repair, archive layer untouched.
- Non-LLM end-to-end `run --no-sync` smoke test.

## Why Tests Do Not Call Real LLMs

LLM calls are intentionally not made in tests. The LiteLLM boundary is structured so tests can mock it later without spending tokens or depending on network/API state.

## Manual Smoke Test

```powershell
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue work\tmp
New-Item -ItemType Directory -Force work\tmp\sample-source | Out-Null

@'
{"sessionId":"sample","timestamp":"2026-06-16T10:00:00+08:00","role":"user","content":"Need an architecture decision token=demo-token"}
{"sessionId":"sample","timestamp":"2026-06-16T10:01:00+08:00","role":"assistant","content":[{"type":"thinking","text":"hidden thought"},{"type":"text","text":"Decision: use SQLite for state because it is simple and rebuildable."}]}
'@ | Set-Content -Encoding UTF8 work\tmp\sample-source\sample.jsonl

@'
host = "windows"
data_repo_path = "work/tmp/vault"
local_state_dir = "work/tmp/state"

[sources.claude_code]
enabled = true
paths = ["work/tmp/sample-source"]
glob = "**/*.jsonl"

[sources.web_export]
enabled = false
inbox = "work/tmp/inbox"

[llm]
enabled = false
filter_model = "mock"
distill_model = "mock"
classify_model = "mock"
aggregate_model = "mock"
evolve_model = "mock"
temperature = 0.2
max_retries = 1
'@ | Set-Content -Encoding UTF8 work\tmp\sample-config.toml

.venv\Scripts\python -m ai_kb.cli run --no-sync --config work\tmp\sample-config.toml
.venv\Scripts\python -m ai_kb.cli secret-scan work\tmp\vault
```

Expected:

- Archive markdown/json files are created.
- The thinking text is absent.
- The fake secret is replaced with `<REDACTED:...>`.
- `meta/stats/stats.json` exists.
- `notes/_moc/_dashboard.md` exists.
