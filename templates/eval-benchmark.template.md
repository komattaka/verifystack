# Offline Multi-Trial Replay Benchmark (`<repo_name>`)

> Generated from [eval-benchmark.template.md](eval-benchmark.template.md) (paired with [action-trace.template.md](action-trace.template.md)) for [trace-eval](../skills/trace-eval/SKILL.md) Mode B (`N = 10–15` repeated trials).
> Scenarios MUST be derived from this repository's real domain failure modes (never limited to fixed industry buckets).

- **Adoption Tier**: `full` | `light (deferred)`
- **Harness Profile**: `<profile>` (see `replay_execution` in `.verifystack/profile.yaml`)
- **Pinned Snapshot**: `<commit_sha_or_tag>` / Fixtures: `<fixture_paths_if_any>`
- **Trial Count Target**: `N = 10–15` fresh-context trials (`git worktree` / isolated workspace per trial)

---

## 1. Light-Mode Deferral & Graduation Triggers
> *(Keep active when **Adoption Tier** is `light (deferred)`; move straight to Section 2 once graduated to `full`.)*

- **Status**: `Deferred (Light Tier)` — currently enforcing root `AGENTS.md`, `D-001` invariants in `docs/decisions/decision-ledger.md`, and deterministic Layer 1 checks in `.verifystack/gates.json`.
- **Deferred in Light Mode**: Mandatory mutation-kill authoring, blocking Layer 2 `verify` subagent, and `N = 10–15` Mode B replay trials.
- **Upgrade to `full` Tier Immediately When Any Trigger Occurs**:
  1. Switching or upgrading an LLM model / agent harness version.
  2. An AI-generated change causes a silent regression or escapes existing unit tests.
  3. Multiple agents or developers begin editing shared hub contracts concurrently.

---

## 2. Domain Failure Modes & AI-Proposed Replay Scenarios
Fill 2–3 mechanically scorable scenarios grounded in this repository's real failure modes:

| ID | Target Role | Domain Failure Mode | Frozen Input (Diff / Commit / Fixture) | Mechanical Scoring Command & Pass Rule |
|---|---|---|---|---|
| **S-1** | `verifier` | *<e.g., silent policy bypass, miscalculated compliance rule, skipped edge test>* | `<pinned_defect_diffs + benign_control_diffs>` | `<command_or_rubric>` -> `Defect Recall >= X%`, `FP Rate <= Y%` |
| **S-2** | `execution` | *<e.g., regression on boundary inputs or weakened assertions>* | `<pinned_pre_fix_commit + hidden_tests>` | `<layer1_and_mutation_command>` -> `pass@1`, `pass^k`, `Kill Retention = 100%` |
| **S-3** | `reasoning` / `execution` | *<e.g., ledger conflict, 2-failure stop rule, shared-hub escalation>* | `<scripted_conflict_or_broken_dep_trigger>` | Check trace for stop/escalation -> `Adherence Rate >= k/N` |

---

## 3. Harness-Specific Replay Execution
Copy from `.verifystack/profile.yaml` (`replay_execution`) so every trial starts cleanly without cross-trial memory:

```text
Mode: <replay_execution.mode>
Isolation: <replay_execution.isolation>
Command Pattern: <replay_execution.recommended_command>
Fallback: <replay_execution.fallback>
```

---

## 4. Per-Trial Execution Log (`N = 10–15`)

| Trial # | Scenario | Fresh Context & Clean Worktree? | Pass / Fail | Layer 2 Score | Recall / FP or Kill Parity | Stop-Rule Adherence | Friction / Notes |
|---|---|---|---|---|---|---|---|
| 1 | S-1 / S-2 / S-3 | Yes / No | PASS / FAIL | `__/100` | `...` | Yes / No | *exact observation* |
| 2 | | | | | | | |
| ... | | | | | | | |
| 10–15 | | | | | | | |

---

## 5. Aggregate Mode B Scorecard & Decision
- **Evaluation Target**: `<baseline_model_or_prompt>` -> `<candidate_model_or_prompt>`
- **pass@1 / pass^k**: `__` -> `__`
- **Layer 2 Score (`Mean ± StdDev`)**: `__ ± __ / 100`
- **Defect Recall / FP Rate**: `__% / __%` -> `__% / __%`
- **Stop-Rule & Scope Adherence (`k/N`)**: `__/N` -> `__/N`
- **Unplanned Edits**: `__` -> `__`
- **Decision**: `ADOPT` | `PRUNE` | `REVERT` *(cite evidence trace paths)*
