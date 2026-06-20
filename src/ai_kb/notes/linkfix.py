"""Wikilink and frontmatter link maintenance.

When notes are split, merged, or moved, every reference to the old note must be
repointed — both ``[[wikilinks]]`` in the body and link-bearing frontmatter
fields. Obsidian does not reliably update frontmatter links on rename, so the
executor must do it itself (requirements §11.2 / R9).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import frontmatter

# Frontmatter fields that hold wikilinks (scalars or lists of them).
LINK_FIELDS = ("parent", "related", "conflicts-with", "source-sessions", "project")


def _retarget(value: str, mapping: dict[str, str]) -> str:
    """Rewrite any ``[[old]]`` occurrences inside a single string."""
    for old, new in mapping.items():
        value = value.replace(f"[[{old}]]", f"[[{new}]]")
    return value


def _retarget_field(value: Any, mapping: dict[str, str]) -> tuple[Any, bool]:
    if isinstance(value, str):
        new = _retarget(value, mapping)
        return new, new != value
    if isinstance(value, list):
        changed = False
        out: list[Any] = []
        for item in value:
            if isinstance(item, str):
                new = _retarget(item, mapping)
                changed = changed or new != item
                out.append(new)
            else:
                out.append(item)
        return out, changed
    return value, False


def replace_links(root: Path, mapping: dict[str, str]) -> int:
    """Repoint links from old slug -> new slug across all notes under ``root``.

    ``mapping`` keys/values are bare slugs (no brackets). Returns the number of
    files changed. Rewrites both body wikilinks and frontmatter link fields.
    """
    if not mapping:
        return 0
    changed = 0
    for path in root.rglob("*.md"):
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
        file_changed = False

        new_body = _retarget(post.content, mapping)
        if new_body != post.content:
            post.content = new_body
            file_changed = True

        for field in LINK_FIELDS:
            if field not in post.metadata:
                continue
            new_value, field_changed = _retarget_field(post.metadata[field], mapping)
            if field_changed:
                post.metadata[field] = new_value
                file_changed = True

        if file_changed:
            path.write_text(frontmatter.dumps(post), encoding="utf-8")
            changed += 1
    return changed
