"""Install a daily system-level scheduled task that runs ``ai-kb run``.

Idempotent: every backend checks whether the ai-kb task already exists before
creating it, so re-running cold-start never produces duplicates. One task name
is reused across platforms:

- Windows: Task Scheduler (schtasks)
- macOS:   launchd user agent (~/Library/LaunchAgents)
- Linux:   crontab (a marked line)
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

TASK_NAME = "ai-kb-daily"
CRON_MARKER = "# ai-kb-daily"
LAUNCHD_LABEL = "com.ai-kb.daily"


@dataclass(frozen=True)
class ScheduleResult:
    ok: bool
    already_existed: bool
    message: str


def install_daily(
    python: Path,
    project_dir: Path,
    config: Path,
    hour: int = 21,
    minute: int = 0,
    llm: bool = True,
) -> ScheduleResult:
    """Install (or detect) a daily task running ``python -m ai_kb.cli run`` at HH:MM.

    ``run`` pushes by default, so the scheduled job needs no separate sync step.
    When ``llm=True`` (the default), ``--llm`` is appended so distill/classify/
    aggregate run automatically every day.
    """
    if sys.platform == "win32":
        return _install_windows(python, project_dir, config, hour, minute, llm)
    if sys.platform == "darwin":
        return _install_macos(python, project_dir, config, hour, minute, llm)
    return _install_linux(python, project_dir, config, hour, minute, llm)


def status() -> ScheduleResult:
    """Report whether the daily task is currently installed."""
    if sys.platform == "win32":
        exists = _windows_task_exists()
    elif sys.platform == "darwin":
        exists = _macos_plist_path().exists()
    else:
        exists = CRON_MARKER in _read_crontab()
    return ScheduleResult(
        ok=True, already_existed=exists, message="installed" if exists else "not installed"
    )


# --------------------------------------------------------------------------- #
# Windows
# --------------------------------------------------------------------------- #


def _windows_task_exists() -> bool:
    result = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _install_windows(
    python: Path, project_dir: Path, config: Path, hour: int, minute: int, llm: bool
) -> ScheduleResult:
    if _windows_task_exists():
        return ScheduleResult(True, True, f"task '{TASK_NAME}' already exists; left as is")
    llm_flag = " --llm" if llm else ""
    command = f'"{python}" -m ai_kb.cli run --config "{config}"{llm_flag}'
    result = subprocess.run(
        [
            "schtasks", "/Create", "/TN", TASK_NAME,
            "/TR", command,
            "/SC", "DAILY",
            "/ST", f"{hour:02d}:{minute:02d}",
            "/F",
        ],
        cwd=project_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ScheduleResult(False, False, result.stderr.strip() or result.stdout.strip())
    return ScheduleResult(True, False, f"created daily task '{TASK_NAME}' at {hour:02d}:{minute:02d}")


# --------------------------------------------------------------------------- #
# macOS (launchd)
# --------------------------------------------------------------------------- #


def _macos_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def _install_macos(python: Path, project_dir: Path, config: Path, hour: int, minute: int, llm: bool) -> ScheduleResult:
    plist_path = _macos_plist_path()
    if plist_path.exists():
        return ScheduleResult(True, True, f"launch agent already exists at {plist_path}")
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    llm_args = "    <string>--llm</string>\n" if llm else ""
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LAUNCHD_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python}</string>
    <string>-m</string><string>ai_kb.cli</string>
    <string>run</string>
    <string>--config</string><string>{config}</string>
{llm_args}  </array>
  <key>WorkingDirectory</key><string>{project_dir}</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>{minute}</integer></dict>
  <key>StandardErrorPath</key><string>{project_dir}/work/ai-kb-cron.log</string>
  <key>StandardOutPath</key><string>{project_dir}/work/ai-kb-cron.log</string>
</dict>
</plist>
"""
    plist_path.write_text(plist, encoding="utf-8")
    subprocess.run(["launchctl", "load", str(plist_path)], capture_output=True, text=True, check=False)
    return ScheduleResult(True, False, f"installed launch agent at {plist_path}")


# --------------------------------------------------------------------------- #
# Linux (crontab)
# --------------------------------------------------------------------------- #


def _read_crontab() -> str:
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else ""


def _install_linux(
    python: Path, project_dir: Path, config: Path, hour: int, minute: int, llm: bool
) -> ScheduleResult:
    existing = _read_crontab()
    if CRON_MARKER in existing:
        return ScheduleResult(True, True, "crontab already has an ai-kb-daily entry")
    llm_flag = " --llm" if llm else ""
    line = (
        f'{minute} {hour} * * * cd "{project_dir}" && "{python}"'
        f' -m ai_kb.cli run --config "{config}"{llm_flag} {CRON_MARKER}'
    )
    new_crontab = existing.rstrip("\n") + ("\n" if existing.strip() else "") + line + "\n"
    result = subprocess.run(
        ["crontab", "-"], input=new_crontab, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        return ScheduleResult(False, False, result.stderr.strip() or result.stdout.strip())
    return ScheduleResult(True, False, f"added crontab entry at {hour:02d}:{minute:02d}")
