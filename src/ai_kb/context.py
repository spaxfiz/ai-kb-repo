"""Runtime context shared by pipeline stages."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

import structlog

from ai_kb.config import AppConfig
from ai_kb.state.db import StateDB

STALE_LOCK_SECONDS = 12 * 3600


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class RunLock:
    """Best-effort single-runner lock so the daily pipeline and dashboard writes
    never mutate the vault concurrently. Stale locks (dead pid or too old) are
    reclaimed automatically."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "run.lock"

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and not self._is_stale():
            return False
        self.path.unlink(missing_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "started_at": time.time()}, fh)
        return True

    def release(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if int(data.get("pid") or 0) == os.getpid():
            self.path.unlink(missing_ok=True)

    def held_by_other(self) -> bool:
        return self.path.exists() and not self._is_stale()

    def _is_stale(self) -> bool:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return True
        pid = int(data.get("pid") or 0)
        started = float(data.get("started_at") or 0.0)
        if pid == os.getpid():
            return False
        if time.time() - started > STALE_LOCK_SECONDS:
            return True
        return not _pid_alive(pid)

    def __enter__(self) -> RunLock:
        if not self.acquire():
            raise RuntimeError(f"another ai-kb run holds the lock: {self.path}")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


@dataclass
class Context:
    config: AppConfig
    db: StateDB
    logger: structlog.BoundLogger
    dry_run: bool = False

    @property
    def state_dir(self) -> Path:
        return self.config.local_state_dir

    @property
    def vault_dir(self) -> Path:
        return self.config.data_repo_path


def make_context(config: AppConfig, verbose: bool = False, dry_run: bool = False) -> Context:
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.KeyValueRenderer(key_order=["timestamp", "level", "event"]),
        ]
    )
    logger = structlog.get_logger().bind(host=config.host, verbose=verbose)
    config.local_state_dir.mkdir(parents=True, exist_ok=True)
    config.data_repo_path.mkdir(parents=True, exist_ok=True)
    db = StateDB(config.local_state_dir / "state.sqlite3")
    return Context(config=config, db=db, logger=logger, dry_run=dry_run)
