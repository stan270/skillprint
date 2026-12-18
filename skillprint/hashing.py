"""Tree hashing for skill directories.

Computes a SHA-256 over the sorted list of (relative_path, file_sha256)
pairs for every file under a skill directory, excluding `.git`.
"""

from __future__ import annotations

import hashlib
import os


def _sha256_file(path: str) -> str:
    """Return the hex SHA-256 of a file's contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hash(path: str) -> str:
    """Return SHA-256 hex digest over the file tree at *path*.

    For each file (sorted walk order, relative paths using `/`), update the
    hash with `f"{relpath}\\0{file_sha256_hex}\\n"` encoded as UTF-8.
    The `.git` directory is excluded entirely.
    """
    h = hashlib.sha256()
    entries: list[tuple[str, str]] = []
    for root, _dirs, files in os.walk(path):
        # Skip .git directories at any depth.
        parts = os.path.relpath(root, path).split(os.sep)
        if parts == ["."]:
            rel_root = ""
        else:
            rel_root = os.path.relpath(root, path)
        if ".git" in parts:
            continue
        for fname in files:
            full = os.path.join(root, fname)
            if rel_root:
                relpath = rel_root.replace(os.sep, "/") + "/" + fname
            else:
                relpath = fname
            entries.append((relpath, _sha256_file(full)))
    entries.sort(key=lambda e: e[0])
    for relpath, digest in entries:
        h.update(f"{relpath}\0{digest}\n".encode("utf-8"))
    return h.hexdigest()
