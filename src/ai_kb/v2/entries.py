"""Entry/verdict storage and the deterministic fold.

Entries and verdicts are the only committed truth (one file each, host-ulid
names). The domain dossier and the adjudication queue are *derived views*
computed here — never written back to the vault (KTD1). The fold follows the
plan's state machine: append-by-default, contradictions pend for the user,
verdicts settle them, manual `status:` overrides win (R23).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import frontmatter

from ai_kb.models import (
    EntryFrontmatter,
    EntryRelation,
    VerdictDecision,
    VerdictFrontmatter,
)
from ai_kb.v2 import layout

STATUS_ACTIVE = "active"
STATUS_DISPUTED = "disputed"
STATUS_SUPERSEDED = "superseded"

KIND_HEADINGS = [
    ("decision", "已下结论"),
    ("fact", "事实与数据"),
    ("howto", "方法"),
    ("pitfall", "坑与教训"),
    ("preference", "偏好"),
    ("snippet", "片段"),
]


@dataclass(frozen=True)
class Entry:
    front: EntryFrontmatter
    body: str
    path: Path


@dataclass(frozen=True)
class Verdict:
    front: VerdictFrontmatter
    path: Path


@dataclass(frozen=True)
class Conflict:
    challenger: str
    targets: tuple[str, ...]


@dataclass
class Fold:
    status: dict[str, str] = field(default_factory=dict)
    queue: list[Conflict] = field(default_factory=list)
    invalidated: list[Conflict] = field(default_factory=list)

    def disputed_ids(self) -> set[str]:
        return {eid for eid, status in self.status.items() if status == STATUS_DISPUTED}


def load_entries(vault: Path) -> tuple[list[Entry], list[str]]:
    entries: list[Entry] = []
    errors: list[str] = []
    root = layout.v2_dir(vault) / "entries"
    if not root.exists():
        return entries, errors
    for path in sorted(root.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue  # .rebuilt-* archives of superseded generations
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            front = EntryFrontmatter.model_validate(dict(post.metadata))
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        entries.append(Entry(front=front, body=post.content.strip(), path=path))
    return entries, errors


def load_verdicts(vault: Path) -> tuple[list[Verdict], list[str]]:
    verdicts: list[Verdict] = []
    errors: list[str] = []
    root = layout.verdicts_dir(vault)
    if not root.exists():
        return verdicts, errors
    for path in sorted(root.glob("*.md")):
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            front = VerdictFrontmatter.model_validate(dict(post.metadata))
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        verdicts.append(Verdict(front=front, path=path))
    return verdicts, errors


def write_entry(
    vault: Path,
    host: str,
    domain: str,
    kind: str,
    title: str,
    body: str,
    cites: list[str],
    relation: str = "new",
    targets: list[str] | None = None,
    hashes: list[str] | None = None,
) -> Path:
    name = layout.record_filename(host)
    entry_id = name.removesuffix(".md")
    front = EntryFrontmatter.model_validate(
        {
            "id": entry_id,
            "host": host,
            "domain": layout.validate_domain(domain),
            "kind": kind,
            "relation": relation,
            "targets": targets or [],
            "cites": cites,
            "hashes": hashes or [],
            "created": datetime.now(UTC).isoformat(),
            "title": title.strip(),
        }
    )
    path = layout.entries_dir(vault, domain) / name
    layout.atomic_write(path, _dump(front.model_dump(mode="json", exclude_none=True), body))
    return path


def write_verdict(
    vault: Path,
    host: str,
    decision: str,
    keep: list[str] | None = None,
    supersede: list[str] | None = None,
    note: str = "",
) -> Path:
    name = layout.record_filename(host)
    front = VerdictFrontmatter.model_validate(
        {
            "id": name.removesuffix(".md"),
            "host": host,
            "decision": decision,
            "keep": keep or [],
            "supersede": supersede or [],
            "created": datetime.now(UTC).isoformat(),
            "note": note,
        }
    )
    path = layout.verdicts_dir(vault) / name
    layout.atomic_write(path, _dump(front.model_dump(mode="json"), note))
    return path


def _dump(metadata: dict[str, object], body: str) -> str:
    post = frontmatter.Post(body)
    post.metadata.update(metadata)
    return frontmatter.dumps(post) + "\n"


def record_intent(
    state_dir: Path,
    decision: str,
    keep: list[str],
    supersede: list[str],
    note: str = "",
) -> Path:
    """Queue a verdict while the pipeline holds the run lock (KTD6)."""
    import json

    path = state_dir / "verdict-intents" / f"{layout.new_ulid()}.json"
    layout.atomic_write(
        path,
        json.dumps(
            {"decision": decision, "keep": keep, "supersede": supersede, "note": note},
            ensure_ascii=False,
        ),
    )
    return path


def apply_intents(vault: Path, state_dir: Path, host: str) -> int:
    """Apply queued verdict intents. Called at pipeline start / when lock-free."""
    import json

    from ai_kb.sync.git_sync import commit_paths

    intents_dir = state_dir / "verdict-intents"
    if not intents_dir.exists():
        return 0
    applied = 0
    for path in sorted(intents_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            path.unlink(missing_ok=True)
            continue
        verdict_path = write_verdict(
            vault,
            host,
            decision=str(data.get("decision") or "keep"),
            keep=[str(x) for x in data.get("keep") or []],
            supersede=[str(x) for x in data.get("supersede") or []],
            note=str(data.get("note") or ""),
        )
        commit_paths(vault, [verdict_path], f"v2: verdict {verdict_path.stem} (queued intent)")
        path.unlink(missing_ok=True)
        applied += 1
    return applied


def fold(entries: list[Entry], verdicts: list[Verdict]) -> Fold:
    result = Fold()
    known = {entry.front.id for entry in entries}
    for entry in entries:
        result.status[entry.front.id] = STATUS_ACTIVE

    conflicts: list[Conflict] = []
    for entry in sorted(entries, key=lambda e: e.front.id):
        if entry.front.relation not in (EntryRelation.contradicts, EntryRelation.supersedes):
            continue
        targets = tuple(t for t in entry.front.targets if t)
        existing = tuple(t for t in targets if t in known)
        conflict = Conflict(challenger=entry.front.id, targets=targets)
        if not existing:
            # Target vanished (rebuild, manual delete): dispute is void.
            result.invalidated.append(conflict)
            continue
        result.status[entry.front.id] = STATUS_DISPUTED
        for target in existing:
            result.status[target] = STATUS_DISPUTED
        conflicts.append(Conflict(challenger=entry.front.id, targets=existing))

    settled: set[str] = set()
    for verdict in sorted(verdicts, key=lambda v: v.front.id):
        for entry_id in verdict.front.keep:
            if entry_id in result.status:
                result.status[entry_id] = STATUS_ACTIVE
                settled.add(entry_id)
        for entry_id in verdict.front.supersede:
            if entry_id in result.status:
                result.status[entry_id] = STATUS_SUPERSEDED
                settled.add(entry_id)
        if verdict.front.decision is VerdictDecision.dismiss:
            settled.update(verdict.front.keep)
            settled.update(verdict.front.supersede)

    result.queue = [
        c
        for c in conflicts
        if c.challenger not in settled and not any(t in settled for t in c.targets)
    ]

    # Manual frontmatter status is a first-class override (R23).
    for entry in entries:
        if entry.front.status in (STATUS_ACTIVE, STATUS_DISPUTED, STATUS_SUPERSEDED):
            result.status[entry.front.id] = str(entry.front.status)
    return result


def dossier_view(entries: list[Entry], folded: Fold, domain: str) -> str:
    """Render the derived dossier page for one domain. Read-time only, never committed."""
    scoped = [e for e in entries if e.front.domain == domain]
    lines = [f"# {domain}", ""]
    for kind, heading in KIND_HEADINGS:
        active = [
            e
            for e in scoped
            if e.front.kind.value == kind and folded.status.get(e.front.id) == STATUS_ACTIVE
        ]
        if not active:
            continue
        lines.extend([f"## {heading}", ""])
        for entry in sorted(active, key=lambda e: e.front.created, reverse=True):
            cites = ", ".join(entry.front.cites)
            lines.append(f"- {entry.front.title}(出处: {cites};条目: {entry.front.id})")
        lines.append("")
    disputed = [e for e in scoped if folded.status.get(e.front.id) == STATUS_DISPUTED]
    if disputed:
        lines.extend(["## 有争议(待裁决)", ""])
        for entry in sorted(disputed, key=lambda e: e.front.created):
            lines.append(f"- {entry.front.title}(条目: {entry.front.id})")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
