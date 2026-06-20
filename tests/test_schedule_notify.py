from __future__ import annotations

from pathlib import Path

from ai_kb import notify, schedule


def test_notify_never_raises(monkeypatch) -> None:
    # Force the backend to blow up; notify must swallow it and return False.
    def boom(*args, **kwargs):
        raise OSError("no notifier")

    monkeypatch.setattr(notify.subprocess, "run", boom)
    monkeypatch.setattr(notify.shutil, "which", lambda _: "/usr/bin/notify-send")
    assert notify.notify("title", "msg") is False


def test_schedule_status_is_idempotent_query(monkeypatch) -> None:
    # Simulate "task already exists" on every backend and confirm status reports it.
    monkeypatch.setattr(schedule, "_windows_task_exists", lambda: True)
    monkeypatch.setattr(schedule, "_read_crontab", lambda: f"x\n{schedule.CRON_MARKER}\n")
    monkeypatch.setattr(schedule, "_macos_plist_path", lambda: Path(__file__))  # exists
    result = schedule.status()
    assert result.already_existed is True


def test_schedule_install_skips_when_present(monkeypatch, tmp_path: Path) -> None:
    # If the task already exists, install must not attempt creation.
    monkeypatch.setattr(schedule, "_windows_task_exists", lambda: True)
    monkeypatch.setattr(schedule, "_macos_plist_path", lambda: tmp_path / "exists.plist")
    (tmp_path / "exists.plist").write_text("x", encoding="utf-8")
    monkeypatch.setattr(schedule, "_read_crontab", lambda: f"{schedule.CRON_MARKER}\n")

    called = {"run": False}

    def fail_run(*a, **k):
        called["run"] = True
        raise AssertionError("should not create when present")

    monkeypatch.setattr(schedule.subprocess, "run", fail_run)

    result = schedule.install_daily(
        Path("python"), tmp_path, tmp_path / "config.local.toml", hour=21, minute=0
    )
    assert result.already_existed is True
    assert called["run"] is False
