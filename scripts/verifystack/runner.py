"""`vs review --runner`: the independent headless verifier (design v0.5 §2, §3.3 R1-R3, S5).

The core launches the configured verifier process itself, in a disposable detached
worktree at the bound code state, hands it the brief (never diff text, never an author
summary), and reads its output with a fail-closed extractor. Only this path may record
``attested_by: vs``: the author context never relays the findings.

``gates.json`` ``verdict.runner`` (examples in ``adapters/<tool>/runner.json``)::

    {"tool": "claude-code", "argv": ["claude", "-p", "--model", "{model}", ...],
     "extract": "claude-json", "stdin": "brief", "model_family": "claude",
     "timeout_seconds": 1800, "isolation": "worktree+tools-allowlist"}

The model and effort per tier come from the profile (``.verifystack/profile.yaml`` ``tiers``).
A legacy ``tiers`` object in ``verdict.runner`` is honoured only without an installed profile;
when both define a tier differently it is a configuration error.

Placeholders in ``argv``: ``{worktree}``, ``{schema}`` (path of the runner copy of the
findings schema), ``{schema_json}`` (its content), ``{model}``, ``{effort}``, ``{prompt}``
(the full brief text) and ``{last_message}`` (a file outside both trees the tool writes its
last message to). An unknown placeholder is a configuration error.

The runner copy is the canonical findings schema without the annotation keywords vendor
validators reject (``claude -p --json-schema`` fails on the draft 2020-12 ``$schema``). The
canonical file is never changed, and the output is always validated against it by the kit's
own validator.

Every way the run can go wrong ends INCONCLUSIVE, never PASS: a non-zero or unknown exit,
a timeout, a refusal, a run stopped by a denied action, output no extractor can parse, or
any change to the author tree during the run. A denied tool call the verifier recovered
from (the run finished with success and a structured findings document) is recorded as
outcome ``recovered`` with its count; it does not void the run by itself, because the
verdict rules still require that document to be schema-valid, bound to the patch-id and
complete (every diff path, all five categories). Design §9 D9. Honest limit (R3, D14): the
isolation is the disposable worktree plus a before/after snapshot of the author repository
(see ``tree_snapshot`` for exactly what it covers); the core cannot stop a non-sandboxed
verifier from running arbitrary code, writing outside the repository or using the network.
Every run writes ``run/<patch-id>/runner.json``, whose sha256 the verdict carries (D12).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import KIT_VERSION, findings, jsonschema_lite, patchid, profiles, review, verdict

EXTRACTORS = ("raw", "claude-json", "codex-last-message", "agy-json", "grok-json")
RUNNER_KEYS = ("tool", "argv", "extract", "stdin", "model_family", "tiers", "timeout_seconds", "isolation")
PLACEHOLDERS = ("worktree", "schema", "schema_json", "model", "effort", "prompt", "last_message")
DEFAULT_TIMEOUT = 1800
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_STRIP_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")
VS_RELPATH = Path(".verifystack") / "scripts" / "vs.py"


# --------------------------------------------------------------------------- configuration


@dataclass
class RunnerConfig:
    tool: str
    argv: List[str]
    extract: str
    stdin: str = "brief"
    model_family: Optional[str] = None
    tiers: Dict[str, Dict[str, str]] = field(default_factory=dict)
    timeout_seconds: int = DEFAULT_TIMEOUT
    isolation: str = "worktree"


def _err(message: str) -> verdict.ConfigError:
    return verdict.ConfigError(
        f"gates.json verdict.runner: {message}",
        "see adapters/<tool>/runner.json for a working example",
    )


def _non_empty_str(value: object, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _err(f"{key} must be a non-empty string")
    return value.strip()


def parse_runner(raw: object) -> RunnerConfig:
    """Validate ``verdict.runner``; anything unexpected is a configuration error."""
    if raw is None:
        raise verdict.ConfigError(
            "gates.json verdict.runner is not configured",
            "copy the object from adapters/<tool>/runner.json into .verifystack/gates.json verdict.runner",
        )
    if not isinstance(raw, dict):
        raise _err("must be an object")
    unknown = sorted(str(k) for k in raw if k not in RUNNER_KEYS)
    if unknown:
        raise _err(f"unknown key(s) {unknown} (allowed: {list(RUNNER_KEYS)})")
    tool = _non_empty_str(raw.get("tool"), "tool")
    argv = raw.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv) or not argv[0].strip():
        raise _err("argv must be a non-empty list of strings")
    for token in argv:
        for name in _PLACEHOLDER.findall(token):
            if name not in PLACEHOLDERS:
                raise _err(f"unknown placeholder {{{name}}} in argv (allowed: {list(PLACEHOLDERS)})")
    extract = raw.get("extract")
    if extract not in EXTRACTORS:
        raise _err(f"extract must be one of {list(EXTRACTORS)}")
    stdin = raw.get("stdin", "brief")
    if stdin not in ("brief", "none"):
        raise _err("stdin must be 'brief' or 'none'")
    family = raw.get("model_family")
    if family is not None:
        family = _non_empty_str(family, "model_family")
    tiers: Dict[str, Dict[str, str]] = {}
    raw_tiers = raw.get("tiers", {})
    if not isinstance(raw_tiers, dict):
        raise _err("tiers must be an object")
    for name, spec in raw_tiers.items():
        if name not in verdict.TIERS:
            raise _err(f"tiers has unknown tier {name!r} (allowed: {list(verdict.TIERS)})")
        if not isinstance(spec, dict) or set(spec) - {"model", "effort"} or "model" not in spec:
            raise _err(f"tiers.{name} must be an object with model and optional effort")
        tiers[name] = {k: _non_empty_str(v, f"tiers.{name}.{k}") for k, v in spec.items()}
    timeout = raw.get("timeout_seconds", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise _err("timeout_seconds must be a positive integer")
    isolation = _non_empty_str(raw.get("isolation", "worktree"), "isolation")
    return RunnerConfig(tool, list(argv), extract, stdin, family, tiers, timeout, isolation)


def load_runner(repo_root: Path) -> RunnerConfig:
    verdict.load_config(repo_root)  # validates the whole verdict section first
    path = repo_root / patchid.GATES_RELPATH
    data = json.loads(path.read_bytes().decode("utf-8-sig")) if path.is_file() else {}
    return parse_runner((data.get("verdict") or {}).get("runner"))


def launch_tiers(repo_root: Path, rcfg: RunnerConfig) -> Dict[str, Dict[str, str]]:
    """Model and effort per tier: the installed profile first, a legacy runner table only without one."""
    try:
        profile = profiles.load(repo_root)
        return profiles.merge_tiers(profile.tiers if profile else None, rcfg.tiers)
    except profiles.ProfileError as exc:
        raise verdict.ConfigError(exc.message, exc.hint) from exc


def render_argv(template: List[str], values: Dict[str, Optional[str]]) -> List[str]:
    """Substitute placeholders. A placeholder whose value is unknown is a config error."""
    out: List[str] = []
    for token in template:

        def sub(match: "re.Match[str]") -> str:
            name = match.group(1)
            value = values.get(name)
            if value is None:
                raise _err(f"argv uses {{{name}}} but no value is configured (set tiers in the profile, .verifystack/profile.yaml)")
            return value

        out.append(_PLACEHOLDER.sub(sub, token))
    if out[0] in ("python", "python3") and sys.executable:
        out[0] = sys.executable  # same interpreter resolution as the Layer 1 gate
    return out


# --------------------------------------------------------------------------- runner schema copy

# Annotations only: dropping them changes no validation outcome of this self-contained schema.
_SCHEMA_STRIP = ("$schema", "$id", "$comment")
# Draft 2020-12-only keywords a draft-07 validator does not know. Stripping one would change
# what the vendor tool enforces, so it is a configuration error instead (fail closed).
_SCHEMA_REJECT = (
    "$defs", "$anchor", "$dynamicRef", "$dynamicAnchor", "prefixItems",
    "unevaluatedProperties", "unevaluatedItems", "dependentRequired", "dependentSchemas",
)
_SCHEMA_MAPS = ("properties", "patternProperties", "definitions")
_SCHEMA_ONE = ("items", "additionalProperties", "additionalItems", "not", "if", "then", "else",
               "contains", "propertyNames")
_SCHEMA_LISTS = ("allOf", "anyOf", "oneOf")


def runner_schema(schema: Any, where: str = "#") -> Any:
    """A copy of ``schema`` that vendor CLIs accept. Never mutates its input."""
    if not isinstance(schema, dict):
        return schema
    out: Dict[str, Any] = {}
    for key, value in schema.items():
        if key in _SCHEMA_STRIP:
            continue
        if key in _SCHEMA_REJECT:
            raise verdict.ConfigError(
                f"the findings schema uses {key!r} at {where}, which the runner tools do not support",
                "keep schemas/findings.schema.json within draft-07 keywords",
            )
        if key in _SCHEMA_MAPS and isinstance(value, dict):
            out[key] = {name: runner_schema(sub, f"{where}/{key}/{name}") for name, sub in value.items()}
        elif key in _SCHEMA_ONE and isinstance(value, list):  # tuple-form items
            out[key] = [runner_schema(sub, f"{where}/{key}/{i}") for i, sub in enumerate(value)]
        elif key in _SCHEMA_ONE:
            out[key] = runner_schema(value, f"{where}/{key}")
        elif key in _SCHEMA_LISTS and isinstance(value, list):
            out[key] = [runner_schema(sub, f"{where}/{key}/{i}") for i, sub in enumerate(value)]
        else:
            out[key] = value  # keyword values (enum, const, required, ...) are data, copied as is
    return out


# --------------------------------------------------------------------------- extractors


@dataclass
class Extraction:
    findings_raw: Optional[bytes]
    status: Optional[str]
    outcome: str  # ok | recovered | refused | denied | error | unparseable
    detail: str = ""
    denials: int = 0


_AGY_DENIAL_WORDS = (b"denied", b"refused", b"not permitted", b"not allowed", b"permission", b"approval")


def _json_object(raw: bytes) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(raw.decode("utf-8-sig").strip(), parse_constant=findings._reject_constant)
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _dump(obj: Dict[str, Any]) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _unparseable(detail: str, status: Optional[str] = None) -> Extraction:
    return Extraction(None, status, "unparseable", detail)


def extract(kind: str, exit_code: Optional[int], stdout: bytes, stderr: bytes, last_message: Optional[bytes]) -> Extraction:
    """Read the verifier's findings from a tool's output. Fails closed on anything unknown.

    Every extractor requires exit 0: any other exit code (including an undocumented one,
    a signal, or a timeout) is an error. Then:

    - ``raw``: stdout is exactly one findings JSON object.
    - ``claude-json``: ``claude -p --output-format json --json-schema``: an object with
      ``type: result``, ``subtype: success``, ``is_error: false`` and a ``structured_output``
      object (absent = refused). Non-empty ``permission_denials`` with all of that present
      is ``recovered`` (D9); ``permission_denials`` that is not a list is ``denied``.
    - ``codex-last-message``: the ``--output-last-message`` file is one JSON object.
    - ``agy-json``: ``agy -p --output-format json --json-schema``: ``status`` must be
      ``SUCCESS`` (documented values: SUCCESS ERROR CANCELED INTERRUPTED INVALID WAITING
      RUNNING; agy exits 0 on a denied action, so ``denied_actions`` and a stderr denial
      notice are checked), ``error`` empty, no ``AGY_ERROR`` line on stderr, and
      ``structured_output`` an object. A denial on a ``SUCCESS`` run with a structured
      object is ``recovered`` (D9).
    - ``grok-json``: the output contract is undocumented, so only a top-level object that
      is itself a findings document (``schema: verifystack/findings@1``) is accepted.
    """
    if exit_code != 0:
        return Extraction(None, None, "error", f"runner exit {exit_code} (only 0 is accepted)")
    if kind == "raw":
        obj = _json_object(stdout)
        if obj is None:
            return _unparseable("stdout is not exactly one JSON object")
        return Extraction(_dump(obj), "ok", "ok")
    if kind == "codex-last-message":
        if not last_message or not last_message.strip():
            return _unparseable("the --output-last-message file is missing or empty")
        obj = _json_object(last_message)
        if obj is None:
            return _unparseable("the last message is not exactly one JSON object")
        return Extraction(_dump(obj), "ok", "ok")
    if kind == "claude-json":
        env = _json_object(stdout)
        if env is None:
            return _unparseable("stdout is not one JSON result object")
        status = env.get("subtype") if isinstance(env.get("subtype"), str) else None
        if env.get("type") != "result":
            return _unparseable(f"unexpected result type {env.get('type')!r}", status)
        if env.get("is_error") is not False or status != "success":
            return Extraction(None, status, "error", f"is_error={env.get('is_error')!r} subtype={status!r}")
        denials = env.get("permission_denials")
        if denials is not None and not isinstance(denials, list):
            return Extraction(None, "permission_denials", "denied", "permission_denials is not a list")
        structured = env.get("structured_output")
        if not isinstance(structured, dict):
            if denials:  # a denial ended the run without a result: the review is incomplete
                return Extraction(None, "permission_denials", "denied", f"{len(denials)} permission denial(s), no result")
            return Extraction(None, status, "refused", "no structured_output (the run declined or failed the schema)")
        if denials:  # the run finished anyway; completeness is judged by the verdict rules (D9)
            return Extraction(_dump(structured), status, "recovered",
                              f"{len(denials)} denied tool call(s) recovered from", len(denials))
        return Extraction(_dump(structured), status, "ok")
    if kind == "agy-json":
        env = _json_object(stdout)
        if env is None:
            return _unparseable("stdout is not one JSON envelope")
        status = env.get("status") if isinstance(env.get("status"), str) else None
        if status != "SUCCESS":
            low = (status or "").lower()
            if "deni" in low or low in ("waiting",):
                return Extraction(None, status, "denied", f"status {status!r}")
            return Extraction(None, status, "error", f"status {status!r} (only SUCCESS is accepted)")
        low_err = stderr.lower()
        if env.get("error") or b"agy_error" in low_err:  # a failed turn must never read as a success
            return Extraction(None, status, "error", "error field or AGY_ERROR line on a SUCCESS envelope")
        listed = env.get("denied_actions")  # named by the agy 1.5.4 release notes, absent from the docs page
        if listed is not None and not isinstance(listed, list):
            return Extraction(None, "denied_actions", "denied", "denied_actions is not a list")
        # soft-denied actions exit 0; the stderr notice wording is unverified (pending owner run), so
        # any of these words counts as a denial: a missed notice would hide a lost probe.
        soft_denied = bool(listed) or any(word in low_err for word in _AGY_DENIAL_WORDS)
        structured = env.get("structured_output")
        if not isinstance(structured, dict):
            if soft_denied:
                return Extraction(None, status, "denied", "a denied action was reported, no result")
            return Extraction(None, status, "refused", "no structured_output object")
        if soft_denied:  # SUCCESS with a result: recovered (D9); the count is len(denied_actions) or at least one
            return Extraction(_dump(structured), status, "recovered", "a denied action was reported",
                              len(listed) if listed else 1)
        return Extraction(_dump(structured), status, "ok")
    if kind == "grok-json":
        obj = _json_object(stdout)
        if obj is None or obj.get("schema") != findings.SCHEMA_ID:
            return _unparseable("grok output contract is undocumented: only a bare findings document is accepted")
        return Extraction(_dump(obj), "ok", "ok")
    return _unparseable(f"unknown extractor {kind!r}")


# --------------------------------------------------------------------------- git helpers


def _git(root: Path, *args: str, nohooks: Optional[Path] = None) -> subprocess.CompletedProcess:
    pre: List[str] = []
    if nohooks is not None:
        pre = ["-c", f"core.hooksPath={nohooks.as_posix()}"]
    env = patchid._real_env()
    for key in _STRIP_ENV:
        env.pop(key, None)
    return patchid._run(["git", *pre, *args], root, env)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_digest(path: Path) -> bytes:
    try:
        if path.is_symlink():
            return b"<symlink>" + os.readlink(str(path)).encode("utf-8", "surrogateescape")
        return _sha(path.read_bytes()).encode() if path.is_file() else b"<not a file>"
    except OSError:
        return b"<unreadable>"


def _evidence_digest(root: Path) -> List[bytes]:
    """Every file under verifystack's own outputs (run/, verdicts/), ignored or not (D14)."""
    parts: List[bytes] = []
    for rel_dir in (verdict.RUN_DIR, verdict.VERDICTS_DIR):
        base = root / rel_dir
        if not base.is_dir():
            parts.append(rel_dir.as_posix().encode() + b"\0<absent>")
            continue
        for dirpath, dirnames, filenames in os.walk(str(base)):  # never follows symlinked dirs
            dirnames.sort()
            here = Path(dirpath)
            parts.append(here.relative_to(root).as_posix().encode("utf-8", "surrogateescape") + b"/")
            for name in sorted(filenames + [d for d in dirnames if (here / d).is_symlink()]):
                path = here / name
                rel = path.relative_to(root).as_posix().encode("utf-8", "surrogateescape")
                parts.append(rel + b"\0" + _file_digest(path))
    return parts


