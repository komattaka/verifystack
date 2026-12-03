#!/usr/bin/env python3
"""
Self-integrity validator for verifystack (stdlib only).

Verifies:
1. AGENTS.md exists and stays within the <= 90 line router budget.
2. All relative Markdown links resolve to existing files inside the kit.
3. All profiles/*.yaml define the 4 abstract capability roles.
4. playbooks/, skills/, principles/ never hardcode concrete commercial model IDs.
5. principles/*.md and skills/*/SKILL.md contain required YAML frontmatter keys.
6. All Python scripts and templates pass py_compile.
7. schemas/*.json parse and use only the keywords jsonschema_lite supports.
"""

from __future__ import annotations

import argparse
import py_compile
import re
import sys
from pathlib import Path

MAX_ROUTER_LINES = 90
REQUIRED_ROLES = ("reasoning", "execution", "fast_scan", "verifier")
REQUIRED_REPLAY_KEYS = ("mode", "isolation", "recommended_command", "fallback")
FORBIDDEN_MODEL_PATTERN = re.compile(
    r"\b(?:gemini-\d|gemini-pro|gemini-flash|claude-(?:opus|sonnet|haiku|\d)|(?:opus|sonnet|haiku)-\d|gpt-\d|gpt-4o|o1-(?:mini|preview)|o3-(?:mini|pro)|o4-mini)\b",
    re.IGNORECASE,
)
MD_LINK_PATTERN = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
CODE_FENCE_PATTERN = re.compile(r"```.*?```", re.DOTALL)


def extract_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip()] = val.strip().strip('"').strip("'")
    return {}


def check_router_budget(kit_root: Path) -> list[str]:
    agents_md = kit_root / "AGENTS.md"
    if not agents_md.is_file():
        return ["AGENTS.md is missing"]
    line_count = len(agents_md.read_text(encoding="utf-8").splitlines())
    if line_count > MAX_ROUTER_LINES:
        return [f"AGENTS.md exceeds router budget: {line_count} lines > {MAX_ROUTER_LINES}"]
    return []


def check_markdown_links(kit_root: Path) -> list[str]:
    errors: list[str] = []
    for md_file in sorted(kit_root.rglob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        cleaned = CODE_FENCE_PATTERN.sub("", raw)
        for match in MD_LINK_PATTERN.finditer(cleaned):
            target = match.group(1).strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (md_file.parent / path_part).resolve()
            if not resolved.exists():
                errors.append(
                    f"Broken link in {md_file.relative_to(kit_root)}: '{target}' -> {resolved}"
                )
    return errors


def check_profiles(kit_root: Path) -> list[str]:
    profiles_dir = kit_root / "profiles"
    if not profiles_dir.is_dir():
        return ["profiles/ directory is missing"]
    yaml_files = sorted(profiles_dir.glob("*.yaml"))
    if not yaml_files:
        return ["No profile *.yaml files found in profiles/"]
    errors: list[str] = []
    for pf in yaml_files:
        text = pf.read_text(encoding="utf-8")
        for role in REQUIRED_ROLES:
            if not re.search(rf"^\s+{re.escape(role)}:", text, re.MULTILINE):
                errors.append(f"Profile {pf.relative_to(kit_root)} missing required role '{role}:'")
        replay_match = re.search(r"^replay_execution:[ \t]*(?:\n(?:[ \t]+[^\n]*|[ \t]*))*", text, re.MULTILINE)
        if not replay_match:
            errors.append(f"Profile {pf.relative_to(kit_root)} missing required section 'replay_execution:'")
            continue
        replay_block = replay_match.group(0)
        for key in REQUIRED_REPLAY_KEYS:
            if not re.search(rf"^[ \t]+{re.escape(key)}:", replay_block, re.MULTILINE):
                errors.append(
                    f"Profile {pf.relative_to(kit_root)} missing required replay_execution key '{key}:'"
                )
    return errors


def check_no_hardcoded_models(kit_root: Path) -> list[str]:
    errors: list[str] = []
    for folder in ("playbooks", "skills", "principles"):
        base = kit_root / folder
        if not base.is_dir():
            errors.append(f"{folder}/ directory is missing")
            continue
        for md_file in sorted(base.rglob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            hit = FORBIDDEN_MODEL_PATTERN.search(text)
            if hit:
                errors.append(
                    f"Concrete model identifier '{hit.group(0)}' leaked in {md_file.relative_to(kit_root)}; use abstract roles only"
                )
    return errors


def check_frontmatter_schemas(kit_root: Path) -> list[str]:
    errors: list[str] = []
    principles_dir = kit_root / "principles"
    for p_file in sorted(principles_dir.glob("*.md")):
        fm = extract_frontmatter(p_file.read_text(encoding="utf-8"))
        for key in ("id", "trigger", "enforcement"):
            if not fm.get(key):
                errors.append(f"{p_file.relative_to(kit_root)} missing frontmatter key '{key}'")
        if fm.get("enforcement") and fm["enforcement"] not in ("soft", "hard"):
            errors.append(
                f"{p_file.relative_to(kit_root)} invalid enforcement '{fm['enforcement']}' (expected soft|hard)"
            )

    skills_dir = kit_root / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    if not skill_files:
        errors.append("No skills/*/SKILL.md files found")
    for s_file in skill_files:
        fm = extract_frontmatter(s_file.read_text(encoding="utf-8"))
        for key in ("name", "description"):
            if not fm.get(key):
                errors.append(f"{s_file.relative_to(kit_root)} missing frontmatter key '{key}'")
    return errors


def check_python_compile(kit_root: Path) -> list[str]:
    errors: list[str] = []
    for folder in ("templates", "scripts", "tests"):
        base = kit_root / folder
        if not base.is_dir():
            continue
        for py_file in sorted(base.rglob("*.py")):
            try:
                py_compile.compile(str(py_file), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append(f"py_compile failed for {py_file.relative_to(kit_root)}: {exc}")
    return errors


REQUIRED_SCHEMAS = ("findings.schema.json", "verdict.schema.json")


def check_schemas(kit_root: Path) -> list[str]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verifystack import jsonschema_lite

    errors: list[str] = []
    schemas_dir = kit_root / "schemas"
    for name in REQUIRED_SCHEMAS:
        if not (schemas_dir / name).is_file():
            errors.append(f"schemas/{name} is missing")
    for schema_file in sorted(schemas_dir.glob("*.json")) if schemas_dir.is_dir() else []:
        try:
            jsonschema_lite.load_schema(schema_file)
        except jsonschema_lite.SchemaError as exc:
            errors.append(f"{schema_file.relative_to(kit_root)}: {exc}")
    return errors


def validate_kit(kit_root: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    errors.extend(check_router_budget(kit_root))
    errors.extend(check_markdown_links(kit_root))
    errors.extend(check_profiles(kit_root))
    errors.extend(check_no_hardcoded_models(kit_root))
    errors.extend(check_frontmatter_schemas(kit_root))
    errors.extend(check_python_compile(kit_root))
    errors.extend(check_schemas(kit_root))
    return len(errors) == 0, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate verifystack integrity")
    parser.add_argument(
        "--kit-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to verifystack root directory",
    )
    args = parser.parse_args(argv)

    root = args.kit_root.resolve()
    ok, errors = validate_kit(root)
    if ok:
        print(f"[PASS] verifystack integrity verified cleanly at {root}")
        return 0
    print(f"[FAIL] verifystack validation found {len(errors)} error(s):")
    for err in errors:
        print(f"  - {err}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
