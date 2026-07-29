"""U1: v2 layout, manifest, ULID, atomic write, config."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_kb.config import AppConfig, V2Config
from ai_kb.v2 import layout


def test_ulid_shape_and_uniqueness() -> None:
    ids = {layout.new_ulid() for _ in range(200)}
    assert len(ids) == 200
    for value in ids:
        assert len(value) == 26
        assert set(value) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")


def test_record_filename_carries_host() -> None:
    name = layout.record_filename("mac-1")
    assert name.startswith("mac-1-")
    assert name.endswith(".md")


def test_validate_domain_rejects_path_tricks() -> None:
    assert layout.validate_domain(" 投资 ") == "投资"
    for bad in ("", "a/b", "..", "a\\b", "x:y"):
        with pytest.raises(ValueError):
            layout.validate_domain(bad)


def test_atomic_write_creates_and_replaces(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "file.md"
    layout.atomic_write(target, "one")
    layout.atomic_write(target, "two")
    assert target.read_text(encoding="utf-8") == "two"
    assert not target.with_name(target.name + ".tmp").exists()


def test_manifest_latest_row_wins(tmp_path: Path) -> None:
    vault = tmp_path
    old = vault / "archive" / "x" / "a.json"
    new = vault / "archive" / "y" / "b.json"
    layout.record_manifest(vault, "mac", "conv-1", old.with_suffix(".md"), old)
    layout.record_manifest(vault, "mac", "conv-1", new.with_suffix(".md"), new)
    record = layout.load_manifest(vault)["conv-1"]
    assert record["json"] == "archive/y/b.json"


def test_resolve_conv_missing_returns_none(tmp_path: Path) -> None:
    assert layout.resolve_conv(tmp_path, "nope") is None


def test_resolve_conv_returns_existing_path(tmp_path: Path) -> None:
    vault = tmp_path
    json_path = vault / "archive" / "s" / "c.json"
    json_path.parent.mkdir(parents=True)
    json_path.write_text("{}", encoding="utf-8")
    layout.record_manifest(vault, "mac", "conv-2", json_path.with_suffix(".md"), json_path)
    assert layout.resolve_conv(vault, "conv-2") == json_path


def test_manifest_cross_host_latest_updated_at_wins(tmp_path: Path) -> None:
    vault = tmp_path
    layout.manifest_dir(vault).mkdir(parents=True)
    layout.manifest_path(vault, "a").write_text(
        json.dumps({"conv_id": "c", "json": "archive/a.json", "host": "a", "updated_at": "2026-01-01T00:00:00+00:00"})
        + "\n",
        encoding="utf-8",
    )
    layout.manifest_path(vault, "b").write_text(
        json.dumps({"conv_id": "c", "json": "archive/b.json", "host": "b", "updated_at": "2026-06-01T00:00:00+00:00"})
        + "\n",
        encoding="utf-8",
    )
    assert layout.load_manifest(vault)["c"]["json"] == "archive/b.json"


def test_backfill_only_own_host_and_idempotent(tmp_path: Path) -> None:
    vault = tmp_path
    mine = vault / "archive" / "claude_code" / "2026" / "07" / "a.json"
    theirs = vault / "archive" / "codex" / "2026" / "07" / "b.json"
    mine.parent.mkdir(parents=True)
    theirs.parent.mkdir(parents=True)
    mine.write_text(json.dumps({"id": "conv-mine", "host": "mac"}), encoding="utf-8")
    theirs.write_text(json.dumps({"id": "conv-theirs", "host": "win"}), encoding="utf-8")

    assert layout.backfill_manifest(vault, "mac") == 1
    assert layout.backfill_manifest(vault, "mac") == 0
    manifest = layout.load_manifest(vault)
    assert "conv-mine" in manifest
    assert "conv-theirs" not in manifest


def test_v2_config_defaults_and_validation() -> None:
    config = AppConfig.model_validate(
        {"host": "h", "data_repo_path": "/tmp/x", "local_state_dir": "/tmp/y"}
    )
    assert config.v2.domains == ["投资", "内容创作"]
    assert config.v2.embedding_model
    with pytest.raises(ValueError):
        V2Config.model_validate({"domains": ["ok", "bad/domain"]})
