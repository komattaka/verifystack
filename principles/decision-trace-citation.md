---
type: principle
id: decision-trace-citation
read_when: "Only when choosing between 2+ meaningful implementation alternatives or invoking a Hard Principle"
enforcement: soft
title: "Selective Decision & Principle Citation (Anti-Name-Dropping)"
audience: [reasoning, execution]
---

# Principle: Selective Decision & Principle Citation (Anti-Name-Dropping)

Citing rules for routine edits creates verbose noise; skipping rationale at real design forks loses institutional memory.

- **Skip citations** for trivial single-path edits.
- **Cite in 1 concise line** (`[Decision D-XXX]` or `[Principle <id>]`) *only when*:
  - Choosing between 2+ viable architectures or tradeoffs,
  - Escalating a task (`feature-light` -> `feature-planned`) or firing a Stop Condition, or
  - Rejecting an optimization/fallback because of a hard constraint.
- Never drop principle names without showing how they constrained the actual choice.
