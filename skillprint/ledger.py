"""Ledger load/save for skills-ledger.json."""

from __future__ import annotations

import json
import os
from typing import Any


LEDGER_VERSION = 1


def default_ledger_path(root: str) -> str:
    return os.path.join(root, "skills-ledger.json")


def load_ledger(path: str) -> dict[str, Any]:
    """Load a ledger from *path*. Returns an empty ledger skeleton if missing."""
    if not os.path.exists(path):
        return {
            "version": LEDGER_VERSION,
            "skills_root": "",
            "entries": [],
        }
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "version" not in data:
        data["version"] = LEDGER_VERSION
    if "skills_root" not in data:
        data["skills_root"] = ""
    if "entries" not in data:
        data["entries"] = []
    return data


def save_ledger(path: str, data: dict[str, Any]) -> None:
    """Write *data* to *path* as JSON."""
    data["version"] = LEDGER_VERSION
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def find_entry(ledger: dict[str, Any], name: str) -> dict[str, Any] | None:
    for entry in ledger.get("entries", []):
        if entry.get("name") == name:
            return entry
    return None


def upsert_entry(ledger: dict[str, Any], entry: dict[str, Any]) -> None:
    for i, existing in enumerate(ledger.get("entries", [])):
        if existing.get("name") == entry.get("name"):
            ledger["entries"][i] = entry
            return
    ledger.setdefault("entries", []).append(entry)
