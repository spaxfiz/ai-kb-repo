"""Collect source files into local staging."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterable
from pathlib import Path

from ai_kb.adapters import ADAPTERS, WebExportAdapter
from ai_kb.adapters.base import SourceAdapter
from ai_kb.context import Context
from ai_kb.models import StageResult


def run(ctx: Context) -> StageResult:
    staged = 0
    skipped = 0
    staging_root = ctx.state_dir / "staging" / "raw"
    staging_root.mkdir(parents=True, exist_ok=True)

    for source, adapter_cls in ADAPTERS.items():
        source_config = ctx.config.source_config(source)
        if source_config is None or not source_config.enabled:
            continue
        adapter = adapter_cls(source_config, ctx.config.host)
        source_staged, source_skipped = collect_source(
            ctx, source.value, adapter, staging_root / source.value
        )
        staged += source_staged
        skipped += source_skipped

    web_adapter = WebExportAdapter(ctx.config.sources.web_export, ctx.config.host)
    if ctx.config.sources.web_export.enabled:
        source_staged, source_skipped = collect_source(
            ctx, "web-export", web_adapter, staging_root / "web-export"
        )
        staged += source_staged
        skipped += source_skipped

    return StageResult(stage="collect", counts={"staged": staged, "skipped": skipped})


def collect_source(
    ctx: Context,
    source_name: str,
    adapter: SourceAdapter | WebExportAdapter,
    staging_root: Path,
) -> tuple[int, int]:
    staged = 0
    skipped = 0
    failed_paths = ctx.db.failed_staging_paths(source_name)
    since = None if failed_paths else ctx.db.source_watermark(source_name)
    candidates = unique_existing_paths(adapter.discover(since), ctx.db.source_file_paths(source_name))
    for path in candidates:
        if not path.exists():
            continue
        fingerprint = adapter.fingerprint(path)
        path_key = str(path)
        if (
            ctx.db.source_file_fingerprint(source_name, path_key) == fingerprint
            and path_key not in failed_paths
        ):
            skipped += 1
            continue
        staged_path = copy_to_staging(path, staging_root, fingerprint)
        now = time.time()
        ctx.db.upsert_staging_file(source_name, path_key, fingerprint, str(staged_path), now)
        ctx.db.upsert_source_file(source_name, path_key, fingerprint, path.stat().st_mtime)
        staged += 1
    return staged, skipped


def unique_existing_paths(discovered: Iterable[Path], known_paths: Iterable[str]) -> list[Path]:
    paths: dict[str, Path] = {}
    for raw in known_paths:
        path = Path(raw)
        if path.exists():
            paths[str(path)] = path
    for path in discovered:
        paths[str(path)] = path
    return list(paths.values())


def copy_to_staging(path: Path, root: Path, fingerprint: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix or ".trace"
    target = root / f"{path.stem}-{fingerprint[:12]}{suffix}"
    shutil.copy2(path, target)
    return target
