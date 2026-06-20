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
