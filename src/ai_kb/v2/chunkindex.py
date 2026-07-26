"""Local hybrid index over the whole vault: FTS5 dual-table + sqlite-vec.

The index lives in ``local_state_dir/index.sqlite3`` — a per-host derivative
of the vault that is never committed and can always be rebuilt (R2/KTD8).
English text is served by a ``unicode61`` FTS table, Chinese by ``trigram``;
vectors go to sqlite-vec. Embedder/chunking versions are recorded so a model
change triggers a full rebuild; per-record content hashes give resume.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_kb.context import Context
from ai_kb.models import CleanConversation, StageResult, model_from_json_file

CHUNK_VERSION = "1"
EMBED_BATCH = 64
_CJK = re.compile(r"[一-鿿]")


@dataclass
class IndexStats:
    indexed: int = 0
    skipped: int = 0
    chunks: int = 0
    vec_pending: int = 0
    fts_only: bool = False


def vector_support() -> bool:
    if not hasattr(sqlite3.Connection, "enable_load_extension"):
        return False
    try:
        import sqlite_vec  # noqa: F401
    except ImportError:
        return False
    return True


def embed_texts(ctx: Context, texts: list[str]) -> list[list[float]]:
    """Embed via LiteLLM. Raises on failure — callers downgrade to FTS-only."""
    import litellm

    response = litellm.embedding(
        model=ctx.config.v2.embedding_model,
        input=texts,
        api_key=ctx.config.llm.api_key,
        api_base=ctx.config.llm.api_base,
        timeout=ctx.config.llm.timeout_seconds,
    )
    data = sorted(response.data, key=lambda item: item["index"])
    return [list(map(float, item["embedding"])) for item in data]


class Index:
    def __init__(self, path: Path, dims: int, use_vec: bool) -> None:
        self.path = path
        self.dims = dims
        self.use_vec = use_vec and vector_support()
        self.conn = self._open()

    def _open(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        if self.use_vec:
            import sqlite_vec

            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks (
              id INTEGER PRIMARY KEY,
              kind TEXT NOT NULL,
              ref_id TEXT NOT NULL,
              seq INTEGER NOT NULL,
              text TEXT NOT NULL,
              source_path TEXT NOT NULL,
              vec_pending INTEGER NOT NULL DEFAULT 0,
              UNIQUE(kind, ref_id, seq)
            );
            CREATE TABLE IF NOT EXISTS indexed_refs (
              kind TEXT NOT NULL,
              ref_id TEXT NOT NULL,
              content_hash TEXT NOT NULL,
              indexed_at REAL NOT NULL,
              PRIMARY KEY (kind, ref_id)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_en USING fts5(
              text, content='chunks', content_rowid='id', tokenize='unicode61'
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_zh USING fts5(
              text, content='chunks', content_rowid='id', tokenize='trigram'
            );
            """
        )
        if self.use_vec:
            conn.execute(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(embedding float[{self.dims}])"
            )
        conn.commit()
        return conn

    def close(self) -> None:
        self.conn.close()

    def version_signature(self, embedder: str) -> str:
        return f"{CHUNK_VERSION}|{embedder}|{self.dims}"

    def stored_signature(self) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'signature'").fetchone()
        return None if row is None else str(row["value"])

    def write_signature(self, embedder: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES ('signature', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [self.version_signature(embedder)],
        )
        self.conn.commit()

    def is_current(self, kind: str, ref_id: str, content_hash: str) -> bool:
        row = self.conn.execute(
            "SELECT content_hash FROM indexed_refs WHERE kind = ? AND ref_id = ?",
            [kind, ref_id],
        ).fetchone()
        return row is not None and str(row["content_hash"]) == content_hash

    def replace_ref(
        self,
        kind: str,
        ref_id: str,
        content_hash: str,
        chunks: list[str],
        source_path: str,
        embeddings: list[list[float]] | None,
    ) -> int:
        old_ids = [
            int(row["id"])
            for row in self.conn.execute(
                "SELECT id FROM chunks WHERE kind = ? AND ref_id = ?", [kind, ref_id]
            )
        ]
        for chunk_id in old_ids:
            self.conn.execute("INSERT INTO fts_en(fts_en, rowid, text) VALUES('delete', ?, '')", [chunk_id])
            self.conn.execute("INSERT INTO fts_zh(fts_zh, rowid, text) VALUES('delete', ?, '')", [chunk_id])
            if self.use_vec:
                self.conn.execute("DELETE FROM vec_chunks WHERE rowid = ?", [chunk_id])
        self.conn.execute("DELETE FROM chunks WHERE kind = ? AND ref_id = ?", [kind, ref_id])

        pending = embeddings is None
        for seq, text in enumerate(chunks):
            cur = self.conn.execute(
                "INSERT INTO chunks(kind, ref_id, seq, text, source_path, vec_pending) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [kind, ref_id, seq, text, source_path, 1 if pending else 0],
            )
            chunk_id = int(cur.lastrowid or 0)
            self.conn.execute("INSERT INTO fts_en(rowid, text) VALUES (?, ?)", [chunk_id, text])
            self.conn.execute("INSERT INTO fts_zh(rowid, text) VALUES (?, ?)", [chunk_id, text])
            if not pending and self.use_vec and embeddings is not None:
                self._insert_vector(chunk_id, embeddings[seq])
        self.conn.execute(
            "INSERT INTO indexed_refs(kind, ref_id, content_hash, indexed_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(kind, ref_id) DO UPDATE SET content_hash = excluded.content_hash, "
            "indexed_at = excluded.indexed_at",
            [kind, ref_id, content_hash, time.time()],
        )
        self.conn.commit()
        return len(chunks)

    def _insert_vector(self, chunk_id: int, embedding: list[float]) -> None:
        import sqlite_vec

        self.conn.execute(
            "INSERT OR REPLACE INTO vec_chunks(rowid, embedding) VALUES (?, ?)",
            [chunk_id, sqlite_vec.serialize_float32(embedding)],
        )

    def pending_chunks(self, limit: int = 512) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT id, text FROM chunks WHERE vec_pending = 1 ORDER BY id LIMIT ?", [limit]
            )
        )

    def fill_vectors(self, rows: list[sqlite3.Row], embeddings: list[list[float]]) -> None:
        for row, embedding in zip(rows, embeddings, strict=True):
            if self.use_vec:
                self._insert_vector(int(row["id"]), embedding)
            self.conn.execute("UPDATE chunks SET vec_pending = 0 WHERE id = ?", [int(row["id"])])
        self.conn.commit()

    def fts_search(self, query: str, limit: int = 20) -> list[sqlite3.Row]:
        tables = ["fts_zh"] if _CJK.search(query) else ["fts_en"]
        if _CJK.search(query) and re.search(r"[A-Za-z]{3,}", query):
            tables = ["fts_zh", "fts_en"]
        results: list[sqlite3.Row] = []
        for table in tables:
            try:
                results.extend(
                    self.conn.execute(
                        f"""
                        SELECT c.id, c.kind, c.ref_id, c.seq, c.text, c.source_path,
                               bm25({table}) AS score
                        FROM {table} JOIN chunks AS c ON c.id = {table}.rowid
                        WHERE {table} MATCH ?
                        ORDER BY score LIMIT ?
                        """,
                        [_fts_query(query), limit],
                    )
                )
            except sqlite3.OperationalError:
                continue
        return results

    def vec_search(self, embedding: list[float], limit: int = 20) -> list[sqlite3.Row]:
        if not self.use_vec:
            return []
        import sqlite_vec

        return list(
            self.conn.execute(
                """
                SELECT c.id, c.kind, c.ref_id, c.seq, c.text, c.source_path, v.distance
                FROM vec_chunks AS v JOIN chunks AS c ON c.id = v.rowid
                WHERE v.embedding MATCH ? AND v.k = ?
                ORDER BY v.distance
                """,
                [sqlite_vec.serialize_float32(embedding), limit],
            )
        )


