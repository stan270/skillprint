"""Adopt skills into the ledger.

Builds/refreshes `skills-ledger.json` entries from a directory of skills.
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

from .hashing import tree_hash
from .ledger import default_ledger_path, find_entry, load_ledger, save_ledger, upsert_entry


def _git_origin(repo_dir: str) -> str | None:
    """Return the `remote origin` URL for a git repo, or None."""
    try:
        out = subprocess.run(
            ["git", "-C", repo_dir, "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except FileNotFoundError:
        pass
    return None


def _git_head(repo_dir: str) -> str | None:
    """Return the HEAD commit SHA for a git repo, or None."""
    try:
        out = subprocess.run(
            ["git", "-C", repo_dir, "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except FileNotFoundError:
        pass
    return None


def _ancestor_git_repo(skill_dir: str, root_abs: str) -> tuple[str, str] | None:
    """Walk from *skill_dir* up to (and including) *root_abs*.

    Return (repo_dir, subpath) for the first ancestor containing `.git`, where
    *subpath* is the skill dir relative to *repo_dir* using `/` (empty string
    when the skill dir is the repo root). Return None when no ancestor in
    range contains `.git`.
    """
    skill_abs = os.path.abspath(skill_dir)
    root_abs = os.path.abspath(root_abs)
    cur = skill_abs
    while True:
        if os.path.isdir(os.path.join(cur, ".git")):
            subpath = os.path.relpath(skill_abs, cur).replace(os.sep, "/")
            if subpath == ".":
                subpath = ""
            return cur, subpath
        if cur == root_abs:
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _normalize_github(url: str | None) -> str | None:
    """Normalize a github.com URL to `owner/name`, else return None."""
    if not url:
        return None
    s = url.strip()
    if s.endswith(".git"):
        s = s[:-4]
    for prefix in ("https://github.com/", "http://github.com/", "git@github.com:"):
        if s.startswith(prefix):
            rest = s[len(prefix):]
            rest = rest.rstrip("/")
            parts = rest.split("/")
            if len(parts) >= 2:
                return f"{parts[0]}/{parts[1]}"
    return None


def _load_seed(path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _seed_source(seed: dict[str, Any] | None, name: str, rel_path: str) -> dict[str, Any] | None:
    """Return the source block for a seed entry matching *skill*.

    Seed entries match first by `path` relative to the skills root
    (normalized, `/`-separated), then fall back to matching by `name`.
    Returns the source block dict, or None when nothing matches.
    """
    if not seed:
        return None
    entries = seed.get("entries", [])
    for entry in entries:
        sp = entry.get("path")
        if isinstance(sp, str) and sp.replace(os.sep, "/") == rel_path:
            src = entry.get("source")
            if isinstance(src, dict):
                return src
    for entry in entries:
        if entry.get("name") == name:
            src = entry.get("source")
            if isinstance(src, dict):
                return src
    return None


def adopt(root: str, ledger_path: str | None = None, seed_path: str | None = None) -> dict[str, Any]:
    """Build or refresh the ledger for all skill roots under *root*."""
    ledger_path = ledger_path or default_ledger_path(root)
    seed = _load_seed(seed_path)
    skills = __import__("skillprint.scan", fromlist=["find_skill_roots"]).find_skill_roots(root)
    root_abs = os.path.abspath(root)

    entries: list[dict[str, Any]] = []
    for skill in skills:
        name = skill["name"]
        skill_dir = skill["path"]
        local_hash = tree_hash(skill_dir)
        rel_path = os.path.relpath(skill_dir, root_abs).replace(os.sep, "/")

        entry: dict[str, Any] = {
            "name": name,
            "path": skill_dir,
            "local_tree_hash": local_hash,
        }

        # Seed match: by relative path first, then by name.
        seed_src = _seed_source(seed, name, rel_path)

        # Ancestor repo: walk from the skill dir up to (and including) the
        # scan root; the first ancestor with .git is the skill's repo.
        ancestor = _ancestor_git_repo(skill_dir, root_abs)
        ancestor_source: dict[str, Any] | None = None
        if ancestor is not None:
            repo_dir, subpath = ancestor
            origin = _git_origin(repo_dir)
            head = _git_head(repo_dir)
            ancestor_source = {
                "type": "git",
                "repo": _normalize_github(origin) or origin,
                "subpath": subpath,
                "commit": head,
                "version": "",
                "note": "",
            }

        # Precedence: seed pinned-copy/release beats ancestor-git;
        # ancestor-git beats seed `none`; neither falls back to `none`.
        none_source = {
            "type": "none",
            "repo": "",
            "subpath": "",
            "commit": "",
            "version": "",
            "note": "no recorded upstream",
        }
        if seed_src is not None and seed_src.get("type") in ("pinned-copy", "release"):
            source = dict(seed_src)  # verbatim, including any subpath
        elif ancestor_source is not None:
            source = ancestor_source
        elif seed_src is not None:
            source = dict(seed_src)
        else:
            source = none_source
        entry["source"] = source
        entries.append(entry)

    # Preserve skills_root from existing ledger if present.
    existing = load_ledger(ledger_path) if os.path.exists(ledger_path) else {}
    skills_root = existing.get("skills_root", root)

    ledger = {
        "version": 1,
        "skills_root": skills_root,
        "entries": entries,
    }
    save_ledger(ledger_path, ledger)
    return ledger