def _git_admin_digest(root: Path) -> List[bytes]:
    """Local branches, the shared config, and the hooks: what would let a write in the verifier's
    worktree change the author's enforcement (``core.hooksPath``, a replaced pre-push hook) (D14)."""
    parts: List[bytes] = []
    proc = _git(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")
    parts.append(b"refs\0" + str(proc.returncode).encode() + b"\0" + proc.stdout)
    proc = _git(root, "rev-parse", "--git-common-dir")
    common = Path(proc.stdout.decode("utf-8", "surrogateescape").strip() or ".git")
    if not common.is_absolute():
        common = root / common
    parts.append(b"config\0" + _file_digest(common / "config"))
    hooks = common / "hooks"
    if hooks.is_dir():
        for path in sorted(hooks.iterdir()):
            parts.append(b"hooks/" + path.name.encode("utf-8", "surrogateescape") + b"\0" + _file_digest(path))
    return parts


def tree_snapshot(root: Path) -> str:
    """A digest of the author tree and of what can change its verdicts or enforcement (R3, D14).

    Covered: HEAD, the index, the content of every changed or untracked (non-ignored) path,
    every file under ``.verifystack/run/`` and ``.verifystack/verdicts/`` (ignored or not), the
    local branches, the shared git config and the hooks directory. Not covered, by design: other
    ignored files (build outputs, caches, ``.env``, IDE state): they are in no commit, so they
    cannot change the patch-id-bound code, and covering them would let any IDE or dev server
    void a review. Also not covered: writes outside the repository, the network, other worktrees,
    remote-tracking refs and tags (background fetches move them), and the object store.
    """
    parts: List[bytes] = []
    for args in (
        ("rev-parse", "--verify", "--quiet", "HEAD"),
        ("ls-files", "--stage", "-z"),
        ("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=none"),
    ):
        proc = _git(root, *args)
        parts.append(b"\0".join([args[0].encode(), str(proc.returncode).encode(), proc.stdout]))
        if args[0] == "status":
            for entry in proc.stdout.split(b"\0"):
                rel = entry[3:].decode("utf-8", "surrogateescape") if len(entry) > 3 else ""
                if not rel:
                    continue
                path = root / rel
                try:
                    content = path.read_bytes() if path.is_file() else b"<not a file>"
                except OSError:
                    content = b"<unreadable>"
                parts.append(entry + b"\0" + _sha(content).encode())
    parts.extend(_evidence_digest(root))
    parts.extend(_git_admin_digest(root))
    return _sha(b"\n".join(parts))


class DisposableWorktree:
    """A detached worktree at ``commit`` whose files and index equal ``tree``. Hooks never run."""

    def __init__(self, root: Path, commit: str, tree: str) -> None:
        self.root = root
        self.tmp = Path(tempfile.mkdtemp(prefix="verifystack-runner-"))
        self.path = self.tmp / "wt"
        self.nohooks = self.tmp / "nohooks"
        self.nohooks.mkdir()
        self.added = False
        try:
            proc = _git(root, "worktree", "add", "--detach", "--no-checkout", str(self.path), commit, nohooks=self.nohooks)
            if proc.returncode != 0:
                raise verdict.ConfigError(
                    "cannot create the disposable worktree: " + proc.stderr.decode("utf-8", "replace").strip()
                )
            self.added = True
            proc = _git(self.path, "read-tree", "--reset", "-u", tree, nohooks=self.nohooks)
            if proc.returncode != 0:
                raise verdict.ConfigError(
                    "cannot check out the bound tree in the worktree: " + proc.stderr.decode("utf-8", "replace").strip()
                )
        except BaseException:
            self.close()
            raise

    def close(self) -> List[str]:
        """Remove the worktree we created (by its path) and our own temp dir. Returns warnings."""
        warnings: List[str] = []
        if self.added:
            proc = _git(self.root, "worktree", "remove", "--force", str(self.path), nohooks=self.nohooks)
            if proc.returncode != 0:
                warnings.append(
                    f"git worktree remove --force {self.path} failed: "
                    + proc.stderr.decode("utf-8", "replace").strip()
                )
            self.added = False
        shutil.rmtree(str(self.tmp), ignore_errors=True)
        return warnings

    def __enter__(self) -> "DisposableWorktree":
        return self

    def __exit__(self, *exc: object) -> None:
        for w in self.close():
            sys.stderr.write(f"vs review --runner: warning: {w}\n")


# --------------------------------------------------------------------------- process


@dataclass
class Launch:
    exit_code: Optional[int]
    stdout: bytes
    stderr: bytes
    timed_out: bool = False
    start_error: str = ""


def launch(argv: List[str], cwd: Path, stdin: Optional[bytes], timeout: int) -> Launch:
    """Run the verifier. On a timeout only the process we started is killed, via its handle."""
    env = dict(os.environ)
    for key in _STRIP_ENV:
        env.pop(key, None)
    env["VERIFYSTACK_RUNNER"] = "1"
    resolved_exe = shutil.which(argv[0], path=env.get("PATH"))
    launch_argv = [resolved_exe, *argv[1:]] if resolved_exe else list(argv)
    try:
        proc = subprocess.Popen(
            launch_argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return Launch(None, b"", b"", start_error=f"cannot start {argv[0]!r}: {exc}")
    try:
        out, err = proc.communicate(input=stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return Launch(None, out or b"", err or b"", timed_out=True)
    return Launch(proc.returncode, out or b"", err or b"")


# --------------------------------------------------------------------------- vs review --runner


def _brief_text(
    root: Path, wt: Path, binding: patchid.Binding, cfg: verdict.VerdictConfig, tier: str, reasons: List[str],
    tm_text: Optional[str], tm_sha: Optional[str],
) -> Tuple[str, Dict[str, Any]]:
    """The brief plus the kit's verifier procedure, so the verifier needs no file outside its tree."""
    kit = findings.kit_dir()
    vs_path = wt / VS_RELPATH
    vs_cmd = "python3 " + (VS_RELPATH.as_posix() if vs_path.is_file() else (kit / "scripts" / "vs.py").resolve().as_posix())
    evidence = review.evidence_paths(cfg, binding)
    text = review.render_brief(
        binding, evidence, tier, reasons, vs_cmd,
        "the section below", "the findings schema the runner passed (or the contract below)",
        tm_text, tm_sha,
    )
    procedure = (kit / "templates" / "verifier-brief.md").read_text(encoding="utf-8")
    text += "\n---\n\n" + procedure.strip() + "\n"
    text += (
        "\nYou run in a disposable worktree launched by `vs review --runner`: run the project's tests and"
        " your probes here (nothing reaches the author's tree). Write probe files only under"
        " `.verifystack-probe/` and run each with one plain command (step 4); run `vs gate` before you"
        " write any, since they make the tree dirty. Never edit the changed files.\n"
    )
    return text, review.brief_meta(binding, tier, reasons, evidence, tm_sha)


def _apply_launch_facts(raw: bytes, rcfg: RunnerConfig, tier: Optional[str], model: Optional[str]) -> bytes:
    """Replace self-declared verifier facts with what vs launched (tool, family, tier/model)."""
    obj = _json_object(raw)
    if obj is None or not isinstance(obj.get("verifier"), dict):
        return raw
    ver = dict(obj["verifier"])
    ver["tool"] = rcfg.tool
    if rcfg.model_family:
        ver["model_family"] = rcfg.model_family
    if tier is not None and model is not None:
        ver["tier"] = tier
        ver["model"] = model
    obj["verifier"] = ver
    return _dump(obj)


def write_attestation(
    root: Path, cfg: verdict.VerdictConfig, binding: patchid.Binding, rcfg: RunnerConfig,
    record: Dict[str, Any], result: "Launch", last_bytes: Optional[bytes], findings_sha256: Optional[str],
    tier: Optional[str], model: Optional[str],
) -> str:
    """Write ``run/<patch-id>/runner.json`` (plus the committed copy) and return its sha256 (D12).

    Only this path writes the record; ``vs verdict check`` requires it for ``attested_by: vs``.
    It is tamper-evidence against careless or agent edits, not a signature.
    """
    att: Dict[str, Any] = {
        "schema": findings.ATTESTATION_SCHEMA_ID,
        "kit_version": KIT_VERSION,
        "patch_id": binding.patch_id,
        "head_tree": binding.head_tree,
        "tool": rcfg.tool,
        "extract": rcfg.extract,
        "model_family": rcfg.model_family,
        "tier": tier,
        "model": model,
        "exit": record["exit"],
        "status": record["status"],
        "outcome": record["outcome"],
        "stdout_sha256": _sha(result.stdout),
        "stderr_sha256": _sha(result.stderr),
        "last_message_sha256": _sha(last_bytes) if last_bytes is not None else None,
        "findings_sha256": findings_sha256,
        "created_at": verdict._now(),
    }
    if "denials" in record:
        att["denials"] = record["denials"]
    problems = jsonschema_lite.validate(att, findings.load_schema(findings.ATTESTATION_SCHEMA_FILE))
    if problems:  # a core defect, never a pass
        raise verdict.ConfigError("internal error: the runner attestation is schema-invalid: " + "; ".join(problems[:3]))
    local = verdict.attestation_path(root, binding.patch_id, committed=False)
    verdict._write_json(local, att)
    raw = local.read_bytes()
    if cfg.storage == "committed":
        committed = verdict.attestation_path(root, binding.patch_id, committed=True)
        committed.parent.mkdir(parents=True, exist_ok=True)
        committed.write_bytes(raw)
    return _sha(raw)


def run(
    cwd: Path,
    author: Dict[str, str],
    staged: bool = False,
    base: Optional[str] = None,
    tier: Optional[str] = None,
    threat_model: Optional[str] = None,
) -> int:
    """`vs review --runner`: launch the verifier, extract, compute and write the verdict."""
    try:
        root = patchid.repo_toplevel(cwd)
        binding, _ = patchid.compute(root, staged=staged, base=base)
        if binding.patch_id == patchid.EMPTY:
            print(f"vs review --runner: empty patch-id against {binding.base_ref}; nothing to verify")
            return verdict.EXIT_PASS
        cfg = verdict.load_config(root)
        rcfg = load_runner(root)
        fschema = findings.load_schema(findings.SCHEMA_FILE)
        vschema = findings.load_schema(findings.VERDICT_SCHEMA_FILE)
        stats = verdict.diff_stats(root, binding)
        required, reasons = verdict.required_tier(stats, cfg)
        tiers = launch_tiers(root, rcfg)
        if tier is not None and not tiers:
            raise verdict.ConfigError("--tier needs tiers (a model per tier) in the profile, .verifystack/profile.yaml")
        launch_tier = tier or required
        spec = tiers.get(launch_tier) if tiers else None
        if tiers and spec is None:
            raise verdict.ConfigError(f"the profile tiers have no entry for tier {launch_tier!r}")
        tm_text, tm_sha = review.read_threat_model(cwd, threat_model)
        commit = binding.head if binding.scope == "range" else binding.base_sha
        if not commit:
            raise verdict.ConfigError(
                "the runner needs a commit to base its worktree on (staged scope on an unborn branch)",
                "make an initial commit first",
            )
    except (patchid.PatchIdError, verdict.ConfigError, jsonschema_lite.SchemaError) as exc:
        sys.stderr.write(f"vs review --runner: config error: {getattr(exc, 'message', exc)}\n")
        hint = getattr(exc, "hint", "")
        if hint:
            sys.stderr.write(f"vs review --runner: hint: {hint}\n")
        return verdict.EXIT_CONFIG

    rdir = verdict.run_dir(root, binding.patch_id)
    stored = rdir / "findings.json"
    try:
        with DisposableWorktree(root, commit, binding.head_tree) as wt:
            brief, meta = _brief_text(root, wt.path, binding, cfg, required, reasons, tm_text, tm_sha)
            review.write_brief(root, binding, brief, meta)
            schema_json = json.dumps(runner_schema(fschema), separators=(",", ":"))
            schema_copy = wt.tmp / "findings.runner.schema.json"  # outside both trees
            schema_copy.write_text(schema_json + "\n", encoding="utf-8")
            last_message = wt.tmp / "last-message.json"
            values: Dict[str, Optional[str]] = {
                "worktree": str(wt.path),
                "schema": str(schema_copy),
                "schema_json": schema_json,
                "model": spec.get("model") if spec else None,
                "effort": spec.get("effort") if spec else None,
                "prompt": brief,
                "last_message": str(last_message),
            }
            argv = render_argv(rcfg.argv, values)
            before = tree_snapshot(root)
            print(f"vs review --runner: launching {rcfg.tool} ({rcfg.extract}) in a disposable worktree, tier {launch_tier}")
            result = launch(argv, wt.path, brief.encode("utf-8") if rcfg.stdin == "brief" else None, rcfg.timeout_seconds)
            after = tree_snapshot(root)
            try:
                last_bytes: Optional[bytes] = last_message.read_bytes() if last_message.is_file() else None
            except OSError:
                last_bytes = None
    except verdict.ConfigError as exc:
        sys.stderr.write(f"vs review --runner: config error: {exc.message}\n")
        if exc.hint:
            sys.stderr.write(f"vs review --runner: hint: {exc.hint}\n")
        return verdict.EXIT_CONFIG

    if result.start_error:
        ext = Extraction(None, "not-started", "error", result.start_error)
    elif result.timed_out:
        ext = Extraction(None, "timeout", "error", f"no result within {rcfg.timeout_seconds}s; the process was killed")
    else:
        ext = extract(rcfg.extract, result.exit_code, result.stdout, result.stderr, last_bytes)
    try:
        current, _ = patchid.compute(root, staged=staged, base=base)
        moved = current.patch_id != binding.patch_id
    except patchid.PatchIdError:
        moved = True
    if before != after or moved:  # R3: the verifier must never write the author tree
        ext = Extraction(None, "author-tree-changed", "error", "the author tree changed during the review (R3)")

    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "runner.stdout").write_bytes(result.stdout)
    (rdir / "runner.stderr").write_bytes(result.stderr)
    if ext.findings_raw is not None:
        raw = _apply_launch_facts(ext.findings_raw, rcfg, launch_tier if spec else None, spec.get("model") if spec else None)
        stored.write_bytes(raw)
        fdoc = findings.parse(raw, fschema)
    else:
        if stored.is_file():
            stored.unlink()  # a findings file from an earlier round must not stand in for this one
        fdoc = findings.parse(None, fschema, f"no findings from the runner: {ext.outcome}: {ext.detail}")
    record: Dict[str, Any] = {
        "exit": result.exit_code,
        "status": ext.status,
        "outcome": ext.outcome,
        "tool": rcfg.tool,
        "extract": rcfg.extract,
        "stdout_sha256": _sha(result.stdout),
        "model_family": rcfg.model_family,  # declared by the runner config, never the verifier (D15)
    }
    if ext.outcome == "recovered":
        record["denials"] = ext.denials
    try:
        record["attestation_sha256"] = write_attestation(
            root, cfg, binding, rcfg, record, result, last_bytes, fdoc.sha256,
            launch_tier if spec else None, spec.get("model") if spec else None,
        )
        doc, outcome = verdict.build_document(
            root, binding, cfg, fdoc, author, vschema, runner=record, attested_by="vs", isolation=rcfg.isolation
        )
        problems = jsonschema_lite.validate(doc, vschema)
        if problems:
            raise verdict.ConfigError("internal error: the computed verdict is schema-invalid: " + "; ".join(problems[:3]))
        out = verdict.verdict_path(root, binding.patch_id)
        verdict._write_json(out, doc)
    except (patchid.PatchIdError, verdict.ConfigError, jsonschema_lite.SchemaError) as exc:
        return verdict._config_exit(exc, "review --runner")
    if ext.outcome != "ok":
        print(f"vs review --runner: runner {ext.outcome}: {ext.detail}")
        if ext.outcome == "recovered":
            print("  the verdict below still requires complete, schema-valid findings (D9)")
    verdict._print_outcome(f"patch-id {binding.patch_id}, attested_by vs", outcome)
    print(f"  written: {out.relative_to(root).as_posix()}")
    return {"PASS": verdict.EXIT_PASS, "FAIL": verdict.EXIT_FAIL}.get(outcome.verdict, verdict.EXIT_INCONCLUSIVE)
