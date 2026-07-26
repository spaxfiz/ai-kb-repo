"""SQLite state store."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any


class StateDB:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.migrate()

    def close(self) -> None:
        self.conn.close()

    def migrate(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        self.conn.executescript(schema_path.read_text(encoding="utf-8"))
        self.conn.commit()

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, tuple(params))
        self.conn.commit()
        return cur

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, tuple(params)))

    def one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.conn.execute(sql, tuple(params)).fetchone()
        return row

    def scalar_int(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Run a single-aggregate query (COUNT/SUM/...) and return it as int.

        Aggregate queries always return exactly one row, so the first column is
        safe to read; NULL (e.g. SUM over no rows) is normalized to 0.
        """
        row = self.conn.execute(sql, tuple(params)).fetchone()
        if row is None:
            return 0
        value = row[0]
        return int(value) if value is not None else 0

    def source_watermark(self, source: str) -> float | None:
        row = self.one(
            "SELECT MAX(last_seen) AS watermark FROM source_files WHERE source = ?", [source]
        )
        if row is None or row["watermark"] is None:
            return None
        return float(row["watermark"])

    def upsert_source_file(
        self, source: str, path: str, fingerprint: str, last_seen: float
    ) -> None:
        self.execute(
            """
            INSERT INTO source_files(source, path, fingerprint, last_seen)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(source, path) DO UPDATE SET
              fingerprint = excluded.fingerprint,
              last_seen = excluded.last_seen
            """,
            [source, path, fingerprint, last_seen],
        )

    def source_file_fingerprint(self, source: str, path: str) -> str | None:
        row = self.one(
            "SELECT fingerprint FROM source_files WHERE source = ? AND path = ?",
            [source, path],
        )
        return None if row is None else str(row["fingerprint"])

    def source_file_paths(self, source: str) -> list[str]:
        rows = self.query(
            "SELECT path FROM source_files WHERE source = ? ORDER BY path",
            [source],
        )
        return [str(row["path"]) for row in rows]

    def failed_staging_paths(self, source: str) -> set[str]:
        rows = self.query(
            "SELECT path FROM staging_files WHERE source = ? AND status = 'failed'",
            [source],
        )
        return {str(row["path"]) for row in rows}

    def upsert_staging_file(
        self, source: str, path: str, fingerprint: str, staged_path: str, collected_at: float
    ) -> None:
        self.execute(
            """
            INSERT INTO staging_files(source, path, fingerprint, staged_path, collected_at, status)
            VALUES (?, ?, ?, ?, ?, 'collected')
            ON CONFLICT(source, path) DO UPDATE SET
              fingerprint = excluded.fingerprint,
              staged_path = excluded.staged_path,
              collected_at = excluded.collected_at,
              status = 'collected',
              error = NULL
            """,
            [source, path, fingerprint, staged_path, collected_at],
        )

    def mark_staging_cleaned(self, source: str, path: str) -> None:
        self.execute(
            """
            UPDATE staging_files
            SET cleaned_at = ?, status = 'cleaned', error = NULL
            WHERE source = ? AND path = ?
            """,
            [time.time(), source, path],
        )

    def mark_staging_error(self, source: str, path: str, error: str) -> None:
        self.execute(
            "UPDATE staging_files SET status = 'failed', error = ? WHERE source = ? AND path = ?",
            [error, source, path],
        )

    def pending_staging_files(self) -> list[sqlite3.Row]:
        return self.query(
            "SELECT * FROM staging_files WHERE status = 'collected' ORDER BY collected_at"
        )

    def upsert_conversation(
        self,
        conv_id: str,
        source: str,
        host: str,
        cleaned_path: str | None = None,
        redacted_path: str | None = None,
        content_hash: str | None = None,
    ) -> None:
        existing = self.one(
            "SELECT content_hash FROM conversations WHERE conv_id = ?",
            [conv_id],
        )
        content_changed = (
            existing is not None
            and content_hash is not None
            and existing["content_hash"] is not None
            and str(existing["content_hash"]) != content_hash
        )
        if content_changed:
            self.execute(
                """
                UPDATE conversations
                SET redacted_path = NULL,
                    archive_md_path = NULL,
                    archive_json_path = NULL,
                    archived_at = NULL,
                    duplicate_of = NULL,
                    filtered_keep = NULL,
                    filter_reason = NULL,
                    distilled = 0
                WHERE conv_id = ?
                """,
                [conv_id],
            )
        self.execute(
            """
            INSERT INTO conversations(conv_id, source, host, cleaned_path, redacted_path, content_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(conv_id) DO UPDATE SET
              source = excluded.source,
              host = excluded.host,
              cleaned_path = COALESCE(excluded.cleaned_path, conversations.cleaned_path),
              redacted_path = COALESCE(excluded.redacted_path, conversations.redacted_path),
              content_hash = COALESCE(excluded.content_hash, conversations.content_hash)
            """,
            [conv_id, source, host, cleaned_path, redacted_path, content_hash, time.time()],
        )

    def conversations_needing_redaction(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT * FROM conversations
            WHERE cleaned_path IS NOT NULL AND redacted_path IS NULL
            ORDER BY created_at
            """
        )

    def conversations_needing_dedupe(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT * FROM conversations
            WHERE redacted_path IS NOT NULL AND content_hash IS NOT NULL AND duplicate_of IS NULL
            ORDER BY created_at
            """
        )

    def mark_duplicate(self, conv_id: str, duplicate_of: str) -> None:
        self.execute(
            "UPDATE conversations SET duplicate_of = ? WHERE conv_id = ?", [duplicate_of, conv_id]
        )

    def first_by_hash(self, content_hash: str, excluding: str) -> sqlite3.Row | None:
        return self.one(
            """
            SELECT * FROM conversations
            WHERE content_hash = ? AND conv_id != ? AND duplicate_of IS NULL
            ORDER BY archived_at IS NULL, created_at
            LIMIT 1
            """,
            [content_hash, excluding],
        )

    def conversations_needing_archive(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT * FROM conversations
            WHERE redacted_path IS NOT NULL
              AND archived_at IS NULL
              AND duplicate_of IS NULL
            ORDER BY created_at
            """
        )

    def mark_archived(self, conv_id: str, md_path: str, json_path: str) -> None:
        self.execute(
            """
            UPDATE conversations
            SET archived_at = ?, archive_md_path = ?, archive_json_path = ?
            WHERE conv_id = ?
            """,
            [time.time(), md_path, json_path, conv_id],
        )

    def conversations_needing_filter(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT * FROM conversations
            WHERE archived_at IS NOT NULL AND filtered_keep IS NULL AND duplicate_of IS NULL
            ORDER BY archived_at
            """
        )

    def mark_filtered(self, conv_id: str, keep: bool, reason: str) -> None:
        self.execute(
            "UPDATE conversations SET filtered_keep = ?, filter_reason = ? WHERE conv_id = ?",
            [1 if keep else 0, reason, conv_id],
        )

    def conversations_needing_distill(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT * FROM conversations
            WHERE filtered_keep = 1 AND distilled = 0 AND duplicate_of IS NULL
            ORDER BY archived_at
            """
        )

    def mark_distilled(self, conv_id: str) -> None:
        self.execute("UPDATE conversations SET distilled = 1 WHERE conv_id = ?", [conv_id])

    def record_signal(self, conv_id: str, keep: bool, reasons: str) -> None:
        self.execute(
            """
            INSERT INTO v2_signal(conv_id, keep, reasons, decided_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(conv_id) DO UPDATE SET
              keep = excluded.keep,
              reasons = excluded.reasons,
              decided_at = excluded.decided_at
            """,
            [conv_id, 1 if keep else 0, reasons, time.time()],
        )

    def add_msg_hashes(self, conv_id: str, hashes: list[str]) -> None:
        for msg_hash in hashes:
            self.execute(
                "INSERT OR IGNORE INTO v2_msg_hashes(conv_id, msg_hash) VALUES (?, ?)",
                [conv_id, msg_hash],
            )

    def repeat_conv_count(self, conv_id: str, hashes: list[str], min_shared: int = 2) -> int:
        """How many *other* conversations share at least ``min_shared`` user-message hashes."""
        if not hashes:
            return 0
        placeholders = ",".join("?" for _ in hashes)
        return self.scalar_int(
            f"""
            SELECT COUNT(*) FROM (
              SELECT conv_id FROM v2_msg_hashes
              WHERE msg_hash IN ({placeholders}) AND conv_id != ?
              GROUP BY conv_id
              HAVING COUNT(DISTINCT msg_hash) >= ?
            )
            """,
            [*hashes, conv_id, min_shared],
        )

    def conversations_needing_ingest(self) -> list[sqlite3.Row]:
        return self.query(
            """
            SELECT c.* FROM conversations AS c
            WHERE c.filtered_keep = 1 AND c.duplicate_of IS NULL
              AND NOT EXISTS (SELECT 1 FROM v2_ingested AS i WHERE i.conv_id = c.conv_id)
            ORDER BY c.archived_at
            """
        )

    def record_triage(self, conv_id: str, reason: str) -> None:
        self.execute(
            """
            INSERT INTO v2_triage(conv_id, reason, created_at) VALUES (?, ?, ?)
            ON CONFLICT(conv_id) DO UPDATE SET reason = excluded.reason
            """,
            [conv_id, reason, time.time()],
        )

    def triage_rows(self) -> list[sqlite3.Row]:
        return self.query("SELECT * FROM v2_triage ORDER BY created_at DESC")

    def mark_ingested(self, conv_id: str, entry_count: int) -> None:
        self.execute(
            """
            INSERT INTO v2_ingested(conv_id, entry_count, ingested_at)
            VALUES (?, ?, ?)
            ON CONFLICT(conv_id) DO UPDATE SET
              entry_count = excluded.entry_count,
              ingested_at = excluded.ingested_at
            """,
            [conv_id, entry_count, time.time()],
        )

    def register_note(
        self,
        slug: str,
        path: str,
        project: str | None,
        content_type: str,
        confidence: str,
        word_count: int,
        created: str,
    ) -> None:
        self.execute(
            """
            INSERT INTO notes(slug, path, project, content_type, confidence, word_count, created)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
              path = excluded.path,
              project = excluded.project,
              content_type = excluded.content_type,
              confidence = excluded.confidence,
              word_count = excluded.word_count,
              created = excluded.created
            """,
            [slug, path, project, content_type, confidence, word_count, created],
        )

    def add_redaction_hit(
        self, kind: str, placeholder: str, value_hash: str, location: str
    ) -> None:
        self.execute(
            """
            INSERT INTO redaction_hits(kind, placeholder, value_hash, location, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [kind, placeholder, value_hash, location, time.time()],
        )

    def begin_run(self, stage: str, host: str) -> str:
        run_id = str(uuid.uuid4())
        self.execute(
            """
            INSERT INTO runs(run_id, stage, host, started_at, status)
            VALUES (?, ?, ?, ?, 'running')
            """,
            [run_id, stage, host, time.time()],
        )
        return run_id

    def finish_run(
        self,
        run_id: str,
        status: str,
        counts: dict[str, int] | None = None,
        error: str | None = None,
    ) -> None:
        self.execute(
            """
            UPDATE runs
            SET ended_at = ?, status = ?, counts_json = ?, error = ?
            WHERE run_id = ?
            """,
            [time.time(), status, json.dumps(counts or {}), error, run_id],
        )

    def abandon_superseded_runs(self) -> int:
        """Close stale running rows when a newer terminal run already exists.

        A process interrupted outside Python may not reach ``finish_run``. If
        the same stage/host later completes, the old running row is only audit
        noise and should not keep status looking active.
        """
        cur = self.conn.execute(
            """
            UPDATE runs
            SET ended_at = COALESCE(ended_at, ?),
                status = 'abandoned',
                error = COALESCE(error, 'superseded by a newer completed run')
            WHERE status = 'running'
              AND EXISTS (
                SELECT 1
                FROM runs AS newer
                WHERE newer.stage = runs.stage
                  AND newer.host = runs.host
                  AND newer.started_at > runs.started_at
                  AND newer.status != 'running'
              )
            """,
            [time.time()],
        )
        self.conn.commit()
        return int(cur.rowcount)

    def status_summary(self) -> dict[str, Any]:
        self.abandon_superseded_runs()
        rows = self.query("SELECT source, COUNT(*) AS count FROM conversations GROUP BY source")
        runs = self.query(
            """
            SELECT stage, status, started_at, ended_at, error
            FROM runs
            ORDER BY started_at DESC
            LIMIT 10
            """
        )
        failed_count = self.scalar_int(
            "SELECT COUNT(*) FROM staging_files WHERE status = 'failed'"
        )
        failed = self.query(
            """
            SELECT source, path, error
            FROM staging_files
            WHERE status = 'failed'
            ORDER BY collected_at DESC
            LIMIT 10
            """
        )
        return {
            "conversations_by_source": {str(row["source"]): int(row["count"]) for row in rows},
            "recent_runs": [dict(row) for row in runs],
            "failed_staging_files": {
                "count": failed_count,
                "recent": [dict(row) for row in failed],
            },
        }