def _fts_query(query: str) -> str:
    terms = [t for t in re.split(r"[^\w一-鿿]+", query) if t]
    return " OR ".join(f'"{term}"' for term in terms) or '""'


def open_index(ctx: Context) -> Index:
    index = Index(
        ctx.state_dir / "index.sqlite3",
        dims=ctx.config.v2.embedding_dimensions,
        use_vec=True,
    )
    signature = index.version_signature(ctx.config.v2.embedding_model)
    if index.stored_signature() not in (None, signature):
        index.close()
        index.path.unlink()
        index = Index(index.path, dims=ctx.config.v2.embedding_dimensions, use_vec=True)
    index.write_signature(ctx.config.v2.embedding_model)
    return index


def chunk_conversation(conv: CleanConversation, chunk_chars: int) -> list[str]:
    blocks = [f"{m.role.value}: {m.text.strip()}" for m in conv.messages if m.text.strip()]
    return _pack(blocks, chunk_chars)


def chunk_text(text: str, chunk_chars: int) -> list[str]:
    blocks = [b.strip() for b in re.split(r"\n{2,}", text) if b.strip()]
    return _pack(blocks, chunk_chars)


def _pack(blocks: list[str], chunk_chars: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for block in blocks:
        while len(block) > chunk_chars:
            head, block = block[:chunk_chars], block[chunk_chars:]
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        candidate = f"{current}\n{block}".strip() if current else block
        if len(candidate) > chunk_chars and current:
            chunks.append(current)
            current = block
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def run(ctx: Context) -> StageResult:
    index = open_index(ctx)
    stats = IndexStats(fts_only=not index.use_vec)
    try:
        _index_archives(ctx, index, stats)
        _index_entries(ctx, index, stats)
        _retry_pending(ctx, index, stats)
    finally:
        index.close()
    counts = {
        "indexed": stats.indexed,
        "skipped": stats.skipped,
        "chunks": stats.chunks,
        "vec_pending": stats.vec_pending,
        "fts_only": 1 if stats.fts_only else 0,
    }
    return StageResult(stage="index", counts=counts)


def _embed_or_none(ctx: Context, index: Index, chunks: list[str]) -> list[list[float]] | None:
    if not index.use_vec or not ctx.config.llm.enabled:
        return None
    try:
        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH):
            embeddings.extend(embed_texts(ctx, chunks[start : start + EMBED_BATCH]))
        return embeddings
    except Exception as exc:
        ctx.logger.warning("index_embed_failed", error=str(exc))
        return None


