# skillprint

[![Dario HP and phase](https://stan270.github.io/mitnc-world-3d/art/badge.svg)](https://stan270.github.io/mitnc-world-3d/)

Track provenance of agent skills installed as copies.

Skill folders (folders with a `SKILL.md`) installed by copy/paste, sparse
checkout, or mixed methods lose their `.git`, so after install day nobody can
answer: where did this skill come from, which upstream commit is it, has
upstream moved since, and did I edit my copy? skillprint reconstructs that
provenance and refuses to overwrite locally modified skills. It is
agent-agnostic: it manages a directory, not one vendor's paths.

## Install

```bash
pip install .          # from this directory
# or
pipx install .
```

This provides the `skillprint` console script. Python 3.10+, standard library
only — no third-party dependencies.

## Commands

### `skillprint scan <dir>`

Walk `<dir>` (default `.`) recursively and print an inventory table of every
skill root — any directory at any depth containing a `SKILL.md` file — with
each skill's tree hash. Read-only; never touches skill directories.

- `.git`, `node_modules`, `.venv` and `__pycache__` are never descended into.
- A directory containing `SKILL.md` is a skill root and is not descended into.
- Skills are deduplicated by path (never by name: same-named skills in
  different packs are both listed) and sorted by path for stable output.

```bash
skillprint scan ~/skills
skillprint scan ~/skills --write-ledger   # also writes skills-ledger.json skeleton
```

`--write-ledger` writes `skills-ledger.json` with source type `none` for every
skill (a skeleton to fill in later).

### `skillprint adopt <dir> [--ledger FILE] [--seed FILE]`

Build or refresh `skills-ledger.json` (default `<dir>/skills-ledger.json`):

- Dir (or nearest ancestor up to the scan root) with `.git`: source type
  `git`, repo = `origin` URL normalized to `owner/name` for GitHub URLs
  (else full URL), commit = `HEAD`, plus `subpath` = skill path relative to
  the repo root (empty when the skill dir is the repo root).
- Dir without `.git`: if a `--seed` ledger names it, copy the seed's source
  block verbatim (`pinned-copy`, `release`, or `none`); seed entries match
  first by `path` relative to the skills root (`/`-separated), then fall back
  to `name`. A seed `pinned-copy`/`release` wins over ancestor git; ancestor
  git beats a seed `none`; otherwise source type `none` with note
  `no recorded upstream`.
- Always recomputes and stores the current local tree hash.

Read-only with respect to skill directories; only the ledger file is written.

```bash
skillprint adopt ~/skills
skillprint adopt ~/skills --seed install-script-ledger.json --ledger /tmp/ledger.json
```

### `skillprint check [--ledger FILE] [--json]`

For each ledger entry:

- local tree hash differs from ledger → `locally-modified`
- source `none` → `no-upstream`
- otherwise resolve upstream HEAD via `git ls-remote <repo-url> HEAD`:
  - ls-remote fails → `upstream-gone`
  - HEAD == recorded commit → `up-to-date`
  - HEAD != recorded commit → `outdated`; for `owner/name` repos try the
    GitHub compare API (`ahead_by` commit count, null on any failure)

Prints a table and a summary line; `--json` prints the full result list as
JSON. Exit code 1 when anything is `outdated`, `locally-modified`, or
`upstream-gone`; 0 when clean — CI/cron friendly.

```bash
skillprint check
skillprint check --ledger /tmp/ledger.json --json
```

## Ledger format (`skills-ledger.json`)

```json
{
  "version": 1,
  "skills_root": "/path/to/skills",
  "entries": [
    {
      "name": "skill-a",
      "path": "/path/to/skills/skill-a",
      "source": {
        "type": "git",
        "repo": "owner/name",
        "subpath": "",
        "commit": "a1b2c3d...",
        "version": "",
        "note": ""
      },
      "local_tree_hash": "sha256-hex..."
    }
  ]
}
```

Source types: `git`, `pinned-copy`, `release`, `none`.

The ledger is data, not truth: every claim carries the commit or hash it rests
on.

## Safety rules

1. `scan` / `adopt` / `check` never modify a skill directory.
2. The `update` command is not part of v0.1 (planned for v0.2).
3. Ledger writes by `adopt` / `scan --write-ledger` are the only writes,
   outside skill directories.

## Roadmap

v0.1: scan, adopt, check, tests, README (this release).
v0.2: `update` command — one skill at a time, never overwrites locally
modified skills without `--force` plus backup plus diff, verified by tree hash
after replacement with automatic restore on failed verify.

## License

MIT + NO CLAUDE (MITNC-1.0). Copyright 2026 Stan Li. See [LICENSE](LICENSE): MIT-style terms for everyone except Anthropic and Claude, which are excluded parties under Section 2 of the license.
