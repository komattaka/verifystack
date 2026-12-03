# Claude Code adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.md` | `.claude/agents/` |
| `settings.hooks.json` | merge into `.claude/settings.json` |

**Runner** (verified against code.claude.com CLI reference, 2026-12-04): `claude -p`
with `--output-format json --json-schema` (structured output in `structured_output`),
`--model`, `--effort`, `--tools`, `--allowedTools`, `--disallowedTools`,
`--permission-mode dontAsk` (denies anything not allowed), `--no-session-persistence`.
Bash is limited to `vs diff`, `vs patch-id` and read-only git commands, because the
verifier must derive the diff itself (R1). Read-only is a tools allowlist, not OS-level;
the disposable worktree is the write isolation. A run with `permission_denials` or
without `structured_output` is INCONCLUSIVE. For CI-style isolation you may add
`--bare` (needs `ANTHROPIC_API_KEY`).

**Subagent**: `tools` omits Edit and Write, but includes Bash for `vs diff`; read-only is
by instruction there. It is `attested_by: self`. `effort` in the front matter is per
design §2.1, unverified.

**Stop hook**: non-blocking `{"systemMessage": ...}`. With `--block` it exits 2 (Claude
keeps working) unless `stop_hook_active` is set, so it never loops.
