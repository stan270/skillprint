"""Check skill entries against their upstream sources."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

from .hashing import tree_hash
from .ledger import load_ledger

_GITHUB_COMPARE_TIMEOUT = 10


def _resolve_repo_url(repo: str) -> str:
    """Resolve a ledger `repo` field to a git remote URL for ls-remote.

    - `owner/name` -> https://github.com/<owner/name>.git
    - local paths (/..., ./..., ../...) and file:// URLs -> used as-is.
    """
    if repo.startswith(("http://", "https://", "git@", "file://", "/", "./", "../")):
        return repo
    if "/" in repo:
        return f"https://github.com/{repo}.git"
    return repo


def _ls_remote_head(repo_url: str) -> str | None:
    """Run `git ls-remote <url>` and find the default branch HEAD SHA.
    Tries HEAD, then refs/heads/main, then refs/heads/master, then first ref.
    """
    try:
        out = subprocess.run(
            ["git", "ls-remote", repo_url],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        # Parse all refs.
        refs = {}
        for line in out.stdout.strip().split("\n"):
            parts = line.split("\t")
            if len(parts) != 2:
                continue
            sha, ref = parts
            refs[ref] = sha
        # Priority: HEAD symlink -> main -> master -> first branch.
        if "HEAD" in refs:
            # HEAD might be a symref like "ref: refs/heads/main"
            head_val = refs["HEAD"]
            if head_val.startswith("ref: "):
                target = head_val[5:].strip()
                if target in refs:
                    return refs[target]
            else:
                return head_val
        for branch in ("refs/heads/main", "refs/heads/master"):
            if branch in refs:
                return refs[branch]
        # Fallback: first refs/heads/*
        for ref, sha in refs.items():
            if ref.startswith("refs/heads/"):
                return sha
        # Last resort: first ref
        if refs:
            return next(iter(refs.values()))
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return None


def _github_ahead_by(owner_name: str, recorded: str, head: str) -> int | None:
    """Query GitHub compare API for ahead_by; None on any failure."""
    url = (
        f"https://api.github.com/repos/{owner_name}/compare/{recorded}...{head}"
    )
    try:
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "skillprint"},
        )
        with urllib.request.urlopen(req, timeout=_GITHUB_COMPARE_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("ahead_by")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, json.JSONDecodeError, ValueError):
        return None


def _is_owner_name(repo: str) -> bool:
    if repo.startswith(("http://", "https://", "git@", "file://", "/", "./", "../")):
        return False
    return "/" in repo


def check(ledger_path: str, json_out: bool = False) -> tuple[int, list[dict[str, Any]]]:
    """Check all ledger entries. Returns (exit_code, results)."""
    ledger = load_ledger(ledger_path)
    results: list[dict[str, Any]] = []

    for entry in ledger.get("entries", []):
        name = entry.get("name", "")
        path = entry.get("path", "")
        source = entry.get("source", {}) or {}
        source_type = source.get("type", "none")
        recorded_commit = source.get("commit", "")

        result: dict[str, Any] = {
            "name": name,
            "path": path,
            "status": "",
            "detail": "",
        }

        # Recompute local tree hash; differs from ledger -> locally-modified.
        local_hash = ""
        if path and os.path.isdir(path):
            local_hash = tree_hash(path)
        ledger_hash = entry.get("local_tree_hash", "")
        if local_hash and local_hash != ledger_hash:
            result["status"] = "locally-modified"
            result["detail"] = "local tree hash differs from ledger"
            results.append(result)
            continue

        # source none -> no-upstream.
        if source_type == "none":
            result["status"] = "no-upstream"
            result["detail"] = "no recorded upstream"
            results.append(result)
            continue

        repo = source.get("repo", "")
        if not repo:
            result["status"] = "no-upstream"
            result["detail"] = "no recorded upstream"
            results.append(result)
            continue

        # Resolve upstream HEAD with git ls-remote.
        repo_url = _resolve_repo_url(repo)
        head = _ls_remote_head(repo_url)
        if head is None:
            result["status"] = "upstream-gone"
            result["detail"] = "git ls-remote failed"
            results.append(result)
            continue

        if head == recorded_commit:
            result["status"] = "up-to-date"
            result["detail"] = f"HEAD {head[:7]} matches recorded commit"
            results.append(result)
            continue

        # HEAD != recorded commit -> outdated, try compare API.
        ahead_by: int | None = None
        if _is_owner_name(repo):
            ahead_by = _github_ahead_by(repo, recorded_commit, head)

        detail = f"recorded {recorded_commit[:7]} -> HEAD {head[:7]}"
        if ahead_by is not None:
            detail += f", {ahead_by} new"
        else:
            detail += ", new commits unknown"

        result["status"] = "outdated"
        result["detail"] = detail
        result["head"] = head
        result["ahead_by"] = ahead_by
        results.append(result)

    exit_code = 1 if any(
        r["status"] in ("outdated", "locally-modified", "upstream-gone")
        for r in results
    ) else 0

    if json_out:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        _print_table(results)
        _print_summary(results, exit_code)

    return exit_code, results


def _print_table(results: list[dict[str, Any]]) -> None:
    if not results:
        print("(no skills)")
        return
    name_w = max(len(r["name"]) for r in results)
    print(f"{'NAME':<{name_w}}  STATUS              DETAIL")
    print(f"{'-' * name_w}  {'-' * 17}  {'-' * 40}")
    for r in results:
        print(f"{r['name']:<{name_w}}  {r['status']:<17}  {r['detail']}")


def _print_summary(results: list[dict[str, Any]], exit_code: int) -> None:
    from collections import Counter

    counts = Counter(r["status"] for r in results)
    parts = []
    for status in ("up-to-date", "outdated", "locally-modified", "upstream-gone", "no-upstream"):
        if counts.get(status):
            parts.append(f"{counts[status]} {status}")
    summary = ", ".join(parts) if parts else "nothing to report"
    print(f"\n{len(results)} skill(s): {summary}")
    if exit_code != 0:
        print("Exit code: 1 (outdated, locally-modified, or upstream-gone skill(s) present)")
