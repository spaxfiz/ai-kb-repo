from __future__ import annotations

from pathlib import Path

from ai_kb.pipeline.batching import pick_batch


def test_pick_batch_uses_byte_budget(tmp_path: Path) -> None:
    files = []
    for name, size in [("a.md", 10), ("b.md", 20), ("c.md", 30), ("d.md", 80)]:
        path = tmp_path / name
        path.write_bytes(b"x" * size)
        files.append(path)

    selected, stats = pick_batch(files, lambda path: path, target_bytes=60, max_items=10)

    assert [p.name for p in selected] == ["a.md", "b.md", "c.md"]
    assert stats["batch_items"] == 3
    assert stats["batch_bytes"] == 60


def test_pick_batch_keeps_first_large_item(tmp_path: Path) -> None:
    file_path = tmp_path / "big.md"
    file_path.write_bytes(b"x" * 100)

    selected, stats = pick_batch([file_path], lambda path: path, target_bytes=60, max_items=10)

    assert selected == [file_path]
    assert stats["batch_items"] == 1
    assert stats["batch_bytes"] == 100
