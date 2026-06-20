"""Collect source files into local staging."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from ai_kb.adapters import ADAPTERS, WebExportAdapter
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
        failed_paths = ctx.db.failed_staging_paths(source.value)
        since = None if failed_paths else ctx.db.source_watermark(source.value)
        for path in adapter.discover(since):
            fingerprint = adapter.fingerprint(path)
            if (
                ctx.db.source_file_fingerprint(source.value, str(path)) == fingerprint
                and str(path) not in failed_paths
            ):
                skipped += 1
                continue
            staged_path = copy_to_staging(path, staging_root / source.value, fingerprint)
            now = time.time()
            ctx.db.upsert_staging_file(source.value, str(path), fingerprint, str(staged_path), now)
            ctx.db.upsert_source_file(source.value, str(path), fingerprint, path.stat().st_mtime)
            staged += 1

    web_adapter = WebExportAdapter(ctx.config.sources.web_export, ctx.config.host)
    if ctx.config.sources.web_export.enabled:
        failed_paths = ctx.db.failed_staging_paths("web-export")
        since = None if failed_paths else ctx.db.source_watermark("web-export")
        for path in web_adapter.discover(since):
            fingerprint = web_adapter.fingerprint(path)
            if (
                ctx.db.source_file_fingerprint("web-export", str(path)) == fingerprint
                and str(path) not in failed_paths
            ):
                skipped += 1
                continue
            staged_path = copy_to_staging(path, staging_root / "web-export", fingerprint)
            now = time.time()
            ctx.db.upsert_staging_file("web-export", str(path), fingerprint, str(staged_path), now)
            ctx.db.upsert_source_file("web-export", str(path), fingerprint, path.stat().st_mtime)
            staged += 1

    return StageResult(stage="collect", counts={"staged": staged, "skipped": skipped})


def copy_to_staging(path: Path, root: Path, fingerprint: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix or ".trace"
    target = root / f"{path.stem}-{fingerprint[:12]}{suffix}"
    shutil.copy2(path, target)
    return target
