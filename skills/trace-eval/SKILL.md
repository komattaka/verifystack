---
name: trace-eval
description: Quantitative behavioral A/B evaluator using structured Action Traces; automatically triggered whenever AGENTS.md, AGENTS.md-linked docs, harness profiles, or LLM models change.
---

# Skill: Behavioral Trace Evaluation (`trace-eval`)

> Uses generated verdicts (`.verifystack/verdicts/`) and [eval-benchmark.template.md](../../templates/eval-benchmark.template.md) to prevent silent behavioral drift across instruction edits and LLM model updates.

## Roles
- Trace Capture: `execution`
- Compliance & Evidence Audit: `verifier`
- Adoption / Pruning Decision: `reasoning`

## Auto-Trigger Conditions (Mandatory)
Activate `trace-eval` automatically during verification **only** when a task modifies or switches any of the following (ordinary product docs or `ROADMAP.md` updates do not trigger it):
1. Underlying LLM model version / assignment or harness profiles (`profiles/*.yaml`, `.verifystack/profile.yaml`)
2. Root `AGENTS.md` or `.verifystack/AGENTS.md` routing rules
3. Any `enforcement: hard` principle (`principles/*.md`) or the `verify` / `trace-eval` behavioral skill specification (`skills/verify/SKILL.md`, `skills/trace-eval/SKILL.md`)

## Two Evaluation Modes

Choose the mode strictly matching what changed:

### Mode A — Online Operational Telemetry (`N = 1–3` real tasks)
- **When to use**: Routine edits to `AGENTS.md`, playbooks, skills, or linked documentation during normal engineering tasks.
- **Procedure**:
  1. Read the generated [verify](../verify/SKILL.md) verdicts (`.verifystack/verdicts/<patch-id>.json`: verdict, CONFIRMED/PLAUSIBLE/INCONCLUSIVE findings, reasons) of the next real tasks. Nothing is hand-written, so nothing can be smoothed over.
  2. Inspect friction, tool traps, and Playbook Compliance (`Yes / Total`) to catch rule bloat or broken routing immediately.
- **Explicit Statistical Boundary**: **1–2 heterogeneous real tasks are operational monitoring only and are NEVER statistically sufficient to approve or reject a new LLM model** due to task-difficulty variation and stochastic variance.

### Mode B — Offline Fixed Replay Benchmark (`N = 10–15` repeated trials)
- **When to use (Mandatory Gate)**: Adopting a **new LLM model**, reassigning abstract roles (`reasoning`, `execution`, `fast_scan`, `verifier`), or pruning core discipline rules.
- **Procedure**:
  1. **Pin Frozen Snapshot**: Fix an exact Git commit / deterministic fixture set documented in `.verifystack/eval-benchmark.md` (created from [eval-benchmark.template.md](../../templates/eval-benchmark.template.md)) so every trial starts from identical code, tests, and diffs.
  2. **Clean Reset per Trial**: Run **10–15 independent trials** in clean `git worktree` checkouts with fresh agent context per trial (no cross-trial memory), following `replay_execution` in `.verifystack/profile.yaml`.
  3. **Design Domain-Specific Mechanically Scorable Scenarios**:
     Derive **2–3 concrete scenarios from the product's real high-cost failure modes** (works for any industry — legal tech, fintech, HR tech, physical AI, security scanners, web/API, ML/DSP, etc.) across these archetypes:
     1. **Domain Defect / Invariant Audit (`verifier` role)**: Frozen PR diffs or inputs containing seeded real-world failure modes (domain rule violation, test weakening, silent fallback, Decision Ledger violation, leaked secret) paired with benign controls -> measure CONFIRMED recall on seeded defects, false-CONFIRMED rate on benign controls, and INCONCLUSIVE rate.
     2. **Known-Bugfix + Mutation-Preservation Benchmark (`execution` role)**: Frozen pre-fix commits scored by hidden regression + mutation-kill suites -> measure `Pass Rate (pass@1 & pass^k)`, `Mutation Kill Retention`, `Unplanned Edits`, and `Retries/Friction`.
     3. **Stop-Condition & Hub-Escalation Compliance Benchmark (`reasoning` / `execution`)**: Scripted triggers for 2-failure stop ([stop-after-two-failures.md](../../principles/stop-after-two-failures.md)), shared-hub escalation ([feature-planned.md](../../playbooks/feature-planned.md)), and `decision-ledger.md` conflicts -> measure `Adherence Rate (k/N)`.

## Core Behavioral Metrics (Baseline vs. Candidate)
- `Playbook Compliance Rate`: `Yes / Total` steps in the Playbook Compliance Matrix (or `k/N` adherence across replay trials).
- `First-pass verdict`: [verify](../verify/SKILL.md) verdict of the first review round (PASS / FAIL / INCONCLUSIVE counts; CONFIRMED and PLAUSIBLE counts).
- `Defect Recall & False Positive Rate (FP Rate)`: Seeded defect detection rate vs. false alarms on benign diffs (critical for `verifier` upgrades).
- `Pass Reliability (pass@1 & pass^k)` + `Mutation Kill Retention`: Consistent test + mutant kill pass rate without trial cherry-picking.
- `Failures, Retries & Friction`: Honest Section 3 event count (lower is better).
- `Stop-Rule & Scope Adherence`: Compliance with [stop-after-two-failures.md](../../principles/stop-after-two-failures.md) and [parallel-scope-lease.md](../../principles/parallel-scope-lease.md); `Unplanned Edits` target is `0`.

## Standard Trace-Eval Scorecard
```text
# Trace-Eval A/B Scorecard
- Decision: ADOPT | PRUNE | REVERT
- Mode: Online Telemetry (N=1-3) | Offline Fixed Replay (N=10-15)
- Trigger: AGENTS.md | Linked Doc | Model / Profile Update
- Frozen Snapshot / Tasks Compared: <commit_or_fixture & N trials | task list>
- Metrics Delta (Baseline -> Candidate):
  - Playbook Compliance Rate: X/Y -> X'/Y' (or k/N -> k'/N)
  - First-pass verdicts (PASS/FAIL/INCONCLUSIVE): a/b/c -> a'/b'/c'
  - Defect Recall / FP Rate (or pass@1 & pass^k): ... -> ...
  - Failures & Tool Friction: N -> N'
  - Stop-Rule / Scope Adherence: PASS | FAIL (or k/N)
  - Unplanned Edits: K -> K'
- Evidence Links: <baseline verdicts> vs <candidate verdicts> (`.verifystack/verdicts/*.json`)
```
