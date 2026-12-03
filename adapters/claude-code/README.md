# Claude Code adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.md` | `.claude/agents/` |
| `settings.hooks.json` | merge into `.claude/settings.json` |

**Runner** (checked against Claude Code CLI 2.1.311, 2026-12-04): `claude -p`
with `--output-format json --json-schema` (structured output in `structured_output`),
`--model`, `--effort`, `--tools`, `--allowedTools`, `--disallowedTools`,
`--permission-mode dontAsk` (denies anything not allowed), `--no-session-persistence`.
`{schema_json}` is a copy of the findings schema without `$schema`/`$id`: the CLI rejects
the draft 2020-12 `$schema` before any model call. The output is still validated against
the canonical schema by the kit.

**Allowlist trade-off.** The verifier must derive the diff itself (R1) and should prove a
finding by running something. So Bash allows read-only commands (`cat`, `ls`, `head`,
`tail`, `wc`, `grep`, read-only `git`), `vs diff`, `vs patch-id`, `vs gate`, and test and
probe runners (`python3`, `python`, `pytest`, `node`, `npm test`, `go test`, `cargo test`).
Add the executables of your own `gates.json` commands. An allowed interpreter can run any
code, so this list reduces denials; it is not a security boundary. What does hold:
- the run is in a disposable detached worktree, so tests and probes write only there (R3);
- any change to the author tree fails the run closed (INCONCLUSIVE);
- Edit, Write, MCP and web tools are not granted.

What does not hold: the OS does not sandbox the process, so it can reach the network and
paths outside both trees. Use a narrower list (only `vs diff`, `vs patch-id`, read-only
`git`) when the repository's tests are not trusted to run; expect more denials, which end
INCONCLUSIVE. A run with `permission_denials` or without `structured_output` is
INCONCLUSIVE. For CI-style isolation you may add `--bare` (needs `ANTHROPIC_API_KEY`).

**Subagent**: `tools` omits Edit and Write, but includes Bash for `vs diff`, tests and
probes; it runs in the author's tree, so it writes no files there, by instruction. It is `attested_by: self`. `effort` in the front matter is per
design §2.1, unverified.

**Stop hook**: non-blocking `{"systemMessage": ...}`. With `--block` it exits 2 (Claude
keeps working) unless `stop_hook_active` is set, so it never loops.
