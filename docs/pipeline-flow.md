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
distill -> classify -> curate -> aggregate -> reframe
```

`evolve` remains a separate low-frequency maintenance command.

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

## aggregate

When `[llm].enabled = true`, evidence notes are grouped by deterministic rules
(`project` + `topic-key`). Changed groups are sent to the LLM to create or
update a topic note under:

```text
notes/projects/<project>/_topics/<topic>.md
```

Evidence notes keep backlinks to the topic note and are marked
`content-type: evidence`. Topic notes are marked `content-type: topic` and carry
`aggregate-hash`, so unchanged groups are skipped on later runs.

## reframe

Keeps project folders as provenance while building a project-independent knowledge layer.
It enriches notes with a stable `knowledge-kind` and open `subjects` / `contexts`, then
generates cross-context topic pages under `notes/knowledge/topics/` when a subject appears
in enough notes and contexts. It also writes four MOC lenses: capability, problem, method,
and decision.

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

Writes an audit log of refactor candidates under:

```text
meta/refactor/proposals/<date>.md     # human-readable candidate list
meta/refactor/proposals/<date>.yaml   # machine-readable candidate data
```

With `evolve --apply` and `[llm].enabled`, the LLM decides per candidate whether
to split/merge/reorg/none and the executor applies only the high-confidence
decisions directly — no manual checkbox. It repoints body and frontmatter links
and commits each applied refactor separately. It modifies `notes/` only and
never touches `archive/`. Without LLM, `--apply` writes the audit log only.
