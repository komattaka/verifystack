"""Harness profiles read by the core (design v0.5 §3.5, S6).

A profile (``profiles/<name>.yaml`` in the kit, ``.verifystack/profile.yaml`` once installed)
is the only place where concrete models and efforts live. The core reads two things from
it: the ordered ``tiers`` table (light < standard < high -> model, effort) and
``roles.verifier.cross_family``. It parses with ``miniyaml`` and validates strictly: a
profile it cannot understand is a configuration error (exit 3), never a default.

Precedence for the verifier launch tiers: the profile ``tiers`` are authoritative. A legacy
``gates.json verdict.runner.tiers`` is used only when no profile is installed, and a tier
defined by both with different values is a configuration error (no silent winner).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import miniyaml

PROFILE_RELPATH = Path(".verifystack") / "profile.yaml"
TIERS = ("light", "standard", "high")  # ordered low -> high; names fixed by the kit
ROLES = ("reasoning", "execution", "researcher", "verifier")
VERIFIER_TIER = "required"  # computed per diff (R4), never a fixed tier
ORCHESTRATION = "native"  # D8: the tool's own decomposition is used as it is


class ProfileError(Exception):
    """The profile is missing a required part, unparseable or inconsistent."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


@dataclass
class Profile:
    harness: str
    tiers: Dict[str, Dict[str, str]] = field(default_factory=dict)
    cross_family: bool = False
    path: Optional[Path] = None
    data: Dict[str, Any] = field(default_factory=dict)


def validate(data: Any) -> List[str]:
    """Every structural problem of a parsed profile (empty list: valid)."""
    if not isinstance(data, dict):
        return ["the profile must be a mapping"]
    errors: List[str] = []
    harness = data.get("harness")
    if not isinstance(harness, str) or not harness.strip():
        errors.append("harness must be a non-empty string")
    if data.get("orchestration") != ORCHESTRATION:
        errors.append(f"orchestration must be {ORCHESTRATION!r} (D8)")
    tiers = data.get("tiers")
    if not isinstance(tiers, dict):
        errors.append(f"tiers must be a mapping with {list(TIERS)}")
    else:
        if list(tiers) != list(TIERS):
            errors.append(f"tiers must be exactly {list(TIERS)} in that order (low -> high), found {list(tiers)}")
        for name, spec in tiers.items():
            if not isinstance(spec, dict) or set(spec) - {"model", "effort"} or "model" not in spec:
                errors.append(f"tiers.{name} must be {{model: ..., effort: ...}} (effort optional)")
                continue
            for key, value in spec.items():
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"tiers.{name}.{key} must be a non-empty string")
    roles = data.get("roles")
    if not isinstance(roles, dict):
        errors.append("roles must be a mapping")
    else:
        extra = sorted(str(r) for r in roles if r not in ROLES)
        if extra:
            errors.append(f"unknown role(s) {extra} (roles: {list(ROLES)}; fast_scan is now researcher)")
        for role in ROLES:
            spec = roles.get(role)
            if not isinstance(spec, dict):
                errors.append(f"roles.{role} is missing")
                continue
            tier = spec.get("tier")
            if role == "verifier":
                if tier != VERIFIER_TIER:
                    errors.append(f"roles.verifier.tier must be {VERIFIER_TIER!r} (computed per diff)")
                if not isinstance(spec.get("cross_family"), bool):
                    errors.append("roles.verifier.cross_family must be true or false")
            elif tier not in TIERS:
                errors.append(f"roles.{role}.tier must be one of {list(TIERS)}, found {tier!r}")
    return errors


def parse(text: str) -> Profile:
    """Parse and validate profile text. Raises ``ProfileError``."""
    try:
        data = miniyaml.loads(text)
    except miniyaml.MiniYamlError as exc:
        raise ProfileError(
            f"profile is outside the supported YAML subset: {exc}",
            "profiles use nested mappings, flow maps, scalars and # comments only (no `notes: >`)",
        ) from exc
    errors = validate(data)
    if errors:
        raise ProfileError("profile is invalid: " + "; ".join(errors[:4]))
    tiers = {name: {k: str(v) for k, v in spec.items()} for name, spec in data["tiers"].items()}
    return Profile(str(data["harness"]), tiers, bool(data["roles"]["verifier"]["cross_family"]), None, data)


def load(repo_root: Path) -> Optional[Profile]:
    """The installed profile of a repository, or None when none is installed."""
    path = Path(repo_root) / PROFILE_RELPATH
    if not path.is_file():
        return None
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ProfileError(f"{PROFILE_RELPATH.as_posix()} is unreadable: {exc}") from exc
    try:
        profile = parse(text)
    except ProfileError as exc:
        raise ProfileError(f"{PROFILE_RELPATH.as_posix()}: {exc.message}", exc.hint or "re-run the installer to refresh it") from exc
    profile.path = path
    return profile


def merge_tiers(
    profile_tiers: Optional[Dict[str, Dict[str, str]]], runner_tiers: Dict[str, Dict[str, str]]
) -> Dict[str, Dict[str, str]]:
    """Launch tiers: the profile wins; a legacy runner table is used only without a profile."""
    if not profile_tiers:
        return dict(runner_tiers)
    for name, spec in runner_tiers.items():
        if profile_tiers.get(name) != spec:
            raise ProfileError(
                f"tier {name!r} conflicts: profile says {profile_tiers.get(name)}, gates.json verdict.runner.tiers says {spec}",
                "models live in the profile only: delete verdict.runner.tiers from gates.json",
            )
    return dict(profile_tiers)
