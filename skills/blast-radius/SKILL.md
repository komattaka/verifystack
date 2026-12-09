---
type: skill
name: blast-radius
description: Impact-range analyzer and shared-hub detector that inspects callers, contracts, and test gates, automatically escalating lightweight tasks when hub files are affected.
audience: [reasoning, researcher, execution]
---

# Skill: Blast-Radius & Hub Escalation (`blast-radius`)

> Protects [parallel-scope-lease.md](../../principles/parallel-scope-lease.md) during concurrent solo or team sessions.

## Role
- `researcher` (pass the output contract in [brief.md](../../templates/brief.md): conclusions only, `path:line`, Measured/Inferred, at most 40 lines)

## Procedure
1. **Enumerate Candidate Files**: List files inside the proposed `Write Scope`.
2. **Trace Upstream & Downstream Edges**:
   - Find all imports, API routes, event/message schemas, CLI flags, UI selectors/E2E tests, and evaluation scripts referencing those symbols.
3. **Shared Hub Detection (Auto-Escalation Trigger)**:
   Mark `HUB_TOUCHED = true` if any candidate file or transitive contract belongs to:
   - Global types / DTOs / API contracts / DB schemas
   - Top-level routers (`AGENTS.md`, app entrypoints, DI containers)
   - Dependency lock/manifests (`package.json`, `pyproject.toml`, `requirements*.txt`)
   - Shared test harnesses, CI/Git hooks, or evaluation metrics
4. **Output Scope Verdict**:
   - If `HUB_TOUCHED == false`: Safe for isolated execution with a 2-line `Write Scope` lease in [feature-light.md](../../playbooks/feature-light.md).
   - If `HUB_TOUCHED == true`: **Must escalate** to [feature-planned.md](../../playbooks/feature-planned.md) (or serialize behind a contract-freeze PR before parallel sessions proceed).
