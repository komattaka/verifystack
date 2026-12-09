---
type: principle
id: parallel-scope-lease
read_when: "Whenever running concurrent team edits or multi-session parallel AI sessions"
enforcement: hard
title: "Automatic Parallel Scope Lease & Hub Escalation"
audience: [reasoning, execution]
---

# Principle: Automatic Parallel Scope Lease & Hub Escalation

Lightweight plans stay safe across concurrent sessions when write boundaries are explicit before the first edit.

1. **Auto-Declare a 2-Line Lease When Parallel or Hub-Adjacent**:
   - Required when running concurrent workers (`worktree` / `share` / multi-session) or editing hub-adjacent files (optional for isolated serial single-session edits):
   - `Write Scope`: files/directories this session owns (e.g. `frontend/components/Modal.tsx`).
   - `Frozen Contracts`: interfaces/schemas assumed invariant during this task.
2. **Automatic Hub Escalation**: Touching shared hub files (global types, API/DB schema, router config, dependency manifests, shared evaluation fixtures) disqualifies [feature-light.md](../playbooks/feature-light.md) and escalates to [feature-planned.md](../playbooks/feature-planned.md) or serialized execution (run `preflight.py` when available).
3. **Physical Workspace Isolation**: Concurrent sessions MUST run in separate `git worktree` or isolated workspaces (`share`/`branch`), never a shared mutable working tree.
4. **Semantic Check on Merge**: Run the Contract & Semantic Conflict verifier pass in [verify/SKILL.md](../skills/verify/SKILL.md) before merging parallel branches.
