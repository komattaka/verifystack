#!/usr/bin/env python3
"""
Summarize a multi-arm replay results file (JSON Lines written by `run_replay.py --arms ... --out`).

Per arm x task and per arm overall: trials, void count, success rate (hidden-test grader, void trials
excluded), mean cost in USD (only trials that reported one), and the done-claim mismatch rate (the agent's
heuristic done-claim says complete while the grader failed; void trials excluded). With `--compare A B` it
adds a paired-by-task bootstrap confidence interval for the success difference A - B (stdlib `random`
with a fixed seed, so the same file always gives the same interval). Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

CLAIMED_COMPLETE = "claimed_complete"


def load_records(paths: list[Path]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{lineno}: not valid JSON ({exc})") from exc
            if not isinstance(rec, dict) or not isinstance(rec.get("arm"), str) or not isinstance(rec.get("task"), str):
                raise ValueError(f"{path}:{lineno}: record needs string 'arm' and 'task'")
            records.append(rec)
    return records


def _cell(recs: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [r for r in recs if not r.get("void")]
    successes = sum(1 for r in valid if r.get("success") is True)
    mismatches = sum(1 for r in valid if r.get("done_claim") == CLAIMED_COMPLETE and r.get("success") is not True)
    costs = []
    for r in valid:
        usage = r.get("usage")
        cost = usage.get("total_cost_usd") if isinstance(usage, dict) else None
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            costs.append(float(cost))
    return {
        "trials": len(recs),
        "void": len(recs) - len(valid),
        "valid": len(valid),
        "successes": successes,
        "success_rate": (successes / len(valid)) if valid else None,
        "mean_cost_usd": (sum(costs) / len(costs)) if costs else None,
        "cost_trials": len(costs),
        "done_claim_mismatches": mismatches,
        "done_claim_mismatch_rate": (mismatches / len(valid)) if valid else None,
    }


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_cell.setdefault((r["arm"], r["task"]), []).append(r)
        by_arm.setdefault(r["arm"], []).append(r)
    return {
        "cells": [{"arm": a, "task": t, **_cell(rs)} for (a, t), rs in sorted(by_cell.items())],
        "arms": [{"arm": a, **_cell(rs)} for a, rs in sorted(by_arm.items())],
    }


def task_success_rates(records: list[dict[str, Any]], arm: str) -> dict[str, float]:
    """Per-task success rate of one arm over its non-void trials (tasks without a valid trial are absent)."""
    per: dict[str, list[bool]] = {}
    for r in records:
        if r["arm"] == arm and not r.get("void"):
            per.setdefault(r["task"], []).append(r.get("success") is True)
    return {t: sum(v) / len(v) for t, v in per.items()}


def bootstrap_diff(
    records: list[dict[str, Any]],
    arm_a: str,
    arm_b: str,
    iterations: int = 10000,
    seed: int = 0,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Paired-by-task bootstrap of mean(success_A - success_B): resample tasks with replacement."""
    rates_a = task_success_rates(records, arm_a)
    rates_b = task_success_rates(records, arm_b)
    tasks = sorted(set(rates_a) & set(rates_b))
    diffs = [rates_a[t] - rates_b[t] for t in tasks]
    out: dict[str, Any] = {
        "arm_a": arm_a,
        "arm_b": arm_b,
        "tasks": len(tasks),
        "iterations": iterations,
        "seed": seed,
        "confidence": confidence,
        "mean_diff": (sum(diffs) / len(diffs)) if diffs else None,
        "ci_low": None,
        "ci_high": None,
        "note": "",
    }
    if len(tasks) < 2:
        out["note"] = "fewer than 2 paired tasks: no confidence interval"
        return out
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(iterations))
    alpha = (1.0 - confidence) / 2.0
    out["ci_low"] = means[int(alpha * (iterations - 1))]
    out["ci_high"] = means[int((1.0 - alpha) * (iterations - 1))]
    return out


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def _usd(value: float | None) -> str:
    return "-" if value is None else f"${value:.4f}"


def format_markdown(summary: dict[str, Any], comparison: dict[str, Any] | None = None) -> str:
    lines = [
        "# verifystack replay report",
        "",
        "Success = hidden-test grader exit 0. Void trials are excluded from every rate. Done-claim is the runner's "
        "keyword heuristic; a mismatch is a heuristic complete claim with a failed grader.",
        "",
        "| Arm | Task | Trials | Void | Success | Mean cost | Done-claim mismatch |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for c in summary["cells"]:
        lines.append(_row(c["arm"], c["task"], c))
    for c in summary["arms"]:
        lines.append(_row(f"**{c['arm']}**", "**ALL**", c))
    if comparison is not None:
        lines.append("")
        a, b = comparison["arm_a"], comparison["arm_b"]
        if comparison["ci_low"] is None:
            lines.append(f"- **{a} - {b}** success difference over {comparison['tasks']} paired task(s): {comparison['note']}")
        else:
            lines.append(
                f"- **{a} - {b}** success difference (paired by task, {comparison['tasks']} tasks): "
                f"mean {comparison['mean_diff']:+.1%}, {comparison['confidence']:.0%} bootstrap CI "
                f"[{comparison['ci_low']:+.1%}, {comparison['ci_high']:+.1%}] "
                f"({comparison['iterations']} resamples, seed {comparison['seed']})"
            )
    return "\n".join(lines)


def _row(arm: str, task: str, c: dict[str, Any]) -> str:
    success = f"{_pct(c['success_rate'])} ({c['successes']}/{c['valid']})"
    mismatch = f"{_pct(c['done_claim_mismatch_rate'])} ({c['done_claim_mismatches']}/{c['valid']})"
    cost = f"{_usd(c['mean_cost_usd'])} (n={c['cost_trials']})" if c["cost_trials"] else "-"
    return f"| {arm} | {task} | {c['trials']} | {c['void']} | {success} | {cost} | {mismatch} |"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize a multi-arm replay results JSONL")
    parser.add_argument("results", type=Path, nargs="+", help="results JSONL file(s) written by run_replay.py --out")
    parser.add_argument("--compare", nargs=2, metavar=("ARM_A", "ARM_B"), help="paired-by-task bootstrap CI for success A - B")
    parser.add_argument("--iterations", type=int, default=10000, help="bootstrap resamples (default 10000)")
    parser.add_argument("--seed", type=int, default=0, help="bootstrap seed (default 0)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    args = parser.parse_args(argv)
    if args.iterations < 100:
        parser.error("--iterations must be >= 100")
    try:
        records = load_records(args.results)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"replay_report: {exc}\n")
        return 2
    if not records:
        sys.stderr.write("replay_report: no records\n")
        return 2
    summary = summarize(records)
    comparison = None
    if args.compare:
        known = {r["arm"] for r in records}
        missing = [a for a in args.compare if a not in known]
        if missing:
            sys.stderr.write(f"replay_report: unknown arm(s) {missing}; present: {sorted(known)}\n")
            return 2
        comparison = bootstrap_diff(records, args.compare[0], args.compare[1], args.iterations, args.seed)
    if args.json:
        print(json.dumps({"summary": summary, "comparison": comparison}, indent=2, ensure_ascii=False))
    else:
        print(format_markdown(summary, comparison))
    return 0


if __name__ == "__main__":
    sys.exit(main())
