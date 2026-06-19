# Pipeline Flow

The main non-LLM flow is:

```text
collect
  -> clean
  -> redact
  -> dedupe
  -> archive
  -> filter
  -> index
  -> stats
```

LLM stages are opt-in:

```text
distill -> classify -> evolve
```

## Stage Details

## collect

Scans enabled source paths, fingerprints changed files, and copies them into:

```text
local_state_dir/staging/raw/
```

It never modifies source files.

## clean

Parses staged traces into `CleanConversation` JSON.

It removes:

- `thinking`
- `redacted_thinking`
- `reasoning`
- heartbeat/system noise

It preserves user/assistant/tool content and summarizes oversized tool payloads.

## redact

Runs high-confidence secret patterns and entropy-with-context checks.

Safe output:

```text
local_state_dir/staging/redacted/<conversation-id>.json
```

Local-only reversible map:

```text
local_state_dir/redaction_map.jsonl
```

## dedupe

Uses normalized message content hashes to mark exact duplicates.

v1 intentionally avoids fuzzy/minhash dedupe to reduce false merges.

## archive

Writes redacted conversations into the data repo:

```text
archive/<source>/<YYYY>/<MM>/<YYYY-MM-DD>__<conversation-id>.md
archive/<source>/<YYYY>/<MM>/<YYYY-MM-DD>__<conversation-id>.json
```

## filter

Uses local rules to decide whether a conversation is worth distilling.

This stage does not require an LLM.

## distill

When `[llm].enabled = true`, selected conversations are sent through LiteLLM and turned into atomic notes.

## classify

When `[llm].enabled = true`, inbox notes are classified into project folders and tagged.

## index

Writes Obsidian index files:

```text
notes/_moc/AI-KB-MOC.md
notes/_moc/_dashboard.md
```

## stats

Writes:

```text
meta/stats/stats.json
```

The dashboard reads this file.

## evolve

Generates refactor proposals under:

```text
meta/refactor/proposals/
```

`--apply` is intentionally conservative and should be expanded only after real proposal examples are available.
