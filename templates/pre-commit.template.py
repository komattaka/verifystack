#!/usr/bin/env python3
"""
Generic Pre-Commit Gate Template (stdlib only).

Reads staged Git Index blobs (`git show :<path>`) so partial staging (`git add -p`)
is checked accurately, blocks secret token leaks and `--no-verify` bypass markers,
and runs fast commands from `.verifystack/gates.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "private key block"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b"), "API/cloud secret token"),
]


def get_staged_files(repo_root: Path) -> list[str]:
    res = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def _read_staged_or_file(repo_root: Path, rel: str, prefer_index: bool) -> str | None:
    if prefer_index and (repo_root / ".git").exists():
        res = subprocess.run(
            ["git", "show", f":{rel}"],
            cwd=repo_root,
            capture_output=True,
            text=False,
            check=False,
        )
        if res.returncode == 0:
            try:
                return res.stdout.decode("utf-8")
            except UnicodeDecodeError:
                return None
    path = repo_root / rel
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def scan_staged_secrets(
    repo_root: Path,
    staged_files: list[str],
    prefer_index: bool = True,
) -> list[str]:
    findings: list[str] = []
    for rel in staged_files:
        text = _read_staged_or_file(repo_root, rel, prefer_index=prefer_index)
        if text is None:
            continue
        for pattern, label in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(f"{rel}: detected potential {label}")
    return findings


def load_fast_commands(repo_root: Path) -> list[list[str]]:
    cfg_path = repo_root / ".verifystack" / "gates.json"
    if cfg_path.is_file():
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        cmds = data.get("pre_commit_commands", [])
        return [c for c in cmds if isinstance(c, list) and c]
    return []


def scan_staged_bypass_markers(repo_root: Path, staged_files: list[str], prefer_index: bool = True) -> list[str]:
    """Detect added `--no-verify` bypass markers in staged code/config files."""
    code_exts = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".sh", ".bash", ".ps1", ".yml", ".yaml"}
    hits: list[str] = []
    if prefer_index and (repo_root / ".git").exists():
        diff = subprocess.run(
            ["git", "diff", "--cached", "-U0"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        cur = ""
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                cur = line[6:].strip()
            elif line.startswith("+") and not line.startswith("+++ "):
                if cur and Path(cur).suffix.lower() in code_exts and "--no-verify" in line:
                    hits.append(f"{cur}: prohibited '--no-verify' bypass marker")
    else:
        for rel in staged_files:
            if Path(rel).suffix.lower() not in code_exts:
                continue
            txt = _read_staged_or_file(repo_root, rel, prefer_index=False)
            if txt and "--no-verify" in txt:
                hits.append(f"{rel}: prohibited '--no-verify' bypass marker")
    return hits


def run_pre_commit(repo_root: Path, scan_files: list[str] | None = None) -> tuple[bool, list[str]]:
    messages: list[str] = []
    prefer_index = scan_files is None
    files = scan_files if scan_files is not None else get_staged_files(repo_root)
    secret_hits = scan_staged_secrets(repo_root, files, prefer_index=prefer_index)
    if secret_hits:
        messages.extend(f"[FAIL] Secret scan: {hit}" for hit in secret_hits)
        return False, messages
    messages.append(f"[PASS] Secret scan clean across {len(files)} file(s)")

    bypass_hits = scan_staged_bypass_markers(repo_root, files, prefer_index=prefer_index)
    if bypass_hits:
        messages.extend(f"[FAIL] Bypass scan: {hit}" for hit in bypass_hits)
        return False, messages

    for cmd in load_fast_commands(repo_root):
        res = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            messages.append(f"[FAIL] Command failed ({' '.join(cmd)}): {res.stderr.strip() or res.stdout.strip()}")
            return False, messages
        messages.append(f"[PASS] {' '.join(cmd)}")

    return True, messages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="verifystack Pre-Commit Gate")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)

    ok, messages = run_pre_commit(args.repo_root.resolve())
    for line in messages:
        print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
