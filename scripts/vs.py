#!/usr/bin/env python3
"""verifystack core CLI (stdlib only, Python 3.9+).

Usage: python3 .verifystack/scripts/vs.py <command> ...   (Windows: py -3 ...)

Exit codes: 0 PASS, 1 FAIL, 2 INCONCLUSIVE, 3 configuration error.
Every non-zero exit blocks. Usage errors and unknown commands exit 3.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from verifystack import patchid  # noqa: E402


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        sys.exit(patchid.EXIT_CONFIG)


def _add_scope(parser: argparse.ArgumentParser) -> None:
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--base", default=None, help="base ref (range scope; default resolution in design §3.2)")
    scope.add_argument("--staged", action="store_true", help="index vs HEAD (empty tree on an unborn branch)")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="vs", description="verifystack core: bind verdicts to the exact code state")
    sub = parser.add_subparsers(dest="command", metavar="<command>", parser_class=_Parser)
    sub.required = True

    p_id = sub.add_parser("patch-id", help="print patch-id, base, head, scope")
    _add_scope(p_id)
    p_id.add_argument("--json", action="store_true", help="print JSON")

    p_diff = sub.add_parser("diff", help="print the pinned diff the patch-id is computed from")
    _add_scope(p_diff)

    p_gate = sub.add_parser("gate", help="Layer 1 gate: --fast (staged, every commit) or --full (clean tree, writes layer1.json)")
    tier = p_gate.add_mutually_exclusive_group(required=True)
    tier.add_argument("--fast", dest="tier", action="store_const", const="fast")
    tier.add_argument("--full", dest="tier", action="store_const", const="full")
    _add_scope(p_gate)
    return parser


def _fail(exc: patchid.PatchIdError, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"status": exc.status, "error": exc.message, "hint": exc.hint}, indent=2))
    sys.stderr.write(f"vs: {exc.status}: {exc.message}\n")
    if exc.hint:
        sys.stderr.write(f"vs: hint: {exc.hint}\n")
    return exc.exit_code


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "gate":
        from verifystack import gates

        return gates.run_gate(Path.cwd(), args.tier, staged=args.staged, base=args.base)
    as_json = bool(getattr(args, "json", False))
    try:
        binding, diff = patchid.compute(Path.cwd(), staged=args.staged, base=args.base)
    except patchid.PatchIdError as exc:
        return _fail(exc, as_json)

    if args.command == "diff":
        sys.stdout.flush()
        sys.stdout.buffer.write(diff)
        sys.stdout.buffer.flush()
        return 0

    if as_json:
        print(json.dumps(binding.as_json(), indent=2))
    else:
        print(f"patch-id: {binding.patch_id}")
        print(f"scope: {binding.scope}")
        print(f"base: {binding.base_ref} {binding.base_sha or '(unborn)'}")
        print(f"head: {binding.head or 'index ' + binding.head_tree}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
