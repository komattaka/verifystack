#!/usr/bin/env python3
"""
Minimal Offline Multi-Trial Replay Runner for `trace-eval` Mode B (stdlib only).

Executes N independent trials against a pinned Git commit inside clean detached
`git worktree` checkouts with zero cross-trial state leakage, scores each trial
mechanically via `--verify-cmd`, and computes `pass@1` and `pass^k`.

Grader isolation (design v0.5 §3.8): with `--grader-dir` and `--task`, the agent under
test receives ONLY the task text on stdin. The grader (verify command, expected outputs,
thresholds) lives outside the repository, runs after the agent exits with
`cwd=<grader-dir>`, and finds the trial checkout in `VERIFYSTACK_TRIAL_WORKTREE`. The run
is refused (fail closed) when the grader directory is inside the repository or shares its
git directory, or when any grader file's blob already exists in the repository's object
database (a grader that was ever committed). Honest limit: a tool without read sandboxing
can still read arbitrary paths, so keep graders where the agent is never pointed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def resolve_commit_sha(repo_root: Path, commit: str) -> str:
    res = _run_git(repo_root, "rev-parse", "--verify", f"{commit}^{{commit}}")
    if res.returncode != 0:
        raise ValueError(f"Unable to resolve git commit '{commit}' in {repo_root}: {res.stderr.strip()}")
    return res.stdout.strip()


class GraderLeakError(ValueError):
    """The grader is not isolated from the agent under test. Never a pass: the run is refused."""


def _is_inside(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _git_common_dir(path: Path) -> Path | None:
    res = _run_git(path, "rev-parse", "--git-common-dir")
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return (path / res.stdout.strip()).resolve()


def _blob_in_odb(repo_root: Path, file_path: Path, rel: str) -> str | None:
    """Return a leak description when this file's blob (raw or filtered) exists in the object database."""
    hashes = []
    for extra in (["--no-filters"], ["--path=" + rel]):
        res = _run_git(repo_root, "hash-object", *extra, "--", str(file_path))
        if res.returncode != 0 or not res.stdout.strip():
            raise GraderLeakError(f"cannot hash grader file {rel}: {res.stderr.strip()}")
        hashes.append(res.stdout.strip())
    for blob in dict.fromkeys(hashes):
        if _run_git(repo_root, "cat-file", "-e", blob).returncode == 0:
            return f"grader file {rel} (blob {blob[:12]}) exists in the repository object database"
    return None


def check_grader_isolation(repo_root: Path, grader_dir: Path, task_path: Path | None = None) -> Path:
    """Fail-closed leak check; returns the resolved grader directory."""
    repo_root = repo_root.resolve()
    if not grader_dir.is_dir():
        raise GraderLeakError(f"--grader-dir {grader_dir} is not a directory")
    grader = grader_dir.resolve()
    if _is_inside(grader, repo_root) or _is_inside(repo_root, grader):
        raise GraderLeakError(f"grader dir {grader} overlaps the repository {repo_root}; keep graders outside the repo")
    gcommon = _git_common_dir(grader)
    if gcommon is not None and gcommon == _git_common_dir(repo_root):
        raise GraderLeakError("grader dir belongs to the same git repository (a linked worktree?); keep it elsewhere")
    if task_path is not None and _is_inside(task_path.resolve(), grader):
        raise GraderLeakError("the task file is inside the grader dir; the agent-visible task must live outside it")
    files = []
    for path in sorted(grader.rglob("*")):
        if path.is_symlink():
            raise GraderLeakError(f"grader dir contains a symlink ({path.name}); refusing, its target cannot be verified")
        if path.is_file():
            files.append(path)
    if not files:
        raise GraderLeakError(f"grader dir {grader} holds no files; nothing to grade with")
    for path in files:
        if path.stat().st_size == 0:
            continue  # the empty blob exists in every repository and carries no answer
        leak = _blob_in_odb(repo_root, path, path.relative_to(grader).as_posix())
        if leak:
            raise GraderLeakError(leak + "; the agent could read it from history")
    return grader


