"""Runtime context shared by pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import structlog

from ai_kb.config import AppConfig
from ai_kb.state.db import StateDB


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
