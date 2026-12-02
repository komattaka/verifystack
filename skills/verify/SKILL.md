---
name: verify
description: Dual-Layer Verification engine combining Layer 1 Deterministic Gates (tests, mutation kills, hooks) with Layer 2 Multi-Criteria LLM-as-a-Verifier across 5 orthogonal criteria in an independent context.
---

# Skill: Dual-Layer Verification (`verify`)

> Grounded in runtime proof ([prove-it-works.md](../../principles/prove-it-works.md)) and multi-dimensional Verification Scaling (*LLM-as-a-Verifier*, arXiv:2607.05391).

## Roles
- Layer 1 Execution: `execution`
- Layer 2 Audit: `verifier` (MUST run in a fresh, read-only independent context from the implementer)

## Layer 1 — Deterministic Verifier (Hard Gate)
Execute the project's concrete verification commands *after the final edit*:
1. Unit + property + **mutation-kill** tests ([mutation-backed-tests.md](../../principles/mutation-backed-tests.md)).
2. Typecheck / compile / static bundle build.
3. End-to-end smoke or headless browser E2E checks (0 console/network/HTTP errors for UI).
4. Automated static/accuracy gate ([quality_gate.template.py](../../templates/quality_gate.template.py)).

If Layer 1 fails, **stop Layer 2** and fix the deterministic failure first.

## Layer 2 — Multi-Criteria `LLM-as-a-Verifier`
To prevent coarse pass/fail rubber-stamping and self-evaluation bias, decompose review into **5 independent criteria** evaluated by the `verifier` role (`0–20` points each, `0–100` normalized):

### Layer 1 -> Layer 2 Artifact Handoff
When the `verifier` runs in a read-only sandbox or cannot safely mutate shared runtime servers, the implementer MUST attach immutable Layer 1 runtime evidence (exact commands, exit codes, test/mutation counts, live browser E2E output/logs) inside the Verifier's prompt. The `verifier` independently re-runs static/unit/diff checks it can run safely in read-only mode, audits the Layer 1 E2E logs for assertion strength rather than re-launching stateful daemons redundantly, and avoids flagging missing re-runs ambiguously.

### Meta-Change Auto-Trigger (`trace-eval`)
Whenever a task modifies LLM model assignments, `profiles/*.yaml` (`.verifystack/profile.yaml`), root/`.verifystack/AGENTS.md` routing rules, `enforcement: hard` principles, or `verify`/`trace-eval` behavioral specs, verification MUST automatically invoke [trace-eval](../trace-eval/SKILL.md) using [action-trace.template.md](../../templates/action-trace.template.md) before shipping. Routine product docs or `ROADMAP.md` edits do not trigger `trace-eval`.

| Criterion (20 pts each) | What Must Be Checked | Evidence Requirement |
|---|---|---|
| 1. **Correctness & Edge Cases** | Boundary values, null/empty paths, concurrency/async states, error propagation ([no-silent-fallback.md](../../principles/no-silent-fallback.md)) | Concrete `file:line` + reproducible failing input or observed pass output |
| 2. **Contract & Semantic Conflict** | Compatibility with frozen contracts, types/schemas, and sibling parallel sessions ([parallel-scope-lease.md](../../principles/parallel-scope-lease.md)) | Exact caller/callee `file:line` mismatch |
| 3. **Decision & Principle Compliance** | Zero contradiction with `docs/decisions/decision-ledger.md` ([ledger-precedence.md](../../principles/ledger-precedence.md)) | Decision ID `D-XXX` + conflicting `file:line` |
| 4. **Test & Mutation Integrity** | Tests fail when target logic is broken; zero weakened thresholds or evaluator leaks ([no-test-weakening.md](../../principles/no-test-weakening.md)) | Mutation check or diff hunk weakening assertion |
| 5. **Diff Hygiene & Security** | Zero dead helpers, leftover debug artifacts, untracked temp files, or committed secrets | Exact `git diff` path/line or scan log |

## Anti-Vagueness & Deterministic Deduction Rubric (Improved `interrogate`)
- **Reject speculative nitpicks**: Findings without a concrete `file:line`, reproduction command, or `D-XXX` violation are **not blockers** and incur **0 pt** deduction.
- **Deterministic Deduction Rules**:
  - **Blocker (with `file:line`, repro, or `D-XXX` violation)**: Set that criterion to `0 / 20` and set `Verdict: BLOCK` regardless of total score.
  - **Verified Minor Issue (evidence-backed)**: Deduct `-2 pt` per finding (capped at `-6 pt` per criterion).
  - **Unbacked Speculation**: `0 pt` deduction (strictly prohibited).
- **Threshold**: Total score `< 85 / 100` OR any Blocker / Hard Principle violation (`enforcement: hard`) blocks shipping.
- **Scope Scaling**: For single-file, non-hub `feature-light` edits where all Layer 1 deterministic checks pass cleanly, the 5-criteria checklist may be verified directly without spawning a separate `verifier` subagent; always launch an independent fresh-context `verifier` for `feature-planned`, `experiment`, multi-file, or hub-adjacent changes.
- For high-risk boundaries, run repeated verification or cross-family `verifier` per your active harness profile.

## Standard Layer 2 Scorecard Format
```text
# LLM-as-a-Verifier Scorecard
- Verdict: PASS | BLOCK
- Total Score: XX / 100
- Criteria Breakdown:
  - Correctness & Edge Cases: XX/20 — [summary]
  - Contract & Semantic Conflict: XX/20 — [summary]
  - Decision & Principle Compliance: XX/20 — [summary]
  - Test & Mutation Integrity: XX/20 — [summary]
  - Diff Hygiene & Security: XX/20 — [summary]
- Blockers (if any):
  - `[Criterion]` `path/to/file:line` — [reproducible evidence / violated D-XXX]
```
