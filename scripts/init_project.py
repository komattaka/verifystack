#!/usr/bin/env python3
"""
Harness-agnostic project initializer for verifystack (Python stdlib only).

Installs the generic `.verifystack/` layer non-destructively, auto-detects the
target repository's tech stack, candidate Layer 1 verification commands, shared
hub files, and existing governance files, and writes `.verifystack/onboarding-brief.md`
containing a tailored copy-paste prompt usable in any AI coding agent (Antigravity,
Claude Code, Codex, Grok Build, etc.) without locking into any vendor CLI.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

KIT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = KIT_ROOT / "templates"
if str(TEMPLATES_DIR) not in sys.path:
    sys.path.insert(0, str(TEMPLATES_DIR))

from install_into_repo import HOOKS_HINT, install_into_repo, resolve_profile  # noqa: E402

SKIP_DIRS = {
    ".git",
    ".verifystack",
    "node_modules",
    ".next",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
}

HUB_FILE_CANDIDATES = (
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "tsconfig.json",
    "go.mod",
    "Cargo.toml",
    "prisma/schema.prisma",
    "openapi.yaml",
    "openapi.yml",
    "openapi.json",
    "frontend/package.json",
    "frontend/tsconfig.json",
)

IGNORED_DEFAULT_NPM_TEST = 'echo "Error: no test specified" && exit 1'


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _has_test_files(root: Path, pattern: str) -> bool:
    for match in root.rglob(pattern):
        if not any(part in SKIP_DIRS for part in match.parts):
            return True
    return False


_PYTEST_IMPORT_RE = re.compile(r"^\s*(?:import pytest\b|from pytest\b)", re.MULTILINE)
_TOP_LEVEL_TEST_FN_RE = re.compile(r"^(?:async\s+)?def test_\w*\(", re.MULTILINE)
_TESTCASE_SUBCLASS_RE = re.compile(r"^class\s+\w+\([^)]*TestCase[^)]*\)", re.MULTILINE)


def _detect_pytest(target_repo: Path, manifest_text: str) -> bool:
    """True when the repository shows pytest signals; otherwise callers fall back to unittest."""
    if "pytest" in manifest_text:  # pyproject (incl. [tool.pytest*], dependency groups), requirements*.txt, setup.py
        return True
    if (target_repo / "pytest.ini").is_file():
        return True
    for rel in ("conftest.py", "tests/conftest.py", "test/conftest.py"):
        if (target_repo / rel).is_file():
            return True
    for rel, sections in (("tox.ini", ("[pytest]",)), ("setup.cfg", ("[tool:pytest]", "[pytest]"))):
        text = _read_text_safe(target_repo / rel).lower()
        if any(sec in text for sec in sections):
            return True
    for pattern in ("test_*.py", "*_test.py"):
        for match in target_repo.rglob(pattern):
            if any(part in SKIP_DIRS for part in match.relative_to(target_repo).parts):
                continue
            text = _read_text_safe(match)
            if _PYTEST_IMPORT_RE.search(text):
                return True
            if _TOP_LEVEL_TEST_FN_RE.search(text) and not _TESTCASE_SUBCLASS_RE.search(text):
                return True
    return False


def _detect_python(target_repo: Path, notes: list[str]) -> tuple[bool, list[list[str]], str]:
    py_manifests = [
        p
        for p in (
            target_repo / "pyproject.toml",
            target_repo / "requirements.txt",
            target_repo / "requirements-dev.txt",
            target_repo / "setup.py",
        )
        if p.is_file()
    ]
    req_files = sorted(p for p in target_repo.glob("requirements*.txt") if p.is_file())
    manifest_paths = list(dict.fromkeys([*py_manifests, *req_files]))
    has_py = bool(py_manifests) or _has_test_files(target_repo, "test_*.py")
    if not has_py:
        return False, [], ""

    combined = "\n".join(_read_text_safe(p).lower() for p in manifest_paths)
    cmds: list[list[str]] = []
    # Portable token: quality_gate.py remaps a leading `python`/`python3` to the
    # interpreter running the gate (sys.executable), so gates.json works on any OS.
    if _detect_pytest(target_repo, combined):
        cmds.append(["python", "-m", "pytest", "-q"])
        if importlib.util.find_spec("pytest") is None:
            notes.append(
                "pytest was chosen but the interpreter running init cannot import it; install the project's "
                "test dependencies into the interpreter that runs the gate (`python3 .verifystack/quality_gate.py`; Windows: `py -3 ...`)."
            )
    elif _has_test_files(target_repo, "test_*.py"):
        if (target_repo / "tests").is_dir() and _has_test_files(target_repo / "tests", "test_*.py"):
            cmds.append(["python", "-m", "unittest", "discover", "-s", "tests", "-v"])
        elif (target_repo / "test").is_dir() and _has_test_files(target_repo / "test", "test_*.py"):
            cmds.append(["python", "-m", "unittest", "discover", "-s", "test", "-v"])
        else:
            cmds.append(["python", "-m", "unittest", "discover", "-v"])

    if "ruff" in combined:
        cmds.append(["ruff", "check", "."])
    if "mypy" in combined:
        cmds.append(["mypy", "."])
    if not cmds:
        notes.append("Python files/manifests detected; confirm exact pytest or unittest command with user.")
    return True, cmds, combined


def _detect_node_package(pkg_path: Path, prefix_dir: str | None, notes: list[str]) -> tuple[list[list[str]], str]:
    raw = _read_text_safe(pkg_path)
    if not raw.strip():
        return [], ""
    try:
        pkg = json.loads(raw)
    except json.JSONDecodeError:
        notes.append(f"Skipped malformed JSON in {pkg_path.name}; inspect manually.")
        return [], raw.lower()

    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    cmds: list[list[str]] = []

    def wrap(cmd: list[str]) -> list[str]:
        if not prefix_dir:
            return cmd
        if cmd[0] == "npm":
            return ["npm", "--prefix", prefix_dir, *cmd[1:]]
        return cmd

    test_script = str(scripts.get("test", "")).strip()
    if test_script and test_script != IGNORED_DEFAULT_NPM_TEST:
        cmds.append(wrap(["npm", "test"]))

    for script_name in ("typecheck", "lint", "build"):
        val = str(scripts.get(script_name, "")).strip()
        if not val:
            continue
        if script_name == "lint" and "next lint" in val:
            has_eslint = any(
                (pkg_path.parent / name).exists()
                for name in (".eslintrc", ".eslintrc.json", ".eslintrc.js", "eslint.config.js", "eslint.config.mjs")
            )
            if not has_eslint:
                notes.append(
                    f"Ignored `npm run lint` in {pkg_path.name} (`next lint` without ESLint config can prompt interactively)."
                )
                continue
        cmds.append(wrap(["npm", "run", script_name]))

    if (pkg_path.parent / "tsconfig.json").is_file() and "typecheck" not in scripts:
        tsconfig_cmd = ["npx", "tsc", "--noEmit"] if not prefix_dir else ["npx", "--prefix", prefix_dir, "tsc", "--noEmit"]
        cmds.append(tsconfig_cmd)

    return cmds, raw.lower()


VALID_TIERS = ("full", "light")


def _collect_top_level_dirs(target_repo: Path) -> list[str]:
    dirs: list[str] = []
    for entry in sorted(target_repo.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_dir() and not entry.name.startswith(".") and entry.name not in SKIP_DIRS:
            dirs.append(entry.name)
    return dirs[:12]


def _extract_readme_signals(target_repo: Path) -> tuple[str, list[str], str]:
    readme_path = next(
        (p for name in ("README.md", "readme.md", "README.txt") if (p := target_repo / name).is_file()),
        None,
    )
    if not readme_path:
        return "", [], ""

    raw_lines = _read_text_safe(readme_path)[:4000].splitlines()
    headings: list[str] = []
    prose_parts: list[str] = []
    title = ""
    in_code_block = False

    for line in raw_lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not stripped or stripped.startswith(("<!--", "---", "===")):
            continue
        if stripped.startswith("#"):
            if prose_parts:
                break
            heading_text = stripped.lstrip("#").strip()
            if heading_text:
                if not title and stripped.startswith("# "):
                    title = heading_text
                if len(headings) < 6:
                    headings.append(heading_text)
            continue
        if stripped.startswith(("[![", "![")) or re.fullmatch(r"<[^>]+>", stripped):
            continue
        prose_parts.append(stripped)
        if len(" ".join(prose_parts)) >= 260:
            break

    if not title and headings:
        title = headings[0]
    excerpt = " ".join(prose_parts)
    if len(excerpt) > 260:
        excerpt = excerpt[:257].rstrip() + "..."
    return title, headings, excerpt


def _extract_profile_replay_execution(kit_root: Path, profile: str) -> dict[str, str]:
    profile_path = kit_root / "profiles" / f"{profile}.yaml"
    if not profile_path.is_file():
        return {}
    lines = _read_text_safe(profile_path).splitlines()
    in_block = False
    replay: dict[str, str] = {}
    for line in lines:
        if re.match(r"^replay_execution:\s*$", line):
            in_block = True
            continue
        if in_block:
            if line and not line[0].isspace():
                break
            m = re.match(r"^\s+([A-Za-z0-9_]+):\s*(.+?)\s*$", line)
            if m:
                key, val = m.group(1), m.group(2)
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                    quote = val[0]
                    val = val[1:-1]
                    if quote == '"':
                        val = val.replace('\\"', '"')
                replay[key] = val
    return replay


def detect_git_remote(target_repo: Path) -> bool | None:
    """True when the repository has a git remote, False when it has none, None when unknown."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        top = subprocess.run(
            ["git", "-C", str(target_repo), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, env=env, check=False,
        )
        if top.returncode != 0 or not top.stdout.strip() or not os.path.samefile(top.stdout.strip(), target_repo):
            return None  # not the root of a git repository
        proc = subprocess.run(
            ["git", "-C", str(target_repo), "remote"], capture_output=True, text=True, env=env, check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return bool(proc.stdout.strip())


def starter_gates(detected: dict[str, Any]) -> dict[str, Any]:
    """Starter `.verifystack/gates.json`. A repo with no remote has no base ref to diff
    against, so verdicts bind to the staged scope at commit time (never a guessed base)."""
    gates: dict[str, Any] = {"quality_gate_commands": detected["candidate_commands"]}
    if detected.get("git_remote") is False:
        gates["verdict"] = {"enforce_at": "commit"}
    return gates


NO_REMOTE_NOTE = (
    "No git remote: there is no base ref, so the starter gates.json sets verdict.enforce_at to "
    "\"commit\": vs commands then default to the staged scope (stage the change and verify it "
    "before committing). After adding a remote, switch back to "
    "\"push\" or set verdict.base."
)


def detect_repository_profile(target_repo: Path) -> dict[str, Any]:
    """Inspect a repository read-only to gather factual stacks, structure, hub files, and Layer 1 checks."""
    target_repo = target_repo.resolve()
    if not target_repo.is_dir():
        raise FileNotFoundError(f"Target repository does not exist: {target_repo}")

    stacks: list[str] = []
    candidate_commands: list[list[str]] = []
    notes: list[str] = []

    has_py, py_cmds, _ = _detect_python(target_repo, notes)
    if has_py:
        stacks.append("Python")
        candidate_commands.extend(py_cmds)

    for rel_pkg, prefix in (("package.json", None), ("frontend/package.json", "frontend")):
        pkg_path = target_repo / rel_pkg
        if pkg_path.is_file():
            node_label = "TypeScript / Node.js" if (pkg_path.parent / "tsconfig.json").is_file() else "Node.js / JavaScript"
            if node_label not in stacks:
                stacks.append(node_label)
            node_cmds, _ = _detect_node_package(pkg_path, prefix, notes)
            candidate_commands.extend(node_cmds)

    if (target_repo / "go.mod").is_file():
        stacks.append("Go")
        candidate_commands.append(["go", "test", "./..."])

    if (target_repo / "Cargo.toml").is_file():
        stacks.append("Rust")
        candidate_commands.append(["cargo", "test"])

    if (target_repo / "pom.xml").is_file():
        stacks.append("Java (Maven)")
        candidate_commands.append(["mvn", "test"])
    elif (target_repo / "build.gradle").is_file() or (target_repo / "build.gradle.kts").is_file():
        stacks.append("Java / Kotlin (Gradle)")
        candidate_commands.append(["./gradlew", "test"])

    ci_dir = target_repo / ".github" / "workflows"
    ci_workflows = sorted(p.relative_to(target_repo).as_posix() for p in ci_dir.glob("*.y*ml")) if ci_dir.is_dir() else []

    hub_files = [rel for rel in HUB_FILE_CANDIDATES if (target_repo / rel).exists()]
    hub_files.extend(ci_workflows)

    existing_governance = [
        rel
        for rel in (
            "AGENTS.md",
            "CLAUDE.md",
            ".cursorrules",
            "docs/decisions/decision-ledger.md",
            ".verifystack/gates.json",
        )
        if (target_repo / rel).exists()
    ]

    git_remote = detect_git_remote(target_repo)
    if git_remote is False:
        notes.append(NO_REMOTE_NOTE)

    top_level_dirs = _collect_top_level_dirs(target_repo)
    readme_title, readme_headings, readme_excerpt = _extract_readme_signals(target_repo)

    return {
        "repo_name": target_repo.name,
        "stacks": stacks or ["Unknown / Polyglot (inspect manually)"],
        "top_level_dirs": top_level_dirs,
        "readme_title": readme_title,
        "readme_headings": readme_headings,
        "readme_excerpt": readme_excerpt,
        "candidate_commands": candidate_commands,
        "hub_files": hub_files,
        "ci_workflows": ci_workflows,
        "existing_governance": existing_governance,
        "notes": notes,
        "git_remote": git_remote,
    }


def render_onboarding_brief(
    target_repo: Path,
    profile: str,
    detected: dict[str, Any],
    install_plan: dict[str, list[str]],
    tier: str = "full",
    replay_execution: dict[str, str] | None = None,
) -> str:
    """Render `.verifystack/onboarding-brief.md` with factual pre-scan signals and AI-driven onboarding."""
    cmds_md = (
        "\n".join(f"- `{' '.join(cmd)}`" for cmd in detected["candidate_commands"])
        or "- *(None auto-detected — confirm exact test/build commands during interview)*"
    )
    dirs_md = ", ".join(f"`{d}/`" for d in detected.get("top_level_dirs", [])) or "*(None at root)*"
    headings_md = ", ".join(f"`{h}`" for h in detected.get("readme_headings", [])) or "*(None)*"
    readme_title = detected.get("readme_title") or "*(No README title detected)*"
    readme_excerpt = detected.get("readme_excerpt") or "*(No README summary detected — inspect source modules directly)*"
    hubs_md = "\n".join(f"- `{h}`" for h in detected["hub_files"]) or "- *(None auto-detected)*"
    gov_md = "\n".join(f"- `{g}`" for g in detected["existing_governance"]) or "- *(None yet — create `AGENTS.md` and seed `D-001`)*"
    notes_md = "\n".join(f"- {n}" for n in detected["notes"]) if detected["notes"] else "- None"
    gates_json_preview = json.dumps(starter_gates(detected), indent=2)

    replay = replay_execution or {}
    replay_mode = replay.get("mode", "tool_agnostic_worktree_loop")
    replay_isolation = replay.get("isolation", "Separate git worktree + fresh context per trial")
    replay_cmd = replay.get("recommended_command", "See replay_execution in .verifystack/profile.yaml")
    replay_fallback = replay.get("fallback", "Open fresh agent sessions per pinned worktree and log in .verifystack/eval-benchmark.md")

    if tier == "light":
        section_2_md = f"""## 2. Adoption Tier: `light` (Quick-Start Escape Hatch)
- **Active Now**: Thin root `AGENTS.md` (`<= 90` lines), `D-001` hard invariants in `docs/decisions/decision-ledger.md`, and deterministic Layer 1 checks in `.verifystack/gates.json`.
- **Deferred Until Needed**: Mandatory independent-verifier runs and `trace-eval` Mode B (`N = 10–15` trials).
- **Selected Harness Replay Hint (when ready to graduate, from `{profile}` profile)**:
  - Isolation: {replay_isolation}
  - Command pattern (`{replay_mode}`): `{replay_cmd}`
  - Fallback: {replay_fallback}
- **AI Action During Onboarding**: Inspect this repo factually, propose candidate `D-001` invariants + starter Layer 1 checks, and initialize `.verifystack/eval-benchmark.md` from `.verifystack/templates/eval-benchmark.template.md` with `Status: Deferred (Light Tier)` and clear graduation triggers."""
        prompt_tail = (
            "Confirm Light Mode (or switch to Full Mode if requested), propose top domain failure modes and `D-001` invariants "
            "from this codebase, then configure root `AGENTS.md` (<= 90 lines), `docs/decisions/decision-ledger.md`, "
            "`.verifystack/gates.json`, and a Deferred `.verifystack/eval-benchmark.md` without overwriting my existing work, "
            "and verify with `python3 .verifystack/quality_gate.py --repo-root .` (Windows: `py -3 .verifystack/quality_gate.py --repo-root .`)."
        )
    else:
        section_2_md = f"""## 2. AI-Proposed Offline Replay Benchmark (`trace-eval` Mode B, N = 10–15 Trials)
- **Why AI-Proposed**: Product risks vary across domains (legal tech, fintech, HR tech, physical AI, security, web, ML/DSP, etc.). Do NOT force a fixed industry checklist — inspect the factual signals above plus core source modules, then **proactively propose 2–3 mechanically scorable `N = 10–15` scenarios** tailored to this repository's highest-cost failure modes.
- **Selected Harness Execution (`{profile}` via `.verifystack/profile.yaml`)**:
  - Mode: `{replay_mode}`
  - Isolation: {replay_isolation}
  - Command pattern: `{replay_cmd}`
  - Fallback: {replay_fallback}
- **Output Artifact**: Save the user-approved benchmark plan to `.verifystack/eval-benchmark.md` using `.verifystack/templates/eval-benchmark.template.md` (agent-visible tasks only; scoring commands and thresholds go to a grader directory OUTSIDE the repository, passed as `--grader-dir`)."""
        prompt_tail = (
            "Interview me briefly (3–5 questions, starting with a Light vs Full tier choice and your AI-drafted domain failure modes "
            "+ `N = 10–15` replay scenarios), then tailor root `AGENTS.md` (<= 90 lines), `docs/decisions/decision-ledger.md`, "
            "`.verifystack/gates.json`, and `.verifystack/eval-benchmark.md` without overwriting my existing work, "
            "and verify everything with `python3 .verifystack/quality_gate.py --repo-root .` (Windows: `py -3 .verifystack/quality_gate.py --repo-root .`)."
        )

    return f"""# verifystack Onboarding Brief (`{detected["repo_name"]}`)

> Auto-generated by `scripts/init_project.py` (harness-agnostic; works cleanly with your chosen AI coding agent without locking into any vendor CLI).

## 1. Pre-Scanned Repository Snapshot (Observed Facts)
- **Target Path**: `{target_repo.as_posix()}`
- **Adoption Tier**: `{tier}` (`full` | `light`)
- **Selected Harness Profile**: `{profile}` (mapped in `.verifystack/profile.yaml`)
- **Detected Stack(s)**: {", ".join(detected["stacks"])}
- **Top-Level Directories**: {dirs_md}
- **README Title**: {readme_title}
- **README Headings**: {headings_md}
- **README Summary**: {readme_excerpt}
- **Preserved Existing Assets**: {", ".join(f"`{p}`" for p in install_plan["preserved"]) or "None"}

### Candidate Layer 1 Verification Commands
{cmds_md}

### Candidate Shared Hub Contracts
{hubs_md}

### Existing Governance Files Found
{gov_md}

### Scanner Notes
{notes_md}

{section_2_md}

## 3. Proposed Starter `.verifystack/gates.json`
```json
{gates_json_preview}
```

## 4. Next Step — Copy-Paste into Your AI Coding Agent
Open your preferred AI coding agent in `{target_repo.name}` and send:

```text
Read `.verifystack/onboarding-brief.md` and follow `.verifystack/templates/onboarding-prompt.md` step by step.
{prompt_tail}
```
"""


def init_project(
    kit_root: Path,
    target_repo: Path,
    profile: str = "generic",
    skills_dir: str | None = None,
    write_gates: bool = False,
    dry_run: bool = False,
    tier: str = "full",
    skip_starter_gate: bool = False,
) -> dict[str, Any]:
    """Install `.verifystack/`, inspect target repository, and write `.verifystack/onboarding-brief.md`."""
    if tier not in VALID_TIERS:
        raise ValueError(f"Unsupported tier '{tier}'. Expected one of: {', '.join(VALID_TIERS)}")

    target_repo = target_repo.resolve()
    detected = detect_repository_profile(target_repo)
    install_plan = install_into_repo(
        kit_root=kit_root,
        target_repo=target_repo,
        profile=profile,
        skills_dir=skills_dir,
        dry_run=dry_run,
        skip_starter_gate=skip_starter_gate,
    )
    replay_execution = _extract_profile_replay_execution(kit_root.resolve(), resolve_profile(profile))
    brief_text = render_onboarding_brief(
        target_repo,
        profile,
        detected,
        install_plan,
        tier=tier,
        replay_execution=replay_execution,
    )

    vs_dir = target_repo / ".verifystack"
    brief_path = vs_dir / "onboarding-brief.md"
    gates_path = vs_dir / "gates.json"
    written_files: list[str] = []

    if not dry_run:
        vs_dir.mkdir(parents=True, exist_ok=True)
        brief_path.write_text(brief_text, encoding="utf-8")
        written_files.append(brief_path.relative_to(target_repo).as_posix())
        if write_gates:
            if gates_path.exists():
                install_plan["preserved"].append(gates_path.relative_to(target_repo).as_posix())
            else:
                gates_payload = json.dumps(starter_gates(detected), indent=2) + "\n"
                gates_path.write_text(gates_payload, encoding="utf-8")
                written_files.append(gates_path.relative_to(target_repo).as_posix())

    return {
        "install_plan": install_plan,
        "detected": detected,
        "tier": tier,
        "replay_execution": replay_execution,
        "written_files": written_files,
        "brief_markdown": brief_text,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Initialize verifystack in any repository with harness-agnostic stack detection"
    )
    parser.add_argument("--target", type=Path, required=True, help="Target repository directory")
    parser.add_argument(
        "--profile",
        default="generic",
        help="Harness profile (generic, antigravity, claude-code, codex, grok-build; alias: cursor)",
    )
    parser.add_argument(
        "--tier",
        choices=VALID_TIERS,
        default="full",
        help="Onboarding tier: 'full' (Dual-Layer + N=10-15 eval plan) or 'light' (quick-start escape hatch)",
    )
    parser.add_argument(
        "--skills-dir",
        default=None,
        help="Optional agent skill discovery directory relative to target (e.g. .agents/skills or .claude/skills)",
    )
    parser.add_argument(
        "--write-gates",
        action="store_true",
        help="Write starter .verifystack/gates.json from detected test/lint commands if not present",
    )
    parser.add_argument(
        "--skip-starter-gate",
        action="store_true",
        help="Skip creating starter .verifystack/quality_gate.py",
    )
    parser.add_argument("--dry-run", action="store_true", help="Inspect and print plan without writing files")
    args = parser.parse_args(argv)

    result = init_project(
        kit_root=KIT_ROOT,
        target_repo=args.target.resolve(),
        profile=args.profile,
        skills_dir=args.skills_dir,
        write_gates=args.write_gates,
        dry_run=args.dry_run,
        tier=args.tier,
        skip_starter_gate=args.skip_starter_gate,
    )
    mode = "DRY-RUN" if args.dry_run else "INITIALIZED"
    det = result["detected"]
    print(f"[verifystack:{mode}] profile={args.profile} tier={args.tier} target={args.target.resolve()}")
    print(f"  Detected stacks:     {', '.join(det['stacks'])}")
    print(f"  Top-level dirs:      {det['top_level_dirs']}")
    print(f"  README title:        {det['readme_title'] or '(none)'}")
    print(f"  Candidate commands:  {det['candidate_commands']}")
    print(f"  Preserved existing:  {result['install_plan']['preserved']}")
    if det.get("git_remote") is False:
        print(f"  Note: {NO_REMOTE_NOTE}")
    if args.dry_run:
        print("  Next (dry-run): run without --dry-run, then inspect .verifystack/onboarding-brief.md")
    else:
        print(f"  Generated files:     {result['written_files']}")
        print("  Next: paste the prompt from .verifystack/onboarding-brief.md into your AI coding agent.")
        print(HOOKS_HINT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
