---
type: playbook
id: investigate
read_when: "Debugging an unfamiliar behavior or auditing an assumption before planning a change"
title: "Investigate Playbook (investigate)"
audience: [reasoning, researcher]
---

# Playbook: Investigate (`investigate`)

## When to Use
Debugging an unfamiliar bug, tracing why a component behaves a certain way, or auditing an assumption before planning changes.

## Roles
- Primary: `researcher` (brief with the output contract: [brief.md](../templates/brief.md)) (broad trace), `reasoning` (synthesis)

## Pre-Flight Lease
- Read-only pass: no `Write Scope` edits allowed.

## Steps
1. Run [how-why](../skills/how-why/SKILL.md) first (starting with `docs/decisions/decision-ledger.md`) so historical design rationale is not mistaken for a bug.
2. Trace the runtime call chain end-to-end with concrete `file:line` references.
3. Separate observed facts (**Measured**) from hypotheses (**Inferred**).
4. If the root cause spans shared contracts, run [blast-radius](../skills/blast-radius/SKILL.md) before proposing edits.

## Exit Gate
- Written explanation grounded in verified `file:line` citations and reproduced observations (zero speculative claims).

## Stop Conditions
- Missing environment credentials, locked external dependencies, or ambiguous reproduction conditions -> report exact block to user.
