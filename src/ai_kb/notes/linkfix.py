"""Wikilink and frontmatter link maintenance."""

from __future__ import annotations

from pathlib import Path


def replace_wikilinks(root: Path, replacements: dict[str, str]) -> int:
    changed = 0
    for path in root.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        new_text = text
        for old, new in replacements.items():
            new_text = new_text.replace(f"[[{old}]]", f"[[{new}]]")
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed += 1
    return changed
