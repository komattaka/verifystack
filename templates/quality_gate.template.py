#!/usr/bin/env python3
"""
Deterministic Quality Gate Template (stdlib only).

Scores repository protocol hygiene and test/gate integrity on a normalized 0-100 scale
paired with Hard Gates (score >= threshold AND all hard checks pass).
Projects can supply custom suite checks via `.verifystack/gates.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CODE_CHECK_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".sh", ".bash", ".ps1", ".yml", ".yaml", ".go", ".rs", ".java",
}
SELF_EXEMPT_FILENAMES = {
    "quality_gate.py",
    "quality_gate.template.py",
    "pre-commit.py",
    "pre-commit.template.py",
}

WEAKENING_ADDED_PATTERNS = [
    (re.compile(r"^\+.*@(?:unittest\.)?skip(?:If|Unless)?\b"), "added test skip decorator"),
    (re.compile(r"^\+.*\b(?:xit|xdescribe|xtest|it\.skip|test\.skip|describe\.skip)\b"), "added JS/TS skipped test"),
    (re.compile(r"^\+.*--no-verify\b"), "added hook bypass (--no-verify)"),
    (re.compile(r"^\+.*\|\|\s*true\b"), "added shell '|| true' error suppression"),
]


@dataclass
class CheckResult:
    name: str
    score: float
    max_score: float
    hard: bool
    passed: bool
    detail: str


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _should_inspect_diff_path(rel_path: str) -> bool:
    p = Path(rel_path)
    if p.name in SELF_EXEMPT_FILENAMES:
        return False
    return p.suffix.lower() in CODE_CHECK_EXTENSIONS


def detect_test_weakening_in_diff(diff_text: str) -> list[str]:
    """Detect added code/hook/CI lines that weaken tests or bypass verification hooks."""
    violations: list[str] = []
    current_file = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            continue
        if line.startswith("+++ ") or not line.startswith("+"):
            continue
        if current_file and not _should_inspect_diff_path(current_file):
            continue
        for pattern, label in WEAKENING_ADDED_PATTERNS:
            if pattern.search(line):
                violations.append(f"{current_file or '<diff>'}: {label}")
    return violations


def collect_working_diff(repo_root: Path, base_ref: str | None = None) -> str:
    """Collect staged, unstaged, and optional commit-range git diff text."""
    if not (repo_root / ".git").exists():
        return ""
    parts: list[str] = []
    if base_ref:
        committed = _run_git(repo_root, "diff", f"{base_ref}..HEAD", "-U0")
        if committed.returncode == 0 and committed.stdout:
            parts.append(committed.stdout)
    staged = _run_git(repo_root, "diff", "--cached", "-U0").stdout
    unstaged = _run_git(repo_root, "diff", "-U0").stdout
    if staged:
        parts.append(staged)
    if unstaged:
        parts.append(unstaged)
    return "\n".join(parts).strip()


def check_decision_ledger(repo_root: Path) -> CheckResult:
    candidates = [
        repo_root / "docs" / "decisions" / "decision-ledger.md",
        repo_root / "decision-ledger.md",
    ]
    found = next((p for p in candidates if p.is_file()), None)
    if not found:
        return CheckResult(
            name="decision_ledger_present",
            score=0.0,
            max_score=20.0,
            hard=True,
            passed=False,
            detail="Missing docs/decisions/decision-ledger.md",
        )
    text = found.read_text(encoding="utf-8")
    has_entry = bool(re.search(r"^#{2,4}\s+D-\d+\b", text, re.MULTILINE))
    return CheckResult(
        name="decision_ledger_present",
        score=20.0 if has_entry else 10.0,
        max_score=20.0,
        hard=True,
        passed=has_entry,
        detail=f"Verified {found.relative_to(repo_root).as_posix()} (entries={'present' if has_entry else 'none'})",
    )


def check_test_integrity(repo_root: Path, base_ref: str | None = None) -> CheckResult:
    diff_text = collect_working_diff(repo_root, base_ref=base_ref)
    violations = detect_test_weakening_in_diff(diff_text)
    if violations:
        return CheckResult(
            name="no_test_weakening",
            score=0.0,
            max_score=20.0,
            hard=True,
            passed=False,
            detail="; ".join(violations[:5]),
        )
    return CheckResult(
        name="no_test_weakening",
        score=20.0,
        max_score=20.0,
        hard=True,
        passed=True,
        detail="Zero test-weakening or hook-bypass patterns in diff",
    )


def _resolve_command(cmd: list[str]) -> list[str]:
    """Resolve python/shim executables cleanly across Windows, macOS, and Linux."""
    exe = cmd[0]
    if exe in ("python", "python3") and sys.executable:
        return [sys.executable, *cmd[1:]]
    which_exe = shutil.which(exe)
    if which_exe:
        return [which_exe, *cmd[1:]]
    return list(cmd)


def check_configured_commands(repo_root: Path, static_only: bool) -> list[CheckResult]:
    cfg_path = repo_root / ".verifystack" / "gates.json"
    if static_only or not cfg_path.is_file():
        return []
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    results: list[CheckResult] = []
    for idx, cmd in enumerate(data.get("quality_gate_commands", [])):
        if not isinstance(cmd, list) or not cmd:
            continue
        resolved_cmd = _resolve_command([str(part) for part in cmd])
        try:
            proc = subprocess.run(resolved_cmd, cwd=repo_root, capture_output=True, text=True, check=False)
        except OSError as exc:
            results.append(
                CheckResult(
                    name=f"gate_cmd_{idx + 1}",
                    score=0.0,
                    max_score=20.0,
                    hard=True,
                    passed=False,
                    detail=f"{' '.join(cmd)} -> executable error: {exc}",
                )
            )
            continue
        results.append(
            CheckResult(
                name=f"gate_cmd_{idx + 1}",
                score=20.0 if proc.returncode == 0 else 0.0,
                max_score=20.0,
                hard=True,
                passed=proc.returncode == 0,
                detail=f"{' '.join(cmd)} -> exit {proc.returncode}",
            )
        )
    return results


def evaluate_gate(
    repo_root: Path,
    static_only: bool = False,
    threshold: float = 85.0,
    base_ref: str | None = None,
) -> tuple[bool, float, list[CheckResult]]:
    checks = [
        check_decision_ledger(repo_root),
        check_test_integrity(repo_root, base_ref=base_ref),
    ]
    checks.extend(check_configured_commands(repo_root, static_only=static_only))
    total_raw = sum(c.score for c in checks)
    max_raw = sum(c.max_score for c in checks) or 1.0
    normalized = round((total_raw / max_raw) * 100.0, 1)
    hard_pass = all(c.passed for c in checks if c.hard)
    overall_pass = hard_pass and normalized >= threshold
    return overall_pass, normalized, checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="verifystack Deterministic Quality Gate")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--static-only", action="store_true")
    parser.add_argument("--threshold", type=float, default=85.0)
    parser.add_argument("--base-ref", default=None, help="Optional git base ref (e.g. origin/main) for committed diffs")
    args = parser.parse_args(argv)

    ok, score, checks = evaluate_gate(
        args.repo_root.resolve(),
        static_only=args.static_only,
        threshold=args.threshold,
        base_ref=args.base_ref,
    )
    print(f"# Quality Gate Scorecard (mode={'static' if args.static_only else 'full'})")
    print(f"- Normalized Score: {score:.1f} / 100.0 (Threshold: {args.threshold:.1f})")
    print(f"- Hard Gates: {'PASS' if ok else 'FAIL'}")
    for c in checks:
        tag = "PASS" if c.passed else "FAIL"
        print(f"  - [{tag} | {'HARD' if c.hard else 'SOFT'}] {c.name} ({c.score:.1f}/{c.max_score:.1f}): {c.detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
