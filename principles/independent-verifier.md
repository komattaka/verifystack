---
type: principle
id: independent-verifier
read_when: "Before recording any verdict, choosing a verifier, or wiring a tool adapter or runner"
enforcement: hard
title: "The Verifier Is Independent by Construction"
audience: [reasoning, execution, verifier]
---

# Principle: The Verifier Is Independent by Construction

A review by the author's own context is a self-check, not evidence. Code computes the
verdict; the verifier only emits findings, and its independence is checked where it can be.

- **R1 Derive the diff.** The verifier gets only the brief (`vs review --prepare`): base,
  head, scope, the `vs diff` command, evidence paths, the required tier. Never hand it diff
  text or an author summary. It echoes the patch-id it computed; a different one is INCONCLUSIVE.
- **R2 Fresh context, attested by the core.** `attested_by: vs` is set only when
  `vs review --runner` launched the verifier and read its output itself; it writes
  `run/<patch-id>/runner.json`, whose digest the verdict carries, and `vs verdict check`
  requires it (a hand-written `attested_by: vs` verdict is INCONCLUSIVE). Every other path,
  an in-session subagent included, is `attested_by: self` and carries a warning.
- **R3 No writes to the author tree.** The runner starts the verifier in a disposable
  detached worktree at the bound state and removes it afterwards. The verifier is not
  writeless: it runs tests and probes, so it executes arbitrary code in that worktree. A
  before/after snapshot makes any change to the author tree, to `.verifystack/run/` and
  `verdicts/`, to local branches, the git config or the hooks INCONCLUSIVE. Honest limit:
  the core cannot stop a non-sandboxed verifier writing outside the repository or to other
  ignored files, or using the network.
- **R4 No skip.** A small change gets a cheaper verifier tier, never no verifier. At the
  `high` tier the verifier must be at least the author tier and `attested_by: vs`.
- **R5 Cross-family when required.** With `cross_family: true`, the verifier's model family
  must differ from the author's. For `attested_by: vs` it is the runner config's declared
  `model_family`, never the verifier's own claim; without one the result is INCONCLUSIVE.
- **Threat model.** The author agent is honest but careless: printed remedies and shortcuts
  must never yield PASS for unreviewed code. A malicious local user with full repository
  access is out of scope; the records are tamper-evidence, not signatures.
- **Fail closed.** A non-zero or undocumented runner exit, a timeout, a refusal, a denied
  action, or output the extractor cannot parse is INCONCLUSIVE, never PASS.
- **Native self-checks do not count.** A tool's built-in loop where a planner reviews its
  own executor is `attested_by: self` at most, and INCONCLUSIVE at the `high` tier.
- **R6 Report the attestation mode as recorded.** The final report describes the
  verification by the `attested_by` in the verdict. With `attested_by: self` (an in-session
  subagent or a self-run check) write "self-attested review (in-session subagent)", never
  "independent". Only a verdict with `attested_by: vs` from `vs review --runner` may be
  called independent. State what was checked and what was not (paths, probes, tier, skipped
  categories).
- **Adapters are convenience.** Tool hooks, subagent definitions and runner examples
  (`adapters/`) add earlier feedback; the guarantee is the core, the git hooks and CI.
