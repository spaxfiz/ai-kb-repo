"""Batch selection helpers for LLM-backed stages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

DEFAULT_DISTILL_TARGET_BYTES = 128_000
DEFAULT_CLASSIFY_TARGET_BYTES = 96_000
DEFAULT_MAX_ITEMS = 10


def file_size_bytes(path: str | Path | None) -> int:
    if not path:
        return 0
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0


def pick_batch[T](
    rows: Sequence[T],
    path_of: Callable[[T], str | Path | None],
    *,
    target_bytes: int,
    max_items: int = DEFAULT_MAX_ITEMS,
) -> tuple[list[T], dict[str, int]]:
    """Pick a batch by accumulating file sizes until the byte budget fits."""
    selected: list[T] = []
    total_bytes = 0
    for row in rows:
        if len(selected) >= max_items:
            break
        size = file_size_bytes(path_of(row))
        if selected and total_bytes + size > target_bytes:
            break
        selected.append(row)
        total_bytes += size
        if total_bytes >= target_bytes:
            break
    if not selected and rows:
        first = rows[0]
        selected = [first]
        total_bytes = file_size_bytes(path_of(first))
    return selected, {
        "batch_items": len(selected),
        "batch_bytes": total_bytes,
        "batch_target_bytes": target_bytes,
        "batch_max_items": max_items,
    }
