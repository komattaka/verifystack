# Tool adapters (convenience only)

Guarantees live only in the core (`vs`), the git hooks and `vs ci`. Nothing here can make
a change pass; a wrong or outdated adapter can only make it INCONCLUSIVE. No tool is
privileged: every tool gets the same file set, shaped as that tool requires.

| File | Purpose |
|---|---|
| `<tool>/runner.json` | the `verdict.runner` object for `.verifystack/gates.json`; `vs review --runner` launches it in a disposable worktree and records `attested_by: vs` |
| `<tool>/agents/verifystack-verifier.*` | the only role the kit defines (D8): an in-session verifier, recorded as `attested_by: self` |
| `<tool>/hooks.json` (Claude Code: `settings.hooks.json`) | end-of-turn reminder via `stop_hook.py`; non-blocking by default (D7) |
| `stop_hook.py` | one script for every tool: runs `vs status --json`, prints the reminder in the tool's shape |
| `antigravity/trial_repo.py` | builds a throwaway trial repo (optionally with a seeded defect) to exercise the Antigravity runner on your own machine |
| `codex/trial_repo.py` | the same for the Codex runner (shares the fixtures of the Antigravity script) |

End-of-turn hooks are **non-blocking by default**: they print the stale-verdict status and
let the turn end. Add `--block` to the hook command only if you want the agent kept
working until a valid PASS exists; it forces a review every turn and burns tokens.

A tool's native in-loop self-check (a planner reviewing its own executor) never counts as
the verifier: it is `attested_by: self` at most and INCONCLUSIVE at the high tier.

Runner placeholders: `{worktree}`, `{schema}`, `{schema_json}`, `{model}`, `{effort}`
(from the profile `tiers`, `.verifystack/profile.yaml`), `{prompt}` (the full brief), `{last_message}`. Extractors fail closed:
any exit other than 0, a timeout, a refusal, a denial, unparseable output or a write the
author-repository snapshot covers (design §9 D14) is INCONCLUSIVE. Windows: hook commands use `py -3` instead of `python3`.

**Isolation, as built.** No shipped runner is a writeless reviewer: each runs tests and
probes, so it executes arbitrary code inside the disposable worktree. What holds is the
worktree plus a before/after snapshot of the author repository (tracked and untracked
files, `.verifystack/run/` and `verdicts/`, local branches, git config, hooks). Not
covered: writes outside the repository, other ignored files, the network.

**`model_family`** in each `runner.json` is the family the verifier CLI runs (`claude`,
`gpt`, `grok`, `gemini`). With `cross_family` required, an attested verdict uses this
declared value, never the verifier's self-report; a runner without it is INCONCLUSIVE
(D15). Change it if you point the CLI at another vendor's model.

Per tool: [Claude Code](claude-code/README.md), [Codex](codex/README.md),
[Grok Build](grok-build/README.md), [Antigravity](antigravity/README.md).
