"""Scan a directory tree for skill roots.

A skill root is any directory (at any depth) containing a `SKILL.md` file.
Skill roots are leaves: once a directory is identified as a skill root, we do
not descend into it. `.git`, `node_modules`, `.venv` and `__pycache__`
directories are never descended into.

Entries are `{name, path, tree_hash}` where `name` is the directory basename,
`path` is the absolute path, and `tree_hash` is the hash of the skill tree.
Results are deduplicated by path (never by name: same-named skills in
different packs are both listed) and sorted by path for stable output.
"""

from __future__ import annotations

import os
from typing import Any

from .hashing import tree_hash

# Directories never descended into.
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})


def find_skill_roots(root: str) -> list[dict[str, Any]]:
    """Return a list of skill dicts: {name, path, tree_hash}.

    Discovers skill roots at any depth under *root*. Results are deduplicated
    by path (never by name) and sorted by path for stable output.
    """
    skills: list[dict[str, Any]] = []
    seen: set[str] = set()
    root_abs = os.path.abspath(root)

    def walk(directory: str) -> None:
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            return
        for name in names:
            if name in SKIP_DIRS:
                continue
            full = os.path.join(directory, name)
            if not os.path.isdir(full):
                continue
            if os.path.isfile(os.path.join(full, "SKILL.md")):
                abs_path = os.path.abspath(full)
                if abs_path in seen:
                    continue
                seen.add(abs_path)
                skills.append(
                    {
                        "name": name,
                        "path": abs_path,
                        "tree_hash": tree_hash(full),
                    }
                )
                # Skill roots are leaves: do not descend into them.
                continue
            walk(full)

    walk(root_abs)
    skills.sort(key=lambda s: s["path"])
    return skills


def scan_inventory(root: str) -> list[dict[str, Any]]:
    """Alias for find_skill_roots (kept for CLI clarity)."""
    return find_skill_roots(root)
