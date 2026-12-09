---
type: skill
name: arena
description: Controlled multi-approach bake-off skill for genuine architectural forks; evaluates isolated implementations with Layer 1 results and verdict comparison and merges the best insights without duplication.
audience: [reasoning, execution, verifier]
---

# Skill: Bounded Architecture Bake-Off (`arena`)

> Triggered only at genuine architectural forks under [feature-planned.md](../../playbooks/feature-planned.md) or [experiment.md](../../playbooks/experiment.md) — never for routine edits.

## Roles
- Competing Builders: 2+ `execution` workers in isolated workspaces (`git worktree` / `share` / `branch`)
- Arbiter: `reasoning` (the `verifier` role only produces findings; the verdict is computed by `vs`)

## When to Use
- 2+ fundamentally distinct designs exist and micro-benchmarking/speculation cannot settle correctness, ergonomics, or accuracy cleanly.
- Your harness profile supports parallel isolated workspaces ([parallel-scope-lease.md](../../principles/parallel-scope-lease.md)).

## Procedure
1. **Freeze Shared Acceptance Contract**: Define identical input fixtures, Layer 1 automated tests/metrics, and `Write Scope` boundary before branching competitors.
2. **Run Competing Prototypes in Isolation**: Launch up to 2–3 isolated runs (keep implementations minimal and cleanly scoped).
3. **Score Objectively with [verify/SKILL.md](../verify/SKILL.md)**:
   - Compare Layer 1 metrics (**Measured** accuracy, latency/RTF, test and revert-check pass).
   - Compare the verdicts ([verify](../verify/SKILL.md)) by their CONFIRMED and PLAUSIBLE finding counts (a candidate with any CONFIRMED finding loses to one without). There are no scores.
4. **Select Winner + Cherry-Pick Insight**:
   - Pick the strongest base implementation.
   - Port only proven, non-duplicative advantages from competing runs (never blindly mash branches together).
5. **Finalize via [ship.md](../../playbooks/ship.md)**: Clean up loser workspaces (`worktree remove` / kill isolated shares), run [clean-diff](../clean-diff/SKILL.md), and re-verify the merged result end-to-end.
