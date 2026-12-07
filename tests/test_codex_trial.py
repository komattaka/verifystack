#!/usr/bin/env python3
"""The Codex trial repo builder and runner plumbing, with a fake `codex` on PATH.

The CLI-facing shapes (argv flags, a bare-JSON last-message file, exit 1 and empty stdout on a
spend cap, an unknown model or an unavailable effort) were recorded from codex-cli 0.167.0 on
2026-12-04 (adapters/codex/README.md); the fake reproduces them. No Codex CLI is ever called.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from test_verdict import CATS, KIT_ROOT  # noqa: E402

# Both adapters ship a trial_repo.py: load this one under its own module name.
_spec = importlib.util.spec_from_file_location("vs_codex_trial_repo", KIT_ROOT / "adapters" / "codex" / "trial_repo.py")
assert _spec is not None and _spec.loader is not None
trial_repo = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = trial_repo
_spec.loader.exec_module(trial_repo)

FAKE_CODEX = r'''#!%(py)s
import json, os, re, subprocess, sys
from pathlib import Path

args = sys.argv[1:]
Path(os.environ["CODEX_ARGV_LOG"]).write_text(json.dumps(args), encoding="utf-8")
assert args[0] == "exec" and args[-1] == "-"  # the brief comes in on stdin
prompt = sys.stdin.read()
if os.environ.get("CODEX_FAKE") == "spend-cap":  # recorded: exit 1, empty stdout, no last-message file
    sys.stderr.write("ERROR: You hit your spend cap set by the owner of your workspace. Ask an owner to increase your spend cap to continue.\n")
    sys.exit(1)
schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_text("utf-8"))
assert "$schema" not in schema and "$id" not in schema

def vs(kind):
    argv = re.search(r"`(python3 [^`]*? " + kind + r" [^`]*)`", prompt).group(1).split()
    argv[0] = sys.executable
    return argv

def out(argv):
    return subprocess.run(argv, capture_output=True, check=True).stdout.decode("utf-8")

pid = json.loads(out(vs("patch-id") + ["--json"]))["patch_id"]
diff = out(vs("diff"))
paths = sorted({l[6:] for l in diff.splitlines() if l.startswith(("+++ b/", "--- a/")) and l[6:] != "dev/null"})
doc = {"schema": "verifystack/findings@1", "patch_id": pid,
       "verifier": {"tool": "self-claimed", "model": "self-claimed", "model_family": "self", "tier": "light"},
       "coverage": {"paths_reviewed": paths, "categories_checked": %(cats)s},
       "findings": [], "summary": "fake review"}
text = json.dumps(doc, separators=(",", ":"))  # recorded: the last message is the bare JSON text, no newline
Path(args[args.index("--output-last-message") + 1]).write_text(text, encoding="utf-8")
sys.stdout.write(text)
''' % {"py": sys.executable, "cats": repr(CATS)}


class CodexTrialRepoTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def git(self, repo: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, check=True).stdout.decode("utf-8")

    def fake_env(self, repo: Path | None = None) -> dict:
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        if os.name == "nt":
            assert repo is not None
            codex_py = self.tmp / "fake_codex.py"
            codex_py.write_text(FAKE_CODEX, encoding="utf-8")
            gates_path = repo / ".verifystack" / "gates.json"
            gates_doc = json.loads(gates_path.read_text(encoding="utf-8"))
            gates_doc["verdict"]["runner"]["argv"] = [
                sys.executable, str(codex_py), *gates_doc["verdict"]["runner"]["argv"][1:]
            ]
            gates_path.write_text(json.dumps(gates_doc, indent=2) + "\n", encoding="utf-8")
            self.git(repo, "reset", "-q", "HEAD", "--", "calc", "tests")
            self.git(repo, "add", ".verifystack/gates.json")
            self.git(repo, "commit", "--amend", "--no-edit", "-q")
            self.git(repo, "add", "calc", "tests")
        else:
            codex = bindir / "codex"
            codex.write_text(FAKE_CODEX, encoding="utf-8")
            codex.chmod(0o755)
        return dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], CODEX_ARGV_LOG=str(self.tmp / "argv.json"))

    def vs(self, repo: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(repo / ".verifystack" / "scripts" / "vs.py"), *args],
                              cwd=str(repo), env=env, capture_output=True)

    def review(self, repo: Path, env: dict) -> subprocess.CompletedProcess:
        return self.vs(repo, env, "review", "--runner", "--author-tool", "claude-code", "--author-model", "x",
                       "--author-tier", "standard")

    def test_refuses_a_non_empty_directory(self) -> None:
        (self.tmp / "keep.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(SystemExit):
            trial_repo.build(self.tmp, False)

    def test_seeded_defect_is_staged_and_tests_still_pass(self) -> None:
        repo = self.tmp / "seeded"
        trial_repo.build(repo, True)
        self.assertIn("values.sort()", self.git(repo, "diff", "--cached"))
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=str(repo), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_clean_trial_end_to_end_with_a_fake_codex(self) -> None:
        repo = self.tmp / "clean"
        trial_repo.build(repo, False)
        for rel in (".codex/agents/verifystack-verifier.toml", ".codex/hooks.json", ".agents/skills"):
            self.assertTrue((repo / rel).exists(), rel)
        env = self.fake_env(repo)
        gate = self.vs(repo, env, "gate", "--full")
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        review = self.review(repo, env)
        self.assertEqual(review.returncode, 0, review.stdout + review.stderr)
        self.assertEqual(self.vs(repo, env, "verdict", "check").returncode, 0)
        argv = json.loads((self.tmp / "argv.json").read_text("utf-8"))
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.2-sol")  # two files exceed verdict.small: the standard tier
        self.assertEqual(argv[argv.index("-c") + 1], 'model_reasoning_effort="medium"')
        self.assertEqual(argv[argv.index("--sandbox") + 1], "workspace-write")
        verdicts = sorted((repo / ".verifystack" / "verdicts").glob("*.json"))
        doc = json.loads(verdicts[0].read_text("utf-8")) if verdicts else {}
        self.assertEqual(doc.get("verdict"), "PASS", doc)
        self.assertEqual(doc["verifier"]["attested_by"], "vs")
        self.assertEqual(doc["runner"]["outcome"], "ok")
        self.assertEqual(doc["verifier"]["model_family"], "gpt")

    def test_a_spend_cap_exit_is_inconclusive_never_pass(self) -> None:
        repo = self.tmp / "capped"
        trial_repo.build(repo, False)
        env = dict(self.fake_env(repo), CODEX_FAKE="spend-cap")
        self.assertEqual(self.vs(repo, env, "gate", "--full").returncode, 0)
        review = self.review(repo, env)
        self.assertEqual(review.returncode, 2, review.stdout + review.stderr)  # INCONCLUSIVE
        self.assertIn("runner exit 1", (review.stdout + review.stderr).decode("utf-8"))
        self.assertNotEqual(self.vs(repo, env, "verdict", "check").returncode, 0)
        verdicts = sorted((repo / ".verifystack" / "verdicts").glob("*.json"))
        doc = json.loads(verdicts[0].read_text("utf-8"))
        self.assertEqual((doc["verdict"], doc["runner"]["outcome"]), ("INCONCLUSIVE", "error"))


if __name__ == "__main__":
    unittest.main()
