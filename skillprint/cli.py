"""Command-line interface for skillprint."""

from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

from . import adopt, check, scan


def _cmd_scan(args: argparse.Namespace) -> int:
    skills = scan.find_skill_roots(args.root)
    if not skills:
        print("No skills found.")
        return 0
    name_w = max(len(s["name"]) for s in skills)
    print(f"{'NAME':<{name_w}}  PATH                                      TREE_HASH")
    print(f"{'-' * name_w}  {'-' * 40}  {'-' * 64}")
    for s in skills:
        print(f"{s['name']:<{name_w}}  {s['path']:<40}  {s['tree_hash']}")
    print(f"\n{len(skills)} skill(s) found under {args.root}")

    if args.write_ledger:
        from .ledger import save_ledger

        entries = [
            {
                "name": s["name"],
                "path": s["path"],
                "source": {
                    "type": "none",
                    "repo": "",
                    "subpath": "",
                    "commit": "",
                    "version": "",
                    "note": "no recorded upstream",
                },
                "local_tree_hash": s["tree_hash"],
            }
            for s in skills
        ]
        ledger = {
            "version": 1,
            "skills_root": args.root,
            "entries": entries,
        }
        save_ledger(args.ledger, ledger)
        print(f"Ledger skeleton written to {args.ledger}")
    return 0


def _cmd_adopt(args: argparse.Namespace) -> int:
    ledger = adopt.adopt(args.root, args.ledger, args.seed)
    print(f"Ledger written to {args.ledger} with {len(ledger.get('entries', []))} skill(s).")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    exit_code, _ = check.check(args.ledger, json_out=args.json)
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skillprint",
        description="Track provenance of agent skills installed as copies.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Common flags helper.
    def common_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=".", help="Skills root directory (default: .)")
        p.add_argument(
            "--ledger",
            default=None,
            help="Ledger file path (default: <root>/skills-ledger.json)",
        )

    p_scan = sub.add_parser("scan", help="Scan a directory for skill roots and print an inventory table.")
    common_flags(p_scan)
    p_scan.add_argument("--write-ledger", action="store_true", help="Also write a ledger skeleton (source type none).")
    p_scan.set_defaults(func=_cmd_scan)

    p_adopt = sub.add_parser("adopt", help="Build/refresh the ledger for all skill roots.")
    common_flags(p_adopt)
    p_adopt.add_argument("--seed", default=None, help="Seed ledger JSON to copy source blocks from.")
    p_adopt.set_defaults(func=_cmd_adopt)

    p_check = sub.add_parser("check", help="Check ledger entries against their upstreams.")
    common_flags(p_check)
    p_check.add_argument("--json", action="store_true", help="Print full result list as JSON.")
    p_check.set_defaults(func=_cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func: Callable[[argparse.Namespace], int] = args.func
    return func(args)


if __name__ == "__main__":
    sys.exit(main())