def run_replay(
    repo_root: Path,
    commit: str,
    trials: int,
    verify_cmd: str,
    agent_cmd: str | None = None,
    dry_run: bool = False,
    grader_dir: Path | None = None,
    task: Path | None = None,
) -> dict[str, Any]:
    if trials < 1:
        raise ValueError(f"--trials must be >= 1 (got {trials})")
    if not verify_cmd.strip():
        raise ValueError("--verify-cmd must be non-empty")
    if (grader_dir is None) != (task is None):
        raise ValueError("--grader-dir and --task go together (the agent gets only the task; the grader stays outside)")

    repo_root = repo_root.resolve()
    resolved_sha = resolve_commit_sha(repo_root, commit)
    grader: Path | None = None
    task_text: str | None = None
    if grader_dir is not None and task is not None:
        if not (agent_cmd and agent_cmd.strip()):
            raise ValueError("--grader-dir/--task need --agent-cmd (the agent that receives the task on stdin)")
        grader = check_grader_isolation(repo_root, grader_dir, task)
        try:
            task_text = task.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot read --task {task}: {exc}") from exc
        if not task_text.strip():
            raise ValueError("--task is empty")

    if dry_run:
        return {
            "repo_root": repo_root.as_posix(),
            "commit": resolved_sha,
            "trials": trials,
            "verify_cmd": verify_cmd,
            "agent_cmd": agent_cmd,
            "grader_isolated": grader is not None,
            "dry_run": True,
            "pass_at_1": None,
            "pass_all_k": None,
            "passed_count": 0,
            "mean_elapsed_sec": 0.0,
            "results": [],
        }

    trial_results: list[dict[str, Any]] = []
    for idx in range(1, trials + 1):
        wt_parent = Path(tempfile.mkdtemp(prefix=f"verifystack_replay_{idx}_"))
        wt_dir = wt_parent / "worktree"
        t0 = time.perf_counter()
        agent_rc: int | None = None
        verify_rc: int | None = None
        note = ""
        try:
            add_res = _run_git(repo_root, "worktree", "add", "--detach", str(wt_dir), resolved_sha)
            if add_res.returncode != 0:
                raise RuntimeError(f"git worktree add failed: {add_res.stderr.strip()}")

            trial_env = os.environ.copy()
            trial_env["VERIFYSTACK_TRIAL"] = str(idx)
            trial_env["VERIFYSTACK_COMMIT"] = resolved_sha

            if agent_cmd and agent_cmd.strip():
                a_proc = subprocess.run(
                    agent_cmd,
                    cwd=wt_dir,
                    env=trial_env,
                    shell=True,
                    input=task_text if task_text is not None else None,
                    stdin=None if task_text is not None else subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                agent_rc = int(a_proc.returncode)
                if agent_rc != 0:
                    note = f"agent_cmd exited {agent_rc}"

            if agent_rc is None or agent_rc == 0:
                verify_env = dict(trial_env)
                verify_cwd = wt_dir
                if grader is not None:
                    verify_env["VERIFYSTACK_TRIAL_WORKTREE"] = str(wt_dir)
                    verify_cwd = grader
                v_proc = subprocess.run(
                    verify_cmd,
                    cwd=verify_cwd,
                    env=verify_env,
                    shell=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                verify_rc = int(v_proc.returncode)
                if verify_rc != 0:
                    tail = (v_proc.stderr or v_proc.stdout or "").strip().splitlines()
                    note = f"verify_cmd exit {verify_rc}" + (f": {tail[-1]}" if tail else "")
            passed = (agent_rc in (None, 0)) and (verify_rc == 0)
        finally:
            _run_git(repo_root, "worktree", "remove", "--force", str(wt_dir))
            shutil.rmtree(wt_parent, ignore_errors=True)
            _run_git(repo_root, "worktree", "prune")

        elapsed = round(time.perf_counter() - t0, 3)
        trial_results.append(
            {
                "trial": idx,
                "passed": passed,
                "agent_rc": agent_rc,
                "verify_rc": verify_rc,
                "elapsed_sec": elapsed,
                "note": note or "PASS",
            }
        )

    passed_count = sum(1 for r in trial_results if r["passed"])
    pass_at_1 = round(passed_count / trials, 4)
    pass_all_k = 1.0 if passed_count == trials else 0.0
    mean_elapsed = round(sum(r["elapsed_sec"] for r in trial_results) / trials, 3)

    return {
        "repo_root": repo_root.as_posix(),
        "commit": resolved_sha,
        "trials": trials,
        "verify_cmd": verify_cmd,
        "agent_cmd": agent_cmd,
        "grader_isolated": grader is not None,
        "dry_run": False,
        "passed_count": passed_count,
        "pass_at_1": pass_at_1,
        "pass_all_k": pass_all_k,
        "mean_elapsed_sec": mean_elapsed,
        "results": trial_results,
    }


def format_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# verifystack Mode B Replay Report",
        f"- **Pinned Commit**: `{summary['commit'][:12]}`",
        f"- **Trials**: `{summary['trials']}` (`dry_run={summary['dry_run']}`)",
        f"- **Verify Command**: `{summary['verify_cmd']}`",
    ]
    if summary.get("agent_cmd"):
        lines.append(f"- **Agent Command**: `{summary['agent_cmd']}`")
    if summary.get("grader_isolated"):
        lines.append("- **Grader**: isolated outside the repository; the agent saw only the task text")
    if summary["dry_run"]:
        lines.append("- **Status**: Dry-run validated cleanly (no worktrees created).")
        return "\n".join(lines)

    lines.extend(
        [
            f"- **Pass Rate (pass@1)**: `{summary['pass_at_1']:.2%}` ({summary['passed_count']}/{summary['trials']})",
            f"- **Reliability (pass^k)**: `{summary['pass_all_k']:.2%}`",
            f"- **Mean Elapsed**: `{summary['mean_elapsed_sec']:.3f}s`",
            "",
            "| Trial # | Result | Agent Exit | Verify Exit | Elapsed (s) | Notes |",
            "|---:|---|---:|---:|---:|---|",
        ]
    )
    for r in summary["results"]:
        status = "PASS" if r["passed"] else "FAIL"
        a_rc = "-" if r["agent_rc"] is None else str(r["agent_rc"])
        v_rc = "-" if r["verify_rc"] is None else str(r["verify_rc"])
        lines.append(f"| {r['trial']} | {status} | {a_rc} | {v_rc} | {r['elapsed_sec']:.3f} | {r['note']} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="verifystack Mode B isolated git worktree replay runner")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target git repository root")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional JSON manifest for commit/trials/cmds")
    parser.add_argument("--commit", default=None, help="Pinned git commit SHA or ref (default: HEAD or manifest)")
    parser.add_argument("--trials", type=int, default=None, help="Number of isolated worktree trials")
    parser.add_argument("--verify-cmd", default=None, help="Deterministic mechanical scoring command")
    parser.add_argument("--agent-cmd", default=None, help="Optional agent command executed before verify-cmd")
    parser.add_argument("--grader-dir", type=Path, default=None, help="grader directory OUTSIDE the repo (verify-cmd runs there, after the agent)")
    parser.add_argument("--task", type=Path, default=None, help="task file; its text is the agent's only stdin (needs --grader-dir)")
    parser.add_argument("--output-json", type=Path, default=None, help="Optional path to write JSON summary")
    parser.add_argument("--dry-run", action="store_true", help="Validate commit and print plan without running trials")
    args = parser.parse_args(argv)

    manifest_data: dict[str, Any] = {}
    if args.manifest is not None:
        manifest_data = json.loads(args.manifest.read_text(encoding="utf-8"))
    grader_dir = args.grader_dir if args.grader_dir is not None else (
        Path(manifest_data["grader_dir"]) if manifest_data.get("grader_dir") else None
    )
    task = args.task if args.task is not None else (Path(manifest_data["task"]) if manifest_data.get("task") else None)

    commit = args.commit or manifest_data.get("commit") or "HEAD"
    trials = args.trials if args.trials is not None else int(manifest_data.get("trials", 10))
    verify_cmd = args.verify_cmd or manifest_data.get("verify_cmd")
    agent_cmd = args.agent_cmd if args.agent_cmd is not None else manifest_data.get("agent_cmd")

    if not verify_cmd:
        parser.error("--verify-cmd is required (directly or via --manifest)")

    try:
        summary = run_replay(
            repo_root=args.repo_root,
            commit=commit,
            trials=trials,
            verify_cmd=verify_cmd,
            agent_cmd=agent_cmd,
            dry_run=args.dry_run,
            grader_dir=grader_dir,
            task=task,
        )
    except ValueError as exc:  # includes GraderLeakError: refused, fail closed
        sys.stderr.write(f"run_replay: refused: {exc}\n")
        return 3
    print(format_markdown(summary))
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if summary["dry_run"]:
        return 0
    return 0 if summary["passed_count"] == summary["trials"] else 1


if __name__ == "__main__":
    sys.exit(main())
