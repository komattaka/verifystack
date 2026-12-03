# Antigravity adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.md` | `.agents/agents/` |
| `hooks.json` | `.agents/hooks.json` |

**Runner** (antigravity.google headless page, 2026-12-04): `agy -p <prompt>`,
`--output-format json`, `--json-schema FILE` (a copy without `$schema`/`$id`), `--model`, `--effort`. A denied action is
soft: the run exits 0 and prints a notice on stderr, so the `agy-json` extractor requires
`status: SUCCESS`, a `structured_output` object, and no denial notice on stderr. There is
no read-only mode and no command allowlist in the argv; the verifier may run tests and
probes, and the disposable worktree is the only write isolation (R3).

**Subagent**: `tools` allowlist (`read_file`, `run_command` for `vs diff`),
`commandExecutionPolicy: sandbox`; there is no read-only flag. It is `attested_by: self`.
Antigravity Orchestrator's own planner check never counts as the verifier.

**Stop hook**: non-blocking prints `{}`; `--block` returns `{"decision": "continue"}`
(`reason` field unverified). Hook exit codes are undocumented.
