---
id: ledger-precedence
read_when: "Before any architecture choice, refactor, or reversing an existing design behavior"
enforcement: hard
---

# Principle: Human Decision Ledger Takes Precedence

`docs/decisions/decision-ledger.md` records explicit, append-only human architectural decisions.

- **Rule**: No playbook, principle, prompt heuristic, or agent convenience may override a decision in the ledger.
- **When blocked**: If new evidence suggests an old decision is harmful, **stop** and propose a new ledger entry (`D-XXX`) referencing what changed. Never silently bypass the constraint.
- **Default tool**: Always run [how-why](../skills/how-why/SKILL.md) against the ledger before assuming legacy code is "just tech debt".
