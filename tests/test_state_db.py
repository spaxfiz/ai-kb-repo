from __future__ import annotations

from pathlib import Path

from ai_kb.state.db import StateDB


def test_status_summary_abandons_superseded_running_runs(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "state.sqlite3")
    try:
        old_run = db.begin_run("aggregate", "windows")
        new_run = db.begin_run("aggregate", "windows")
        db.finish_run(new_run, "success", {"groups": 1}, "")

        summary = db.status_summary()

        old = db.one("SELECT status, ended_at, error FROM runs WHERE run_id = ?", [old_run])
        assert old is not None
        assert old["status"] == "abandoned"
        assert old["ended_at"] is not None
        assert old["error"] == "superseded by a newer completed run"
        assert summary["recent_runs"][0]["status"] == "success"
        assert summary["recent_runs"][1]["status"] == "abandoned"
    finally:
        db.close()


def test_status_summary_keeps_current_running_run(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "state.sqlite3")
    try:
        run_id = db.begin_run("aggregate", "windows")

        summary = db.status_summary()

        row = db.one("SELECT status, ended_at FROM runs WHERE run_id = ?", [run_id])
        assert row is not None
        assert row["status"] == "running"
        assert row["ended_at"] is None
        assert summary["recent_runs"][0]["status"] == "running"
    finally:
        db.close()


def test_upsert_conversation_resets_downstream_state_when_content_changes(
    tmp_path: Path,
) -> None:
    db = StateDB(tmp_path / "state.sqlite3")
    try:
        db.upsert_conversation(
            "session-1",
            "codex",
            "macos",
            cleaned_path="/state/clean/session-1.json",
            redacted_path="/state/redacted/session-1.json",
            content_hash="old-hash",
        )
        db.mark_archived("session-1", "/vault/archive/session-1.md", "/vault/archive/session-1.json")
        db.mark_duplicate("session-1", "session-0")
        db.mark_filtered("session-1", True, "matched keyword")
        db.mark_distilled("session-1")

        db.upsert_conversation(
            "session-1",
            "codex",
            "macos",
            cleaned_path="/state/clean/session-1-new.json",
            content_hash="new-hash",
        )

        row = db.one("SELECT * FROM conversations WHERE conv_id = ?", ["session-1"])
        assert row is not None
        assert row["cleaned_path"] == "/state/clean/session-1-new.json"
        assert row["content_hash"] == "new-hash"
        assert row["redacted_path"] is None
        assert row["archive_md_path"] is None
        assert row["archive_json_path"] is None
        assert row["archived_at"] is None
        assert row["duplicate_of"] is None
        assert row["filtered_keep"] is None
        assert row["filter_reason"] is None
        assert row["distilled"] == 0
        assert [pending["conv_id"] for pending in db.conversations_needing_redaction()] == [
            "session-1"
        ]
    finally:
        db.close()
