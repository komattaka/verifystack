"""`vs status [--short | --json]`: the verdict state of the current code state (design v0.5 §5).

Read-only and always exit 0: it is a reminder, not a gate (tool end-of-turn hooks call it,
D7). It never writes a verdict. It also derives the escalation ladder (``ladder.py``): the
failed rounds on this branch since its last PASS, the round the next review will be, repeated
root causes and the next ladder step (``STOP`` at the third failed round).

States: ``pass`` (a valid PASS for this patch-id), ``fail`` / ``inconclusive`` (a valid
verdict that is not PASS), ``stale`` (a verdict file that no longer matches), ``none``
(no verdict), ``empty`` (nothing to verify), ``unknown`` (the state could not be bound).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import jsonschema_lite, ladder, patchid, verdict

VS = "python3 .verifystack/scripts/vs.py"


def _next(scope: List[str]) -> List[str]:
    s = (" " + " ".join(scope)) if scope else ""
    return [
        f"{VS} gate --full{s}",
        f"{VS} review --runner{s} --author-tool <tool> --author-model <model> --author-tier <tier>",
        f"{VS} verdict check{s}",
    ]


def _add_ladder(state: Dict[str, Any], root: Path) -> None:
    try:
        derived = ladder.derive(ladder.history(root, verdict.current_branch(root)))
    except Exception as exc:  # noqa: BLE001 - a reminder never crashes; the round is simply unknown
        state["problems"].append(f"escalation ladder unavailable: {exc.__class__.__name__}: {exc}")
        return
    state.update(
        {
            "round": derived["round"],
            "failed_rounds": derived["failed_rounds"],
            "repeated_root_causes": derived["repeated_root_causes"],
            "ladder": {"step": derived["step"], "action": derived["action"]},
        }
    )


def derive(cwd: Path, staged: bool = False, base: Optional[str] = None) -> Dict[str, Any]:
    state: Dict[str, Any] = {
        "state": "unknown", "patch_id": None, "scope": None, "verdict": None,
        "attested_by": None, "round": None, "failed_rounds": None, "repeated_root_causes": [],
        "ladder": None, "problems": [], "next": [],
    }
    try:
        root = patchid.repo_toplevel(cwd)
        if not staged and base is None:
            try:
                if verdict.load_config(root).enforce_at == "commit":
                    staged = True
            except verdict.ConfigError:
                pass
        binding, _ = patchid.compute(root, staged=staged, base=base)
    except patchid.PatchIdError as exc:
        state["problems"] = [exc.message] + ([exc.hint] if exc.hint else [])
        return state
    scope = ["--staged"] if binding.scope == "staged" else ["--base", binding.base_ref]
    state.update({"patch_id": binding.patch_id, "scope": binding.scope})
    _add_ladder(state, root)
    if binding.patch_id == patchid.EMPTY:
        state["state"] = "empty"
        return state
    try:
        result = verdict.verify(root, binding)
    except (verdict.ConfigError, jsonschema_lite.SchemaError, patchid.PatchIdError) as exc:
        state["problems"] = [getattr(exc, "message", str(exc))]
        state["next"] = _next(scope)
        return state
    path = verdict.verdict_path(root, binding.patch_id)
    exists, doc = verdict._read_json(path)
    if isinstance(doc, dict) and isinstance(doc.get("verifier"), dict):
        state["attested_by"] = doc["verifier"].get("attested_by")
    if result.ok:
        state.update({"state": "pass", "verdict": "PASS"})
        return state
    if result.problems:
        state["state"] = "stale" if exists else "none"
        state["problems"] = list(result.problems)
    else:
        state["verdict"] = result.verdict
        state["state"] = str(result.verdict).lower()
    state["next"] = _next(scope)
    return state


def short_line(state: Dict[str, Any]) -> str:
    pid = (state.get("patch_id") or "?")[:12]
    word = state["state"]
    if word == "empty":
        return "verifystack: nothing to verify (empty patch-id)"
    if word == "unknown":
        why = (state.get("problems") or ["state could not be bound"])[0]
        return f"verifystack: verdict state unknown: {why}"
    if word == "pass":
        return f"verifystack: verdict PASS for patch-id {pid} (attested_by {state.get('attested_by')})"
    label = {"none": "no verdict", "stale": "stale verdict", "fail": "verdict FAIL", "inconclusive": "verdict INCONCLUSIVE"}
    lad = state.get("ladder") or {}
    if lad.get("step") == "stop":
        return (
            f"verifystack: STOP after {state.get('failed_rounds')} failed round(s) ({label.get(word, word)}, patch-id {pid}); "
            "write a threat model and bind it with `vs review --prepare --threat-model FILE`, then the lead intervenes "
            "(principles/escalation-ladder.md)"
        )
    first = state["next"][1] if len(state.get("next", [])) > 1 else ""
    extra = f" [{state['failed_rounds']} failed round(s); next is round {state['round']}]" if state.get("failed_rounds") else ""
    return f"verifystack: {label.get(word, word)} for patch-id {pid}{extra}; next: {first}"


def run(cwd: Path, short: bool = False, as_json: bool = False, staged: bool = False, base: Optional[str] = None) -> int:
    try:
        state = derive(cwd, staged=staged, base=base)
    except Exception as exc:  # noqa: BLE001 - a reminder never crashes the caller's hook
        state = {"state": "unknown", "patch_id": None, "scope": None, "verdict": None, "attested_by": None,
                 "round": None, "failed_rounds": None, "repeated_root_causes": [], "ladder": None,
                 "problems": [f"{exc.__class__.__name__}: {exc}"], "next": []}
    if as_json:
        print(json.dumps(state, indent=2, sort_keys=True))
        return 0
    print(short_line(state))
    if not short:
        for p in state["problems"]:
            print(f"  - {p}")
        lad = state.get("ladder")
        if lad and lad["step"] != "none":
            print(f"  ladder: {lad['action']}")
            if state["repeated_root_causes"]:
                print(f"  repeated root cause(s): {', '.join(state['repeated_root_causes'])}")
        for n in state["next"]:
            print(f"  next: {n}")
    return 0
