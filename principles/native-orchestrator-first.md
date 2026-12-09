---
type: principle
id: native-orchestrator-first
read_when: "When deciding how to split work across agents, models or parallel runs"
enforcement: soft
title: "Use the Tool Native Orchestration; Define Only the Verifier"
audience: [reasoning, execution]
---

# Principle: Use the Tool's Native Orchestration; Define Only the Verifier

Every harness already decomposes work, splits models and runs in parallel in its own way:
Claude Code auto-delegation and Explore, a single Codex agent, Grok Build Explore, the
Antigravity Orchestrator mode. Use that as it is. The kit adds no lead, architect,
implementer or deliverer role and no delegation rule (`orchestration: native` in every profile).

- **Only the verifier is defined by the kit**, because independence is a guarantee, not a
  convenience ([independent-verifier.md](independent-verifier.md)).
- **A native in-loop self-check never counts as the verifier.** An orchestrator's planner
  reviewing its executor is `attested_by: self` at most, and INCONCLUSIVE at the `high` tier.
- **Roles keep one vocabulary**: `reasoning`, `execution`, `researcher`, `verifier`
  (see [profiles](../profiles/generic.yaml)). Tiers are `light`, `standard`, `high`; models
  and efforts live in the profile only.
- **The researcher is a brief, not an agent.** Pass the output contract in
  [brief.md](../templates/brief.md) to the native explorer: conclusions only, each claim with
  `path:line` and Measured/Inferred, at most 40 lines.
- **More roles only on evidence.** Add another role definition only after an experiment
  ([trace-eval](../skills/trace-eval/SKILL.md)) shows a measured gain.
