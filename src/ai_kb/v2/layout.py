"""v2 vault layout: paths, ULIDs, atomic writes, and the per-host manifest.

All shared mutable state in the vault is one-record-one-file, filenames carry
``<host>-<ulid>``; the manifest maps stable conv_ids to current archive paths
so entry citations survive archive rewrites.
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_UNSAFE_DOMAIN_CHARS = set('/\\:*?"<>|\0')


def new_ulid() -> str:
    ts = int(time.time() * 1000)
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ts << 80) | rand
    chars: list[str] = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def v2_dir(vault: Path) -> Path:
    return vault / "v2"


def manifest_dir(vault: Path) -> Path:
    return v2_dir(vault) / "manifest"


def manifest_path(vault: Path, host: str) -> Path:
    return manifest_dir(vault) / f"{host}.jsonl"


def entries_dir(vault: Path, domain: str) -> Path:
    return v2_dir(vault) / "entries" / validate_domain(domain)


def verdicts_dir(vault: Path) -> Path:
    return v2_dir(vault) / "verdicts"


def stats_dir(vault: Path) -> Path:
    return v2_dir(vault) / "stats"


def stats_path(vault: Path, host: str) -> Path:
    return stats_dir(vault) / f"{host}.json"


def record_filename(host: str) -> str:
    return f"{host}-{new_ulid()}.md"


def validate_domain(domain: str) -> str:
    clean = domain.strip()
    if not clean or clean in {".", ".."} or any(ch in _UNSAFE_DOMAIN_CHARS for ch in clean):
        raise ValueError(f"invalid domain name: {domain!r}")
    return clean


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _rel(vault: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(vault.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def record_manifest(
    vault: Path,
    host: str,
    conv_id: str,
    md_path: Path,
    json_path: Path,
) -> None:
    record = {
        "conv_id": conv_id,
        "md": _rel(vault, md_path),
        "json": _rel(vault, json_path),
        "host": host,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    path = manifest_path(vault, host)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_manifest(vault: Path) -> dict[str, dict[str, Any]]:
    """conv_id -> latest record across every host's manifest file."""
    result: dict[str, dict[str, Any]] = {}
    mdir = manifest_dir(vault)
    if not mdir.exists():
        return result
    for file in sorted(mdir.glob("*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            conv_id = str(record.get("conv_id") or "")
            if not conv_id:
                continue
            existing = result.get(conv_id)
            if existing is None or str(record.get("updated_at") or "") >= str(
                existing.get("updated_at") or ""
            ):
                result[conv_id] = record
    return result


def resolve_conv(vault: Path, conv_id: str) -> Path | None:
    """Absolute path of the conversation's current archive JSON, or None."""
    record = load_manifest(vault).get(conv_id)
    if record is None:
        return None
    path = vault / str(record.get("json") or "")
    return path if path.exists() else None


def backfill_manifest(vault: Path, host: str) -> int:
    """Add manifest rows for this host's pre-existing archives. Returns rows added."""
    known = {
        conv_id
        for conv_id, record in load_manifest(vault).items()
        if str(record.get("host") or "") == host
    }
    archive_root = vault / "archive"
    if not archive_root.exists():
        return 0
    added = 0
    for json_path in sorted(archive_root.rglob("*.json")):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        conv_id = str(data.get("id") or "")
        conv_host = str(data.get("host") or "")
        if not conv_id or conv_host != host or conv_id in known:
            continue
        record_manifest(vault, host, conv_id, json_path.with_suffix(".md"), json_path)
        known.add(conv_id)
        added += 1
    return added