def _index_archives(ctx: Context, index: Index, stats: IndexStats) -> None:
    archive_root = ctx.vault_dir / "archive"
    if not archive_root.exists():
        return
    for json_path in sorted(archive_root.rglob("*.json")):
        try:
            conv = model_from_json_file(CleanConversation, json_path)
        except Exception:
            continue
        if index.is_current("conv", conv.id, conv.content_hash):
            stats.skipped += 1
            continue
        chunks = chunk_conversation(conv, ctx.config.v2.chunk_chars)
        if not chunks:
            continue
        embeddings = _embed_or_none(ctx, index, chunks)
        stats.chunks += index.replace_ref(
            "conv", conv.id, conv.content_hash, chunks, str(json_path), embeddings
        )
        if embeddings is None and index.use_vec:
            stats.vec_pending += len(chunks)
        stats.indexed += 1


def _index_entries(ctx: Context, index: Index, stats: IndexStats) -> None:
    entries_root = ctx.vault_dir / "v2" / "entries"
    if not entries_root.exists():
        return
    for md_path in sorted(entries_root.rglob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        entry_id = md_path.stem
        if index.is_current("entry", entry_id, content_hash):
            stats.skipped += 1
            continue
        chunks = chunk_text(text, ctx.config.v2.chunk_chars)
        if not chunks:
            continue
        embeddings = _embed_or_none(ctx, index, chunks)
        stats.chunks += index.replace_ref(
            "entry", entry_id, content_hash, chunks, str(md_path), embeddings
        )
        if embeddings is None and index.use_vec:
            stats.vec_pending += len(chunks)
        stats.indexed += 1


def _retry_pending(ctx: Context, index: Index, stats: IndexStats) -> None:
    if not index.use_vec or not ctx.config.llm.enabled:
        return
    rows = index.pending_chunks()
    if not rows:
        return
    try:
        for start in range(0, len(rows), EMBED_BATCH):
            batch = rows[start : start + EMBED_BATCH]
            embeddings = embed_texts(ctx, [str(row["text"]) for row in batch])
            index.fill_vectors(batch, embeddings)
            stats.vec_pending = max(0, stats.vec_pending - len(batch))
    except Exception as exc:
        ctx.logger.warning("index_backfill_failed", error=str(exc))


def load_json(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8")))
