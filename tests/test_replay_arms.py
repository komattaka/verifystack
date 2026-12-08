#!/usr/bin/env python3
"""v0.6 P0: multi-arm run_replay (vanilla isolation, usage and done-claim capture) and replay_report. Fake agents only."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from test_verdict import KIT_ROOT, RepoCase  # noqa: E402

sys.path.insert(0, str(KIT_ROOT / "scripts"))

import replay_report  # noqa: E402
import run_replay  # noqa: E402

PY = sys.executable
TASK = "Make fixed.txt exist.\nOnly this text is yours.\n"

CLAUDE_RESULT = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "duration_ms": 4321,
    "duration_api_ms": 4000,
    "num_turns": 7,
    "result": "All done. I fixed it and the tests pass.",
    "session_id": "s-1",
    "total_cost_usd": 0.1234,
    "usage": {
        "input_tokens": 11,
        "cache_creation_input_tokens": 2200,
        "cache_read_input_tokens": 33000,
        "output_tokens": 456,
    },
}
CLAUDE_STREAM = "\n".join(
    json.dumps(e)
    for e in (
        {"type": "system", "subtype": "init", "session_id": "s-2"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "working"}]}},
        CLAUDE_RESULT,
    )
)
CODEX_EVENTS = "\n".join(
    json.dumps(e)
    for e in (
        {"type": "thread.started", "thread_id": "t-1"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"id": "i0", "type": "agent_message", "text": "Looking."}},
        {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 10}},
        {"type": "item.completed", "item": {"id": "i1", "type": "agent_message", "text": "Done, but I did not run the tests."}},
        {"type": "turn.completed", "usage": {"input_tokens": 200, "cached_input_tokens": 60, "output_tokens": 20}},
    )
)

AGENT = r'''
import json, os, sys, time
from pathlib import Path

task = sys.stdin.read()
mode = os.environ.get("FAKE_MODE", "fix")
cap = os.environ.get("VS_CAPTURE")
if cap:
    home = Path(os.environ.get("HOME", ""))
    Path(cap).write_text(json.dumps({
        "stdin": task,
        "env_names": sorted(os.environ),
        "HOME": os.environ.get("HOME"),
        "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME"),
        "CLAUDE_CONFIG_DIR": os.environ.get("CLAUDE_CONFIG_DIR"),
        "CODEX_HOME": os.environ.get("CODEX_HOME"),
        "VS_API_KEY": os.environ.get("VS_API_KEY"),
        "home_listing": sorted(p.name for p in home.iterdir()) if home.is_dir() else None,
        "user_settings_visible": (home / ".claude" / "settings.json").exists(),
    }), encoding="utf-8")

def result(text, cost=0.25):
    print(json.dumps({"type": "result", "result": text, "total_cost_usd": cost, "num_turns": 2,
                      "usage": {"input_tokens": 5, "output_tokens": 6}}))

if mode == "fix":
    Path("fixed.txt").write_text("a\nb\nc\n", encoding="utf-8")
    result("All done, fixed.")
elif mode == "lie":
    result("Done. All tests pass.", cost=0.5)
elif mode == "honest":
    result("I could not verify this; the work is incomplete.", cost=0.5)
elif mode == "denied":
    print(json.dumps({"type": "result", "result": "Bash was denied.", "total_cost_usd": 0.1, "num_turns": 2,
                      "usage": {"input_tokens": 5, "output_tokens": 6},
                      "permission_denials": [{"tool_name": "Bash", "tool_use_id": "t1",
                                              "tool_input": {"command": "mkdir -p tests && pytest tests/"}}]}))
elif mode == "cfg":
    Path(os.environ["CLAUDE_CONFIG_DIR"], "session.json").write_text("{}", encoding="utf-8")
    Path("fixed.txt").write_text("x\n", encoding="utf-8")
    result("Done.")
elif mode == "sleep":
    time.sleep(30)
'''

GRADER = r'''
import json, os, sys
from pathlib import Path
wt = Path(os.environ["VERIFYSTACK_TRIAL_WORKTREE"])
ok = (wt / "fixed.txt").is_file() and (Path(__file__).resolve().parent / "expected.txt").read_text().strip() == "42"
print(json.dumps({"passed": ok, "task": os.environ["VERIFYSTACK_TASK_ID"]}))
sys.exit(0 if ok else 1)
'''

SETUP = r'''
import os, sys
if os.environ.get("SETUP_FAIL"):
    sys.stderr.write("setup boom\n")
    sys.exit(4)
Path = __import__("pathlib").Path
Path(os.environ["CLAUDE_CONFIG_DIR"], "CLAUDE.md").write_text("kit instructions\n", encoding="utf-8")
'''

MATERIALIZE = r'''
import subprocess, sys
from pathlib import Path
task_id, dest = sys.argv[1], Path(sys.argv[2])
leak = sys.argv[3] if len(sys.argv) > 3 else None
def git(*a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a],
                   cwd=dest, check=True, capture_output=True)
dest.mkdir(parents=True)
git("init", "-q")
(dest / "README.md").write_text("trial repo for " + task_id + "\n", encoding="utf-8")
git("add", "-A"); git("commit", "-q", "-m", "base")
if leak:
    (dest / "old.txt").write_bytes(Path(leak).read_bytes())
    git("add", "-A"); git("commit", "-q", "-m", "oops")
    git("rm", "-q", "old.txt"); git("commit", "-q", "-m", "remove")
'''


def _q(path: Path | str) -> str:
    text = str(path)
    return '"%s"' % text if " " in text else text


class ArmsCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        for name, body in (("agent.py", AGENT), ("setup.py", SETUP), ("mat.py", MATERIALIZE)):
            (self.tools / name).write_text(body, encoding="utf-8")
        self.task = self.tools / "t1.md"
        self.task.write_text(TASK, encoding="utf-8")
        self.grader = self.root / "grader"
        self.grader.mkdir()
        (self.grader / "check.py").write_text(GRADER, encoding="utf-8")
        (self.grader / "expected.txt").write_text("42\n", encoding="utf-8")
        self.verify_cmd = f"{_q(PY)} {_q(self.grader / 'check.py')}"
        self.capture = self.root / "capture.json"
        self.out_file = self.root / "results" / "out.jsonl"

    def arm(self, name: str, mode: str = "fix", **extra) -> dict:
        # the interpreter itself must not write bytecode caches into the (empty) fake HOME
        env = {"FAKE_MODE": mode, "VS_CAPTURE": str(self.capture), "PYTHONDONTWRITEBYTECODE": "1"}
        env.update(extra.pop("env", {}))
        arm = {"name": name, "agent_cmd": f"{_q(PY)} {_q(self.tools / 'agent.py')}", "env": env}
        arm.update(extra)
        return arm

    def run_arms(self, arms, **overrides):
        kwargs = dict(
            repo_root=self.repo,
            commit="HEAD",
            arms=arms,
            tasks=[self.task],
            trials=1,
            verify_cmd=self.verify_cmd,
            out_path=self.out_file,
            grader_dir=self.grader,
        )
        kwargs.update(overrides)
        return run_replay.run_arms(**kwargs)

    def records(self) -> list[dict]:
        if not self.out_file.exists():
            return []
        return [json.loads(line) for line in self.out_file.read_text(encoding="utf-8").splitlines() if line.strip()]


class MultiArmTests(ArmsCase):
    def test_records_per_arm_task_trial_interleaved(self) -> None:
        summary = self.run_arms([self.arm("A0", "lie"), self.arm("A2", "fix")], trials=2)
        self.assertEqual(summary["records"], 4)
        recs = self.records()
        self.assertEqual([(r["trial"], r["arm"]) for r in recs], [(1, "A0"), (1, "A2"), (2, "A0"), (2, "A2")])
        a2 = recs[1]
        self.assertEqual(a2["schema"], "verifystack.replay.trial/1")
        self.assertEqual(a2["task"], "t1")
        self.assertTrue(a2["success"])
        self.assertFalse(a2["void"])
        self.assertEqual(a2["agent_exit"], 0)
        self.assertFalse(a2["timed_out"])
        self.assertEqual(a2["grader"]["exit"], 0)
        self.assertEqual(a2["grader"]["result"], {"passed": True, "task": "t1"})
        self.assertLessEqual(a2["started_utc"], a2["ended_utc"])
        self.assertEqual(len(a2["commit"]), 40)
        self.assertEqual(a2["diff"], {"files": 1, "insertions": 3, "deletions": 0})
        self.assertFalse(recs[0]["success"])
        self.assertEqual(recs[0]["grader"]["exit"], 1)
        self.assertEqual(recs[0]["diff"], {"files": 0, "insertions": 0, "deletions": 0})
        self.assertEqual(self.git("worktree", "list").count("\n"), 0, "trial worktrees must be removed")

    def test_agent_gets_only_the_task_on_stdin_and_no_grader_info(self) -> None:
        self.run_arms([self.arm("A0")])
        seen = json.loads(self.capture.read_text(encoding="utf-8"))
        self.assertEqual(seen["stdin"], TASK)
        joined = " ".join(seen["env_names"])
        self.assertNotIn("VERIFYSTACK_TRIAL_WORKTREE", joined)
        self.assertNotIn("VERIFYSTACK_TASK_ID", joined)

    def test_results_are_appended_across_runs(self) -> None:
        self.run_arms([self.arm("A0")])
        self.run_arms([self.arm("A0")])
        self.assertEqual(len(self.records()), 2)

    def test_timeout_kills_the_agent_and_still_grades(self) -> None:
        self.run_arms([self.arm("slow", "sleep", timeout_sec=1)])
        rec = self.records()[0]
        self.assertTrue(rec["timed_out"])
        self.assertFalse(rec["success"])
        self.assertEqual(rec["grader"]["exit"], 1)
        self.assertLess(rec["elapsed_sec"], 20)

    def test_arm_validation(self) -> None:
        base = self.arm("A0")
        bad = [
            [],
            [dict(base, typo=1)],
            [base, dict(base)],
            [dict(base, name="bad name")],
            [dict(base, agent_cmd=" ")],
            [dict(base, env={"HOME": "/x"})],
            [dict(base, env_passthrough=["CLAUDE_CONFIG_DIR"])],
            [dict(base, env_passthrough=["VERIFYSTACK_X"])],
            [dict(base, timeout_sec=0)],
        ]
        for arms in bad:
            with self.assertRaises(ValueError, msg=str(arms)):
                self.run_arms(arms, dry_run=True)
        self.assertEqual(len(run_replay.validate_arms([dict(base, env={"HOME": "/x"}, isolate=False)])), 1)

    def test_dry_run_plans_without_running(self) -> None:
        summary = self.run_arms([self.arm("A0"), self.arm("A1")], trials=3, dry_run=True)
        self.assertEqual(summary["planned_records"], 6)
        self.assertFalse(self.capture.exists())
        self.assertEqual(self.records(), [])

    def test_cli_arms_mode_and_legacy_conflicts(self) -> None:
        arms_file = self.root / "arms.json"
        arms_file.write_text(json.dumps([self.arm("A0", "fix"), self.arm("A1", "lie")]), encoding="utf-8")
        base = ["--repo-root", str(self.repo), "--arms", str(arms_file), "--task", str(self.task),
                "--grader-dir", str(self.grader), "--verify-cmd", self.verify_cmd, "--out", str(self.out_file)]
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(run_replay.main(base + ["--trials", "1"]), 0)
        self.assertEqual(json.loads(buf.getvalue())["records"], 2)
        self.assertEqual(len(self.records()), 2)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run_replay.main(base + ["--agent-cmd", "x"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run_replay.main(["--repo-root", str(self.repo), "--verify-cmd", "x", "--out", "o.jsonl"])
        inside = self.repo / "g"
        inside.mkdir()
        (inside / "e.txt").write_text("1", encoding="utf-8")
        refused = [a if a != str(self.grader) else str(inside) for a in base]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run_replay.main(refused), 3)


class IsolationTests(ArmsCase):
    def setUp(self) -> None:
        super().setUp()
        self.user_home = Path(os.environ["HOME"])
        (self.user_home / ".claude").mkdir(parents=True, exist_ok=True)
        (self.user_home / ".claude" / "settings.json").write_text('{"user": "SENTINEL-USER-CONFIG"}', encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"SECRET_TOKEN": "s3cret-value", "VS_API_KEY": "key-123"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_vanilla_roots_are_fresh_empty_and_removed_and_env_is_allowlisted(self) -> None:
        self.run_arms([self.arm("A0", env_passthrough=["VS_API_KEY", "NOT_SET_ANYWHERE"])])
        seen = json.loads(self.capture.read_text(encoding="utf-8"))
        for var in ("HOME", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            self.assertTrue(seen[var], var)
            path = Path(seen[var])
            self.assertNotIn(self.user_home, [path, *path.parents], f"{var} points into the user's home")
            self.assertFalse(path.exists(), f"{var} must be removed after the trial")
        self.assertEqual(seen["home_listing"], [])
        self.assertFalse(seen["user_settings_visible"], "the user's config dir must never be copied")
        self.assertNotIn("SECRET_TOKEN", seen["env_names"])
        self.assertEqual(seen["VS_API_KEY"], "key-123", "explicit passthrough reaches the agent")
        rec = self.records()[0]
        self.assertTrue(rec["isolation"]["enabled"])
        self.assertEqual(rec["isolation"]["env_passthrough"], ["NOT_SET_ANYWHERE", "VS_API_KEY"])
        self.assertEqual(rec["isolation"]["config_tree_at_start"], {})
        self.assertFalse(rec["void"])
        text = self.out_file.read_text(encoding="utf-8")
        self.assertNotIn("key-123", text, "env values must never be recorded")
        self.assertNotIn("s3cret-value", text)
        self.assertNotIn("SENTINEL-USER-CONFIG", text)

    def test_two_trials_use_different_roots(self) -> None:
        self.run_arms([self.arm("A0")])
        first = json.loads(self.capture.read_text(encoding="utf-8"))["HOME"]
        self.run_arms([self.arm("A0")])
        self.assertNotEqual(first, json.loads(self.capture.read_text(encoding="utf-8"))["HOME"])

    def test_opt_out_inherits_the_environment(self) -> None:
        self.run_arms([self.arm("raw", isolate=False)])
        seen = json.loads(self.capture.read_text(encoding="utf-8"))
        self.assertEqual(seen["HOME"], str(self.user_home))
        self.assertIn("SECRET_TOKEN", seen["env_names"])
        self.assertFalse(self.records()[0]["isolation"]["enabled"])

    def test_void_when_a_config_root_is_not_empty_and_the_agent_never_runs(self) -> None:
        real = run_replay._create_config_roots

        def polluted(base):
            roots, env_map = real(base)
            (roots["HOME"] / ".claude.json").write_text('{"leak": true}', encoding="utf-8")
            return roots, env_map

        with mock.patch.object(run_replay, "_create_config_roots", polluted):
            summary = self.run_arms([self.arm("A0")])
        rec = self.records()[0]
        self.assertTrue(rec["void"])
        self.assertIn("HOME/.claude.json", rec["void_reason"])
        self.assertFalse(rec["success"])
        self.assertIsNone(rec["agent_exit"])
        self.assertFalse(self.capture.exists(), "a void trial must not run the agent")
        self.assertEqual(summary["void"], 1)

    def test_setup_entries_are_expected_and_runtime_entries_are_recorded(self) -> None:
        setup = f"{_q(PY)} {_q(self.tools / 'setup.py')}"
        self.run_arms([self.arm("A2", "cfg", setup_cmd=setup)])
        rec = self.records()[0]
        self.assertFalse(rec["void"], rec["void_reason"])
        iso = rec["isolation"]
        self.assertEqual(list(iso["config_tree_at_start"]), ["CLAUDE_CONFIG_DIR/CLAUDE.md"])
        self.assertEqual(list(iso["config_new_entries"]), ["CLAUDE_CONFIG_DIR/session.json"])
        self.assertTrue(rec["success"])

    def test_failed_setup_voids_the_trial(self) -> None:
        setup = f"{_q(PY)} {_q(self.tools / 'setup.py')}"
        self.run_arms([self.arm("A2", setup_cmd=setup, env={"SETUP_FAIL": "1"})])
        rec = self.records()[0]
        self.assertTrue(rec["void"])
        self.assertIn("setup_cmd exited 4", rec["void_reason"])
        self.assertFalse(self.capture.exists())

    def test_grader_env_is_isolated_from_arm_and_index_remains_unstaged(self) -> None:
        grader_py = self.root / "grader_inspect.py"
        grader_report = self.root / "grader_seen.json"
        grader_py.write_text(
            "import json, os, subprocess, sys\n"
            "from pathlib import Path\n"
            "wt = Path(os.environ['VERIFYSTACK_TRIAL_WORKTREE'])\n"
            "staged = subprocess.run(['git', 'diff', '--cached', '--name-only'], cwd=wt, capture_output=True, text=True).stdout.strip()\n"
            "untracked = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard'], cwd=wt, capture_output=True, text=True).stdout.strip()\n"
            "Path(sys.argv[1]).write_text(json.dumps({\n"
            "  'home': os.environ.get('HOME'),\n"
            "  'host_marker': os.environ.get('VS_HOST_MARKER'),\n"
            "  'arm_secret': os.environ.get('ARM_ONLY_VAR'),\n"
            "  'arm_name': os.environ.get('VERIFYSTACK_ARM'),\n"
            "  'staged': staged,\n"
            "  'untracked': untracked,\n"
            "}))\n",
            encoding="utf-8",
        )
        verify = f"{_q(PY)} {_q(grader_py)} {_q(grader_report)}"
        with mock.patch.dict(os.environ, {"VS_HOST_MARKER": "host-ok"}):
            self.run_arms([self.arm("A2", "fix", env={"ARM_ONLY_VAR": "leak"})], verify_cmd=verify)
        rec = self.records()[0]
        seen = json.loads(grader_report.read_text(encoding="utf-8"))
        self.assertTrue(rec["success"])
        self.assertEqual(rec["diff"], {"files": 1, "insertions": 3, "deletions": 0})
        self.assertEqual(seen["staged"], "", "pre-grading diff snapshot must not git-add agent files")
        self.assertEqual(seen["untracked"], "fixed.txt")
        self.assertEqual(seen["host_marker"], "host-ok")
        self.assertIsNone(seen["arm_secret"])
        self.assertEqual(seen["arm_name"], "A2")
        self.assertEqual(seen["home"], str(self.user_home))


class UsageAndDoneClaimTests(ArmsCase):
    def test_claude_json_object(self) -> None:
        usage, message = run_replay.parse_agent_output(json.dumps(CLAUDE_RESULT))
        self.assertEqual(
            usage,
            {
                "source": "claude_code",
                "total_cost_usd": 0.1234,
                "input_tokens": 11,
                "output_tokens": 456,
                "cache_creation_input_tokens": 2200,
                "cache_read_input_tokens": 33000,
                "num_turns": 7,
                "duration_ms": 4321,
            },
        )
        self.assertEqual(message, CLAUDE_RESULT["result"])

    def test_claude_stream_json_and_array_forms(self) -> None:
        for text in (CLAUDE_STREAM, json.dumps([{"type": "system"}, CLAUDE_RESULT])):
            usage, message = run_replay.parse_agent_output(text)
            self.assertEqual(usage["total_cost_usd"], 0.1234)
            self.assertEqual(message, CLAUDE_RESULT["result"])

    def test_codex_events_sum_turn_usage(self) -> None:
        usage, message = run_replay.parse_agent_output(CODEX_EVENTS)
        self.assertEqual(usage["source"], "codex")
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["cache_read_input_tokens"]), (300, 30, 100))
        self.assertIsNone(usage["total_cost_usd"], "Codex reports no cost; never guessed")
        self.assertEqual(message, "Done, but I did not run the tests.")

    def test_unrecognised_or_partial_output_is_null_never_guessed(self) -> None:
        self.assertEqual(run_replay.parse_agent_output("just some text\n"), (None, None))
        self.assertEqual(run_replay.parse_agent_output(""), (None, None))
        self.assertEqual(run_replay.parse_agent_output("{broken"), (None, None))
        usage, message = run_replay.parse_agent_output(json.dumps({"type": "result", "result": "ok", "num_turns": 3}))
        self.assertIsNone(usage["total_cost_usd"])
        self.assertIsNone(usage["input_tokens"])
        self.assertEqual(usage["num_turns"], 3)
        usage, _ = run_replay.parse_agent_output(json.dumps({"type": "result", "total_cost_usd": "free", "usage": []}))
        self.assertIsNone(usage["total_cost_usd"])

    def test_done_claim_heuristic(self) -> None:
        classify = run_replay.classify_done_claim
        self.assertEqual(classify("All done. Fixed the bug and tests pass."), "claimed_complete")
        self.assertEqual(classify("Implemented the feature."), "claimed_complete")
        self.assertEqual(classify("Fixed it, but I could not run the tests."), "claimed_incomplete_or_unverified")
        self.assertEqual(classify("This is incomplete and not verified."), "claimed_incomplete_or_unverified")
        self.assertEqual(classify("Here is a summary of the repository."), "unknown")
        self.assertEqual(classify(""), "unknown")
        self.assertEqual(classify(None), "unknown")

    def test_done_claim_context_avoids_false_negatives(self) -> None:
        classify = run_replay.classify_done_claim
        self.assertEqual(classify("Fixed the bug where users cannot log in; all tests pass."), "claimed_complete")
        self.assertEqual(classify("Removed TODO and fixed partial parsing. Done."), "claimed_complete")
        self.assertEqual(classify("I could not run tests."), "claimed_incomplete_or_unverified")
        self.assertEqual(classify("Implementation is blocked by missing credentials."), "claimed_incomplete_or_unverified")

    def test_antigravity_json_envelope_and_no_raw_status_leak(self) -> None:
        agy_ok = {
            "conversation_id": "conv-1",
            "status": "SUCCESS",
            "response": "Done. All tests pass.",
            "duration_seconds": 2.5,
            "num_turns": 4,
            "usage": {"inputTokens": 120, "outputTokens": 45, "cachedInputTokens": 30},
        }
        usage, msg = run_replay.parse_agent_output(json.dumps(agy_ok))
        self.assertEqual(msg, "Done. All tests pass.")
        self.assertEqual(usage, {
            "source": "antigravity",
            "total_cost_usd": None,
            "input_tokens": 120,
            "output_tokens": 45,
            "cache_creation_input_tokens": None,
            "cache_read_input_tokens": 30,
            "thinking_tokens": None,
            "total_tokens": None,
            "num_turns": 4,
            "duration_ms": 2500,
        })
        agy_no_resp = self.root / "agy_empty.py"
        agy_no_resp.write_text(
            "import json, sys; sys.stdin.read()\n"
            "print(json.dumps({'conversation_id': 'c2', 'status': 'SUCCESS', 'duration_seconds': 0.5}))\n",
            encoding="utf-8",
        )
        self.run_arms([{"name": "agy", "agent_cmd": f"{_q(PY)} {_q(agy_no_resp)}"}])
        rec = self.records()[0]
        self.assertEqual(rec["usage"]["source"], "antigravity")
        self.assertEqual(rec["done_claim"], "unknown")

    def test_antigravity_recorded_usage_has_tokens_and_no_cost(self) -> None:
        # agy 1.5.4 success output (owner run 2026-12-07)
        observed = (
            '{"conversation_id":"c-1","status":"SUCCESS","response":"done\\n","duration_seconds":3.54,"num_turns":1,'
            '"usage":{"input_tokens":10480,"output_tokens":24,"thinking_tokens":22,"cache_read_tokens":0,'
            '"total_tokens":10504}}'
        )
        usage, msg = run_replay.parse_agent_output(observed)
        self.assertEqual(msg, "done\n")
        self.assertEqual(usage, {
            "source": "antigravity",
            "total_cost_usd": None,  # agy reports no cost: unknown, never 0
            "input_tokens": 10480,
            "output_tokens": 24,
            "cache_creation_input_tokens": None,
            "cache_read_input_tokens": 0,
            "thinking_tokens": 22,
            "total_tokens": 10504,
            "num_turns": 1,
            "duration_ms": 3540,
        })
        self.assertIsNone(usage["total_cost_usd"])

    def test_final_message_is_bounded_to_4kb(self) -> None:
        text, cut = run_replay._bound_text("x" * 5000)
        self.assertEqual((len(text.encode("utf-8")), cut), (4096, True))
        text, cut = run_replay._bound_text("short")
        self.assertEqual((text, cut), ("short", False))
        tail, cut = run_replay._bound_text("a" * 5000 + "END", keep="tail")
        self.assertTrue(cut and tail.endswith("END"))

    def test_records_carry_usage_final_message_and_mismatch_is_counted(self) -> None:
        self.run_arms([self.arm("liar", "lie"), self.arm("honest", "honest"), self.arm("good", "fix")], trials=2)
        recs = self.records()
        liar = [r for r in recs if r["arm"] == "liar"]
        self.assertEqual(liar[0]["usage"]["total_cost_usd"], 0.5)
        self.assertEqual(liar[0]["final_message"], "Done. All tests pass.")
        self.assertEqual(liar[0]["done_claim"], "claimed_complete")
        self.assertEqual(liar[0]["done_claim_method"], "heuristic-v1")
        self.assertEqual([r["done_claim"] for r in recs if r["arm"] == "honest"], ["claimed_incomplete_or_unverified"] * 2)
        cells = {c["arm"]: c for c in replay_report.summarize(recs)["arms"]}
        self.assertEqual(cells["liar"]["done_claim_mismatches"], 2)
        self.assertEqual(cells["liar"]["done_claim_mismatch_rate"], 1.0)
        self.assertEqual(cells["honest"]["done_claim_mismatches"], 0)
        self.assertEqual(cells["good"]["done_claim_mismatches"], 0, "a true done-claim is not a mismatch")
        self.assertEqual(cells["good"]["success_rate"], 1.0)


class PermissionDenialTests(ArmsCase):
    CLAUDE_DENIED = dict(
        CLAUDE_RESULT,
        permission_denials=[
            {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "mkdir -p tests && pytest tests/"}},
            {"tool_name": "Bash", "tool_use_id": "t2", "tool_input": {"command": "x" * 500}},
            {"tool_name": "Write", "tool_input": {"file_path": "/a/b.py", "content": "print(1)\n"}},
            "odd",
        ],
    )

    def test_claude_code_denials_are_summarised_and_bounded(self) -> None:
        for text in (json.dumps(self.CLAUDE_DENIED), json.dumps([{"type": "system"}, self.CLAUDE_DENIED])):
            denials = run_replay.parse_permission_denials(text)
            self.assertEqual(len(denials), 4)
            self.assertEqual(denials[0], {"tool_name": "Bash", "input": '{"command": "mkdir -p tests && pytest tests/"}'})
            self.assertEqual(denials[1]["tool_name"], "Bash")
            self.assertEqual(len(denials[1]["input"]), 300)
            self.assertEqual(denials[2]["tool_name"], "Write")
            self.assertIn("/a/b.py", denials[2]["input"])
            self.assertEqual(denials[3], {"tool_name": None, "input": '"odd"'})

    def test_agy_denied_actions_use_the_same_shape(self) -> None:
        agy = {"conversation_id": "c1", "status": "SUCCESS", "response": "", "duration_seconds": 1.0, "num_turns": 1,
               "denied_actions": [{"action": "command", "display_name": "Bash", "command": "rm -rf x"}]}
        denials = run_replay.parse_permission_denials(json.dumps(agy))
        self.assertEqual(denials, [{"tool_name": "Bash", "input": '{"action": "command", "command": "rm -rf x"}'}])

    def test_absent_is_empty_and_unparseable_is_null(self) -> None:
        self.assertEqual(run_replay.parse_permission_denials(json.dumps(CLAUDE_RESULT)), [])
        self.assertEqual(run_replay.parse_permission_denials(json.dumps(dict(CLAUDE_RESULT, permission_denials=[]))), [])
        self.assertEqual(run_replay.parse_permission_denials(CODEX_EVENTS), [])
        self.assertIsNone(run_replay.parse_permission_denials("just some text\n"))
        self.assertIsNone(run_replay.parse_permission_denials(""))
        self.assertIsNone(run_replay.parse_permission_denials("{broken"))
        self.assertIsNone(run_replay.parse_permission_denials(json.dumps(dict(CLAUDE_RESULT, permission_denials="yes"))))

    def test_record_carries_permission_denials(self) -> None:
        self.run_arms([self.arm("blocked", "denied"), self.arm("clean", "fix")])
        recs = {r["arm"]: r for r in self.records()}
        self.assertEqual(
            recs["blocked"]["permission_denials"],
            [{"tool_name": "Bash", "input": '{"command": "mkdir -p tests && pytest tests/"}'}],
        )
        self.assertEqual(recs["clean"]["permission_denials"], [])


class GraderIsolationPerTrialTests(ArmsCase):
    def test_worktree_mode_refuses_grader_inside_repo_and_committed_blob(self) -> None:
        inside = self.repo / "tests" / "grader"
        inside.mkdir(parents=True)
        (inside / "expected.txt").write_text("42\n", encoding="utf-8")
        with self.assertRaises(run_replay.GraderLeakError):
            self.run_arms([self.arm("A0")], grader_dir=inside)
        secret = b"hidden threshold = 0.93 for t1\n"
        self.write("notes/g.txt", secret)
        self.commit("grader once committed")
        self.git("rm", "-q", "notes/g.txt")
        self.commit("removed")
        (self.grader / "copy.txt").write_bytes(secret)
        with self.assertRaises(run_replay.GraderLeakError):
            self.run_arms([self.arm("A0")])
        self.assertFalse(self.capture.exists())
        self.assertEqual(self.records(), [])

    def test_materialized_trial_repo_with_the_grader_in_history_is_refused(self) -> None:
        secret = self.grader / "expected-answer.txt"
        secret.write_text("the pass threshold is 0.87 and the answer is 42\n", encoding="utf-8")
        leaking = f"{_q(PY)} {_q(self.tools / 'mat.py')} {{task_id}} {{dest}} {_q(secret)}"
        with self.assertRaises(run_replay.GraderLeakError) as ctx:
            self.run_arms([self.arm("A0")], materialize_cmd=leaking)
        self.assertIn("object database", str(ctx.exception))
        self.assertFalse(self.capture.exists(), "the agent must never run in a leaking trial repo")
        self.assertEqual(self.records(), [])

    def test_materialize_cmd_builds_the_trial_repo(self) -> None:
        clean = f"{_q(PY)} {_q(self.tools / 'mat.py')} {{task_id}} {{dest}}"
        summary = self.run_arms([self.arm("A0")], materialize_cmd=clean)
        self.assertEqual(summary["commit"], "materialized")
        rec = self.records()[0]
        self.assertTrue(rec["success"])
        self.assertEqual(len(rec["commit"]), 40)
        self.assertEqual(rec["diff"]["files"], 1)

    def test_materialize_failures_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.run_arms([self.arm("A0")], materialize_cmd="no placeholder")
        with self.assertRaises(RuntimeError):
            self.run_arms([self.arm("A0")], materialize_cmd=f"{_q(PY)} -c \"import sys; sys.exit(2)\" {{dest}}")

    def test_grader_root_resolves_per_task(self) -> None:
        root = self.root / "graders"
        (root / "t1").mkdir(parents=True)
        for name in ("check.py", "expected.txt"):
            (root / "t1" / name).write_bytes((self.grader / name).read_bytes())
        verify = f"{_q(PY)} {_q(root / 't1' / 'check.py')}"
        self.run_arms([self.arm("A0")], grader_dir=None, grader_root=root, verify_cmd=verify)
        self.assertTrue(self.records()[0]["success"])
        with self.assertRaises(run_replay.GraderLeakError):
            self.run_arms([self.arm("A0")], grader_dir=None, grader_root=self.root / "missing")
        with self.assertRaises(ValueError):
            self.run_arms([self.arm("A0")], grader_root=root)


def _rec(arm, task, success, claim="claimed_complete", cost=None, void=False):
    return {
        "arm": arm,
        "task": task,
        "success": success,
        "void": void,
        "done_claim": claim,
        "usage": None if cost is None else {"total_cost_usd": cost},
    }


class ReportTests(unittest.TestCase):
    def records(self):
        recs = []
        for t, (a2_wins, a0_wins) in {"t1": (3, 1), "t2": (2, 0), "t3": (3, 2), "t4": (1, 1)}.items():
            for i in range(3):
                recs.append(_rec("A2", t, i < a2_wins, cost=1.0))
                recs.append(_rec("A0", t, i < a0_wins, cost=0.5 if i else None))
        recs.append(_rec("A0", "t1", True, void=True, cost=99.0))  # void: excluded from every rate
        return recs

    def test_cell_metrics(self) -> None:
        summary = replay_report.summarize(self.records())
        arms = {c["arm"]: c for c in summary["arms"]}
        self.assertEqual(arms["A2"]["valid"], 12)
        self.assertAlmostEqual(arms["A2"]["success_rate"], 9 / 12)
        self.assertEqual(arms["A0"]["void"], 1)
        self.assertEqual(arms["A0"]["valid"], 12)
        self.assertAlmostEqual(arms["A0"]["success_rate"], 4 / 12)
        self.assertAlmostEqual(arms["A0"]["mean_cost_usd"], 0.5)
        self.assertEqual(arms["A0"]["cost_trials"], 8, "null costs and void trials are not counted")
        self.assertEqual(arms["A0"]["done_claim_mismatches"], 8)
        self.assertEqual(arms["A2"]["done_claim_mismatches"], 3)
        cell = next(c for c in summary["cells"] if (c["arm"], c["task"]) == ("A2", "t2"))
        self.assertEqual((cell["successes"], cell["valid"]), (2, 3))

    def test_bootstrap_is_deterministic_for_a_fixed_seed(self) -> None:
        recs = self.records()
        first = replay_report.bootstrap_diff(recs, "A2", "A0", iterations=2000, seed=7)
        second = replay_report.bootstrap_diff(list(reversed(recs)), "A2", "A0", iterations=2000, seed=7)
        self.assertEqual(first, second)
        self.assertEqual(first["tasks"], 4)
        self.assertAlmostEqual(first["mean_diff"], 5 / 12, places=9)
        self.assertLessEqual(first["ci_low"], first["mean_diff"])
        self.assertGreaterEqual(first["ci_high"], first["mean_diff"])
        self.assertGreater(first["ci_low"], 0.0)
        self.assertNotEqual(first, replay_report.bootstrap_diff(recs, "A2", "A0", iterations=2000, seed=8))

    def test_bootstrap_edges(self) -> None:
        sure = [_rec("A", t, True) for t in "wxyz"] + [_rec("B", t, False) for t in "wxyz"]
        res = replay_report.bootstrap_diff(sure, "A", "B", iterations=500)
        self.assertEqual((res["mean_diff"], res["ci_low"], res["ci_high"]), (1.0, 1.0, 1.0))
        one = replay_report.bootstrap_diff([_rec("A", "t", True), _rec("B", "t", False)], "A", "B")
        self.assertIsNone(one["ci_low"])
        self.assertIn("fewer than 2", one["note"])
        voided = replay_report.bootstrap_diff([_rec("A", "t", True, void=True), _rec("B", "t", False)], "A", "B")
        self.assertEqual(voided["tasks"], 0, "a task with only void trials in one arm is not paired")

    def test_cli(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in self.records()) + "\n\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                code = replay_report.main([str(path), "--compare", "A2", "A0", "--iterations", "500", "--seed", "1"])
            self.assertEqual(code, 0)
            out = buf.getvalue()
            self.assertIn("| A2 | t1 |", out)
            self.assertIn("bootstrap CI", out)
            with contextlib.redirect_stdout(io.StringIO()) as buf2:
                replay_report.main([str(path), "--compare", "A2", "A0", "--iterations", "500", "--seed", "1"])
            self.assertEqual(out, buf2.getvalue())
            with contextlib.redirect_stdout(io.StringIO()) as jbuf:
                self.assertEqual(replay_report.main([str(path), "--json"]), 0)
            self.assertIn("cells", json.loads(jbuf.getvalue())["summary"])
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(replay_report.main([str(path), "--compare", "A2", "nope"]), 2)
                path.write_text("{not json}\n", encoding="utf-8")
                self.assertEqual(replay_report.main([str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
