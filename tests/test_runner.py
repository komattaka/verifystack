#!/usr/bin/env python3
"""S5 independent runner and adapters: `vs review --runner`, extractors, `vs status`, stop hook.

Only fake runners (Python scripts) are used; no vendor CLI is ever installed or called.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from test_verdict import CATS, KIT_ROOT, RepoCase, _finding  # noqa: E402

sys.path.insert(0, str(KIT_ROOT / "scripts"))
sys.path.insert(0, str(KIT_ROOT / "adapters"))

from verifystack import hooks, patchid, runner, verdict  # noqa: E402
import stop_hook  # noqa: E402

FAKE = r'''
import json, os, re, subprocess, sys, time
from pathlib import Path

mode = sys.argv[1]
brief = sys.stdin.read() if mode != "argv-prompt" else sys.argv[2]
if mode == "argv-prompt":
    mode = "ok"
if mode == "schema-args":  # {schema_json} and {schema}: the sanitized runner copy, identical
    sj, sp = sys.argv[2], sys.argv[3]
    if "$schema" in sj or "$id" in sj or json.loads(Path(sp).read_text("utf-8")) != json.loads(sj):
        sys.exit(8)
    mode = "ok"

def vs_cmd(kind):
    m = re.search(r"`(python3 [^`]*? " + kind + r" [^`]*)`", brief)
    argv = m.group(1).split()
    argv[0] = sys.executable
    return argv

def run(argv):
    return subprocess.run(argv, capture_output=True, check=True).stdout.decode("utf-8")

pid = json.loads(run(vs_cmd("patch-id") + ["--json"]))["patch_id"]
diff = run(vs_cmd("diff"))
paths = sorted({l[6:] for l in diff.splitlines() if l.startswith(("+++ b/", "--- a/"))})
items = []
if mode == "confirmed":
    items = [{"id": "F1", "status": "CONFIRMED", "category": "correctness", "root_cause": "round-half",
              "path": "src/rate.py", "line": 2, "scenario": "rate(0.125) returns 0.12; expected 0.13 (half up)"}]
doc = {"schema": "verifystack/findings@1", "patch_id": pid,
       "verifier": {"tool": "self-claimed", "model": "self-claimed", "model_family": "self", "tier": "light"},
       "coverage": {"paths_reviewed": paths, "categories_checked": %(cats)s},
       "findings": items, "summary": "fake review"}
out = json.dumps(doc)

if mode == "write":  # the verifier writes in its own (disposable) tree
    Path("new-file.txt").write_text("written by the verifier")
    Path("src/rate.py").write_text("tampered")
    os.remove("src/other.py")
if mode == "tamper":  # the verifier escapes and writes the author tree
    Path(sys.argv[2], "src", "rate.py").write_text("tampered")
if mode == "sleep":
    time.sleep(60)
if mode == "garbage":
    out = "I reviewed it and it looks fine!"
if mode == "agy-denied":
    out = json.dumps({"status": "denied", "response": "", "structured_output": doc})
if mode == "agy-ok":
    out = json.dumps({"status": "SUCCESS", "response": out, "structured_output": doc})
if mode == "claude-ok":
    out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "structured_output": doc})
if mode == "claude-refused":
    out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "I cannot"})
if mode == "codex":
    Path(sys.argv[2]).write_text(out)
    out = "codex chatter"
if mode == "grok-envelope":
    out = json.dumps({"text": out})
print(out)
if os.environ.get("VERIFYSTACK_RUNNER") != "1":
    sys.exit(9)
sys.exit(7 if mode == "exit7" else 0)
''' % {"cats": repr(CATS)}


def _tree_digest(root: Path) -> Dict[str, str]:
    """Every working-tree file (vs outputs excluded) plus the index, by content hash."""
    out: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith((".git/", ".verifystack/run/", ".verifystack/verdicts/")):
            continue
        if path.is_file():
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    index = root / ".git" / "index"
    out[".git/index"] = hashlib.sha256(index.read_bytes()).hexdigest()
    return out


class RunnerRepoCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.fake = self.out / "fake_verifier.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.write(".verifystack/.gitignore", b"run/\nverdicts/\n")  # as the installer writes it (D1)
        self.commit("ignore vs outputs")

    def configure(self, mode: str, extract: str = "raw", extra_argv: Optional[List[str]] = None,
                  stdin: str = "brief", tiers: bool = True, timeout: int = 600, commit: bool = True) -> None:
        cfg: Dict[str, Any] = {
            "tool": "fake",
            "argv": ["python", str(self.fake), mode] + (extra_argv or []) + ["--model={model}"],
            "extract": extract,
            "stdin": stdin,
            "model_family": "fam-v",
            "timeout_seconds": timeout,
        }
        if tiers:
            cfg["tiers"] = {t: {"model": f"fake-{t}", "effort": "low"} for t in ("light", "standard", "high")}
        else:
            cfg["argv"] = cfg["argv"][:-1]
        gates = {"quality_gate_commands": [], "verdict": {"runner": cfg}}
        self.write(".verifystack/gates.json", (json.dumps(gates, indent=2) + "\n").encode("utf-8"))
        if commit:
            self.commit("configure runner")

    def runner(self, *scope: str, tier: Optional[str] = None) -> subprocess.CompletedProcess:
        extra = ["--tier", tier] if tier else []
        return self.vs("review", "--runner", "--author-tool", "author", "--author-model", "m",
                       "--author-tier", "standard", *extra, *(scope or ("--base", "main")))

    def worktrees(self) -> List[str]:
        return [l for l in self.git("worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]


class RunnerAcceptanceTests(RunnerRepoCase):
    def test_fake_runner_gives_attested_by_vs(self) -> None:
        self.configure("ok")
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 0, self.out_text(proc))
        doc = self.verdict_doc()
        self.assertEqual(doc["verdict"], "PASS", doc["verdict_reasons"])
        self.assertEqual(doc["verifier"]["attested_by"], "vs")
        self.assertEqual(doc["verifier"]["context"], "fresh")
        # launch facts replace the verifier's self-claims
        self.assertEqual(doc["verifier"]["tool"], "fake")
        self.assertEqual(doc["verifier"]["model"], f"fake-{doc['required_tier']}")
        self.assertEqual(doc["verifier"]["tier"], doc["required_tier"])
        self.assertEqual(doc["verifier"]["model_family"], "fam-v")
        self.assertEqual(doc["runner"]["outcome"], "ok")
        self.assertEqual(doc["runner"]["exit"], 0)
        self.assertFalse(any("attested_by self" in w for w in doc["warnings"]))
        chk = self.check()
        self.assertEqual(chk.returncode, 0, self.out_text(chk))
        self.assertEqual(len(self.worktrees()), 1, "the disposable worktree must be removed")
        brief = (self.repo / ".verifystack" / "run" / doc["patch_id"] / "brief.md").read_text(encoding="utf-8")
        self.assertNotIn("diff --git", brief)  # R1: no diff text

    def test_confirmed_finding_from_runner_is_fail(self) -> None:
        self.configure("confirmed")
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 1, self.out_text(proc))
        self.assertEqual(self.verdict_doc()["verifier"]["attested_by"], "vs")

    def test_exit_zero_with_status_denied_is_inconclusive(self) -> None:
        self.configure("agy-denied", extract="agy-json")
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        doc = self.verdict_doc()
        self.assertEqual(doc["runner"]["exit"], 0)
        self.assertEqual(doc["runner"]["outcome"], "denied")
        self.assertEqual(doc["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("verifier runner denied" in r for r in doc["verdict_reasons"]), doc["verdict_reasons"])
        self.assertEqual(self.check().returncode, 2)

    def test_runner_writing_files_leaves_the_author_tree_byte_identical(self) -> None:
        self.configure("write")
        self.gate()
        before = _tree_digest(self.repo)
        head = self.git("rev-parse", "HEAD")
        proc = self.runner()
        self.assertEqual(proc.returncode, 0, self.out_text(proc))
        self.assertEqual(_tree_digest(self.repo), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(len(self.worktrees()), 1)

    def test_runner_writing_the_author_tree_is_inconclusive(self) -> None:
        self.configure("tamper", extra_argv=[str(self.repo)])
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        self.assertEqual(self.verdict_doc()["runner"]["status"], "author-tree-changed")

    def test_unparseable_output_is_inconclusive(self) -> None:
        self.configure("garbage")
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        doc = self.verdict_doc()
        self.assertEqual(doc["runner"]["outcome"], "unparseable")
        self.assertFalse(doc["findings_document"]["valid"])
        self.assertFalse((self.repo / ".verifystack" / "run" / doc["patch_id"] / "findings.json").exists())

    def test_unknown_runner_exit_code_is_inconclusive(self) -> None:
        self.configure("exit7")  # valid findings on stdout, but an undocumented exit code
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        doc = self.verdict_doc()
        self.assertEqual((doc["runner"]["exit"], doc["runner"]["outcome"]), (7, "error"))

    def test_timeout_kills_the_runner_and_is_inconclusive(self) -> None:
        self.configure("sleep", timeout=3)
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        self.assertEqual(self.verdict_doc()["runner"]["status"], "timeout")
        self.assertEqual(len(self.worktrees()), 1)

    def test_missing_executable_is_inconclusive(self) -> None:
        self.configure("ok")
        gates = json.loads((self.repo / ".verifystack" / "gates.json").read_text(encoding="utf-8"))
        gates["verdict"]["runner"]["argv"][0] = str(self.out / "no-such-verifier")
        self.write(".verifystack/gates.json", json.dumps(gates).encode("utf-8"))
        self.commit("broken runner")
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        self.assertEqual(self.verdict_doc()["runner"]["status"], "not-started")

    def test_tool_envelopes_end_to_end(self) -> None:
        cases = [
            ("claude-ok", "claude-json", [], "brief", 0, "ok"),
            ("claude-refused", "claude-json", [], "brief", 2, "refused"),
            ("agy-ok", "agy-json", [], "brief", 0, "ok"),
            ("codex", "codex-last-message", ["{last_message}"], "brief", 0, "ok"),
            ("grok-envelope", "grok-json", [], "brief", 2, "unparseable"),
            ("argv-prompt", "raw", ["{prompt}"], "none", 0, "ok"),
        ]
        for mode, kind, extra, stdin, rc, outcome in cases:
            with self.subTest(mode):
                self.configure(mode, extract=kind, extra_argv=extra, stdin=stdin)
                self.gate()
                proc = self.runner()
                self.assertEqual(proc.returncode, rc, self.out_text(proc))
                self.assertEqual(self.verdict_doc()["runner"]["outcome"], outcome)

    def test_staged_scope_runs_on_the_index_tree(self) -> None:
        self.configure("ok")
        self.write("src/rate.py", b"def rate(x):\n    return round(x, 3)\n")
        self.git("add", "src/rate.py")
        self.gate("--staged")
        proc = self.runner("--staged")
        self.assertEqual(proc.returncode, 0, self.out_text(proc))
        doc = self.verdict_doc(self.patch_id("--staged"))
        self.assertEqual(doc["scope"], "staged")
        self.assertEqual(doc["verdict"], "PASS", doc["verdict_reasons"])
        self.assertEqual(self.check("--staged").returncode, 0)

    def test_tier_below_required_is_inconclusive(self) -> None:
        self.configure("ok")
        self.gate()
        proc = self.runner(tier="light")
        doc = self.verdict_doc()
        if doc["required_tier"] == "light":
            self.skipTest("diff is light; nothing below it")
        self.assertEqual(proc.returncode, 2, self.out_text(proc))
        self.assertEqual(doc["verifier"]["tier"], "light")

    def test_edited_runner_stdout_makes_the_verdict_stale(self) -> None:
        self.configure("ok")
        self.gate()
        self.assertEqual(self.runner().returncode, 0)
        patch = self.patch_id()
        (self.repo / ".verifystack" / "run" / patch / "runner.stdout").write_bytes(b"{}")
        chk = self.check()
        self.assertEqual(chk.returncode, 2)
        self.assertIn("runner.stdout", self.out_text(chk))


class RunnerConfigTests(RunnerRepoCase):
    def test_missing_runner_is_a_config_error(self) -> None:
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 3)
        self.assertIn("verdict.runner is not configured", self.out_text(proc))

    def test_author_is_required(self) -> None:
        proc = self.vs("review", "--runner", "--base", "main")
        self.assertEqual(proc.returncode, 3)

    def test_invalid_configs(self) -> None:
        good = {"tool": "t", "argv": ["x"], "extract": "raw"}
        runner.parse_runner(good)
        bad = [
            None,
            [],
            dict(good, extra=1),
            dict(good, argv=[]),
            dict(good, argv=["x", "{diff}"]),
            dict(good, extract="regex"),
            dict(good, stdin="file"),
            dict(good, tiers={"max": {"model": "m"}}),
            dict(good, tiers={"high": {"effort": "low"}}),
            dict(good, timeout_seconds=0),
            dict(good, timeout_seconds=True),
        ]
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(verdict.ConfigError):
                    runner.parse_runner(raw)

    def test_placeholder_without_value_is_a_config_error(self) -> None:
        with self.assertRaises(verdict.ConfigError):
            runner.render_argv(["x", "--model={model}"], {"model": None})
        self.assertEqual(runner.render_argv(["python", "{worktree}"], {"worktree": "/w"}), [sys.executable, "/w"])

    def test_shipped_adapter_runners_parse(self) -> None:
        for tool in ("claude-code", "codex", "grok-build", "antigravity"):
            with self.subTest(tool):
                cfg = runner.parse_runner(json.loads((KIT_ROOT / "adapters" / tool / "runner.json").read_text("utf-8")))
                self.assertEqual(cfg.tool, tool)


class RunnerSchemaTests(RunnerRepoCase):
    """The runner gets a sanitized schema copy; the canonical schema and its validation stay."""

    def test_runner_copy_drops_annotations_only(self) -> None:
        from verifystack import findings, jsonschema_lite

        canonical_path = KIT_ROOT / "schemas" / "findings.schema.json"
        before = canonical_path.read_bytes()
        canonical = findings.load_schema(findings.SCHEMA_FILE)
        snapshot = json.dumps(canonical, sort_keys=True)
        copy = runner.runner_schema(canonical)
        self.assertEqual(json.dumps(canonical, sort_keys=True), snapshot)  # input not mutated
        self.assertEqual(canonical_path.read_bytes(), before)
        self.assertIn("$schema", canonical)
        for key in ("$schema", "$id", "$comment"):
            self.assertNotIn(key, json.dumps(copy))
        stripped = {k: v for k, v in canonical.items() if k not in ("$schema", "$id")}
        self.assertEqual(copy, stripped)
        good = {"schema": "verifystack/findings@1", "patch_id": "a" * 40,
                "verifier": {"tool": "t", "model": "m", "model_family": "f", "tier": "light"},
                "coverage": {"paths_reviewed": ["a.py"], "categories_checked": CATS},
                "findings": [], "summary": "s"}
        bad = dict(good, findings=[{"id": "F1", "status": "MAYBE"}])
        for schema in (canonical, copy):
            self.assertEqual(jsonschema_lite.validate(good, schema), [])
            self.assertNotEqual(jsonschema_lite.validate(bad, schema), [])

    def test_property_names_are_kept_and_2020_keywords_fail_closed(self) -> None:
        schema = {"$schema": "x", "type": "object", "properties": {"$id": {"type": "string", "$comment": "c"}},
                  "anyOf": [{"$id": "y", "required": ["$id"]}], "items": [{"$schema": "z"}]}
        self.assertEqual(runner.runner_schema(schema), {
            "type": "object", "properties": {"$id": {"type": "string"}},
            "anyOf": [{"required": ["$id"]}], "items": [{}]})
        for key in ("$defs", "prefixItems", "unevaluatedProperties"):
            with self.subTest(key), self.assertRaises(verdict.ConfigError):
                runner.runner_schema({"properties": {"a": {key: {}}}})

    def test_runner_receives_the_sanitized_copy(self) -> None:
        self.configure("schema-args", extra_argv=["{schema_json}", "{schema}"])
        self.gate()
        proc = self.runner()
        self.assertEqual(proc.returncode, 0, self.out_text(proc))
        self.assertEqual(self.verdict_doc()["runner"]["outcome"], "ok")

    def test_shipped_claude_runner_passes_the_schema_json(self) -> None:
        cfg = json.loads((KIT_ROOT / "adapters" / "claude-code" / "runner.json").read_text("utf-8"))
        argv = cfg["argv"]
        self.assertEqual(argv[argv.index("--json-schema") + 1], "{schema_json}")


class AdapterPermissionTests(unittest.TestCase):
    """The verifier may read with the shell and run tests and probes, inside the disposable worktree only."""

    def _argv(self, tool: str) -> List[str]:
        return json.loads((KIT_ROOT / "adapters" / tool / "runner.json").read_text("utf-8"))["argv"]

    def test_claude_allowlist_covers_reads_tests_and_probes_but_no_edits(self) -> None:
        argv = self._argv("claude-code")
        allowed = argv[argv.index("--allowedTools") + 1].split(",")
        for rule in ("Bash(cat *)", "Bash(ls *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)",
                     "Bash(git diff *)", "Bash(git log *)", "Bash(git show *)",
                     "Bash(python3 .verifystack/scripts/vs.py diff *)",
                     "Bash(python3 .verifystack/scripts/vs.py patch-id *)",
                     "Bash(python3 .verifystack/scripts/vs.py gate *)", "Bash(python3 *)"):
            self.assertIn(rule, allowed)
        self.assertNotIn("Bash", allowed)  # never an unrestricted shell
        self.assertFalse([r for r in allowed if r.startswith(("Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch"))])
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,Bash")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")

    def test_codex_writes_only_in_the_worktree(self) -> None:
        argv = self._argv("codex")
        self.assertEqual(argv[argv.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(argv[argv.index("-C") + 1], "{worktree}")


class ExtractorTests(unittest.TestCase):
    DOC = {"schema": "verifystack/findings@1", "patch_id": "a" * 40}

    def _x(self, kind: str, exit_code: Optional[int], stdout: Any, stderr: bytes = b"",
           last: Optional[bytes] = None) -> runner.Extraction:
        raw = stdout if isinstance(stdout, bytes) else json.dumps(stdout).encode("utf-8")
        return runner.extract(kind, exit_code, raw, stderr, last)

    def test_fail_closed_table(self) -> None:
        claude_ok = {"type": "result", "subtype": "success", "is_error": False, "structured_output": self.DOC}
        cases = [
            ("raw", 0, self.DOC, "ok"),
            ("raw", 0, b"{} {}", "unparseable"),
            ("raw", 0, b"[1]", "unparseable"),
            ("raw", 1, self.DOC, "error"),
            ("raw", None, self.DOC, "error"),
            ("raw", -9, self.DOC, "error"),
            ("claude-json", 0, claude_ok, "ok"),
            ("claude-json", 0, dict(claude_ok, is_error=True), "error"),
            ("claude-json", 0, dict(claude_ok, subtype="error_max_turns"), "error"),
            ("claude-json", 0, dict(claude_ok, permission_denials=[{"tool_name": "Write"}]), "denied"),
            ("claude-json", 0, {"type": "result", "subtype": "success", "is_error": False}, "refused"),
            ("claude-json", 0, dict(claude_ok, type="assistant"), "unparseable"),
            ("claude-json", 2, claude_ok, "error"),
            ("agy-json", 0, {"status": "SUCCESS", "structured_output": self.DOC}, "ok"),
            ("agy-json", 0, {"status": "denied", "structured_output": self.DOC}, "denied"),
            ("agy-json", 0, {"status": "WAITING"}, "denied"),
            ("agy-json", 0, {"status": "ERROR", "error": "x"}, "error"),
            ("agy-json", 0, {"status": "CANCELED"}, "error"),
            ("agy-json", 0, {"status": "SUCCESS", "response": "{}"}, "refused"),
            ("agy-json", 0, {"structured_output": self.DOC}, "error"),
            ("grok-json", 0, self.DOC, "ok"),
            ("grok-json", 0, {"result": json.dumps(self.DOC)}, "unparseable"),
            ("grok-json", 3, self.DOC, "error"),
            ("nope", 0, self.DOC, "unparseable"),
        ]
        for kind, code, out, expected in cases:
            with self.subTest(kind=kind, code=code, out=out):
                self.assertEqual(self._x(kind, code, out).outcome, expected)

    def test_agy_soft_denial_on_stderr(self) -> None:
        ext = self._x("agy-json", 0, {"status": "SUCCESS", "structured_output": self.DOC},
                      stderr=b"notice: run_command was denied (needs approval)")
        self.assertEqual(ext.outcome, "denied")

    def test_codex_last_message(self) -> None:
        self.assertEqual(self._x("codex-last-message", 0, b"", last=json.dumps(self.DOC).encode()).outcome, "ok")
        self.assertEqual(self._x("codex-last-message", 0, b"", last=None).outcome, "unparseable")
        self.assertEqual(self._x("codex-last-message", 0, b"", last=b"prose").outcome, "unparseable")
        self.assertEqual(self._x("codex-last-message", 1, b"", last=json.dumps(self.DOC).encode()).outcome, "error")


class StatusAndHookTests(RunnerRepoCase):
    def status(self, *args: str) -> Dict[str, Any]:
        proc = self.vs("status", "--json", *args)
        self.assertEqual(proc.returncode, 0, self.out_text(proc))
        return json.loads(proc.stdout)

    def test_status_states_and_always_exit_zero(self) -> None:
        self.assertEqual(self.status("--base", "main")["state"], "none")
        short = self.vs("status", "--short", "--base", "main")
        self.assertEqual(short.returncode, 0)
        self.assertIn("review --runner", short.stdout.decode("utf-8"))
        self.configure("ok")
        self.gate()
        self.assertEqual(self.runner().returncode, 0)
        st = self.status("--base", "main")
        self.assertEqual((st["state"], st["attested_by"]), ("pass", "vs"))
        self.write("src/rate.py", b"changed\n")
        self.commit("change")
        self.assertEqual(self.status("--base", "main")["state"], "none")
        self.assertEqual(self.vs("status", "--base", "no-such-ref").returncode, 0)
        self.assertEqual(self.status("--base", "no-such-ref")["state"], "unknown")
        self.git("checkout", "-q", "main")
        self.assertEqual(self.status("--base", "main")["state"], "empty")

    def test_stop_hook_script_is_non_blocking_by_default(self) -> None:
        script = KIT_ROOT / "adapters" / "stop_hook.py"
        for tool in ("claude-code", "codex", "grok-build", "antigravity"):
            with self.subTest(tool):
                proc = subprocess.run([sys.executable, str(script), "--tool", tool], cwd=str(self.repo),
                                      env=self.env, input=b"{}", capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                json.loads(proc.stdout)  # every tool gets valid JSON on stdout
                self.assertIn("no valid PASS", (proc.stdout + proc.stderr).decode("utf-8"))
        proc = subprocess.run([sys.executable, str(script), "--tool", "claude-code", "--block"], cwd=str(self.repo),
                              env=self.env, input=b"{}", capture_output=True)
        self.assertEqual(proc.returncode, 2)


class StopHookRenderTests(unittest.TestCase):
    NONE = {"state": "none", "patch_id": "a" * 40, "problems": ["no verdict"], "next": ["vs gate --full", "vs review --runner"]}
    PASS = {"state": "pass", "patch_id": "a" * 40}

    def test_render_per_tool(self) -> None:
        for tool in stop_hook.TOOLS:
            with self.subTest(tool):
                for state in (self.NONE, self.PASS):
                    out, _, code = stop_hook.render(tool, state, False, {})
                    self.assertEqual(code, 0)
                    data = json.loads(out) if out else {}
                    self.assertNotIn("followup_message", data)
                    self.assertNotIn("decision", data)
                out, _, code = stop_hook.render(tool, self.PASS, True, {})
                self.assertEqual(code, 0)
        self.assertEqual(stop_hook.render("claude-code", self.NONE, True, {})[2], 2)
        self.assertEqual(stop_hook.render("codex", self.NONE, True, {})[2], 2)
        self.assertEqual(stop_hook.render("claude-code", self.NONE, True, {"stop_hook_active": True})[2], 0)
        self.assertIn("followup_message", json.loads(stop_hook.render("grok-build", self.NONE, True, {})[0]))
        self.assertEqual(json.loads(stop_hook.render("antigravity", self.NONE, True, {})[0])["decision"], "continue")
        unknown = {"state": "unknown", "problems": ["x"]}
        self.assertEqual(stop_hook.render("claude-code", unknown, True, {})[2], 2)  # fail closed when opted in


class NextCommandsTests(unittest.TestCase):
    def test_hook_next_commands_name_the_runner(self) -> None:
        binding = patchid.Binding("range", "main", "a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hooks._print_verdict_next(binding, ["--base", "main"], [])
        text = buf.getvalue()
        self.assertIn("review --runner --base main --author-tool", text)
        self.assertIn("verdict record --from", text)


if __name__ == "__main__":
    unittest.main()
