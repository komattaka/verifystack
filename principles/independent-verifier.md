---
id: independent-verifier
trigger: "Before recording any verdict, choosing a verifier, or wiring a tool adapter or runner"
read_when: "Before recording any verdict, choosing a verifier, or wiring a tool adapter or runner"
enforcement: hard
---

# Principle: The Verifier Is Independent by Construction

A review by the author's own context is a self-check, not evidence. Code computes the
verdict; the verifier only emits findings, and its independence is checked where it can be.

- **R1 Derive the diff.** The verifier gets only the brief (`vs review --prepare`): base,
  head, scope, the `vs diff` command, evidence paths, the required tier. Never hand it diff
  text or an author summary. It echoes the patch-id it computed; a different one is INCONCLUSIVE.
- **R2 Fresh context, attested by the core.** `attested_by: vs` is set only when
  `vs review --runner` launched the verifier and read its output itself. Every other path,
  an in-session subagent included, is `attested_by: self` and carries a warning.
- **R3 No writes to the author tree.** The runner starts the verifier in a disposable
  detached worktree at the bound state and removes it afterwards. Any change to the author
  tree during the run is INCONCLUSIVE. Tool read-only flags are added where they exist.
  Honest limit: the core cannot stop a non-sandboxed verifier writing elsewhere or using the network.
- **R4 No skip.** A small change gets a cheaper verifier tier, never no verifier. At the
  `high` tier the verifier must be at least the author tier and `attested_by: vs`.
- **R5 Cross-family when required.** With `cross_family: true`, the verifier's model family
  must differ from the author's (both self-declared and recorded).
- **Fail closed.** A non-zero or undocumented runner exit, a timeout, a refusal, a denied
  action, or output the extractor cannot parse is INCONCLUSIVE, never PASS.
- **Native self-checks do not count.** A tool's built-in loop where a planner reviews its
  own executor is `attested_by: self` at most, and INCONCLUSIVE at the `high` tier.
- **Adapters are convenience.** Tool hooks, subagent definitions and runner examples
  (`adapters/`) add earlier feedback; the guarantee is the core, the git hooks and CI.
