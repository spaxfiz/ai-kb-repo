# Pipeline Flow (v2)

The default daily flow is:

```text
collect
  -> clean
  -> redact
  -> dedupe
  -> archive
  -> signal
  -> index
  -> ingest
  -> stats
  (-> sync)
```

`signal` and `ingest` gate themselves: without `[llm].enabled`, signal runs
rules-only and ingest skips. The retired v1 organization layer
(distill/classify/curate/aggregate/reframe/evolve) keeps its files but left
the default chain — reach it with `run --only <stage>` during the transition.
`notes/_moc/` and `meta/stats/stats.json` are frozen: existing files stay,
nothing updates them.

Every run takes the run lock in `local_state_dir` and first applies any
verdict intents queued by the dashboard.

## Stage Details

## collect / clean / redact / dedupe

Unchanged from v1: discover tool traces, normalize into `CleanConversation`
JSON (thinking and system noise dropped), redact secrets locally (reversible
map never leaves the machine), mark exact-content duplicates.

## archive

Writes redacted conversations into the vault:

```text
archive/<source>/<YYYY>/<MM>/<YYYY-MM-DD>__<conversation-id>.{md,json}
```

Also appends a row to `v2/manifest/<host>.jsonl` mapping the stable conv_id
to the current archive path — entry citations resolve through this manifest,
so archive rewrites never break provenance. A one-time backfill covers
pre-v2 archives.

## signal

Default-drop. A conversation passes only with a provable structural signal:

- the user corrected the assistant right after a long answer
- a debugging arc closed (errors early, quiet tail)
- high effort (turn count / tool-call density)
- the same ask repeated across sessions (hash overlap)

Optional cheap-LLM second opinion behind `[v2].signal_llm_review` or
`run --llm`. Dropped conversations still live in the archive — this stage is
lossless.

## index

Per-host local hybrid index (`local_state_dir/index.sqlite3`, never
committed) over the whole vault — all hosts' archives plus `v2/entries/`.
FTS5 `unicode61` serves English, `trigram` + a CJK-bigram LIKE fallback serve
Chinese; sqlite-vec holds embeddings (LiteLLM API). Embedder or chunking
changes trigger a full rebuild; embedding outages degrade to keyword-only and
backfill on the next run.

## ingest

Signal-passed conversations go through one LLM call: route against the
`[v2].domains` whitelist, classify the relation against each domain's active
conclusions (new / supports / contradicts / supersedes), emit entries with
verbatim anchors. The LLM only proposes JSON — code writes the files. Each
entry is one commit under `v2/entries/<domain>/<host>-<ulid>.md`.
Contradictions dispute both sides and queue for the user; unroutable signal
lands in triage; identical cross-host content is skipped.

## stats

Deterministic per-host activity aggregate over the full archive (engineering
included), written to `v2/stats/<host>.json`. Rebuildable at any time.

## Derived views (never committed)

Domain dossiers and the adjudication queue are folded at read time from
entries + verdicts. The fold state machine: entries start active;
contradictions mark both sides disputed; verdicts settle (keep / supersede);
vanished targets invalidate the dispute; a manual `status:` in an entry's
frontmatter always wins.

## Commands on top of the pipeline

- `ai-kb ask "..."` — hybrid retrieval with citations; disputed conclusions
  are flagged inline; optional LLM answer synthesis.
- `ai-kb review` — local dashboard (127.0.0.1 only): activity overview,
  dossier diffs for the period, inline adjudication, suspected conflicts
  (vector similarity), triage.
- `ai-kb rebuild <domain>` — regenerate a dossier purely from cited source
  conversations; aborts loudly on dangling citations; user verdicts are
  injected as constraints so superseded conclusions cannot resurrect.
