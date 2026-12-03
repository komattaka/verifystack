# Grok Build adapter

Grok Build (formerly Cursor) is the CLI `grok`; `.cursor/...` paths still work and the
profile alias `cursor` is accepted.

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.md` | `.grok/agents/` (or `.cursor/agents/`) |
| `hooks.json` | `.cursor/hooks.json` |

**Runner** (docs.grok.com headless page, 2026-12-04): `grok -p <prompt>`,
`--output-format json`, `--cwd`, `-m`. The JSON field names, a JSON-schema option and the
exit codes are **undocumented**, so the `grok-json` extractor accepts only a bare findings
document and any other exit or shape is INCONCLUSIVE. There is no read-only flag: add
`[permission]` deny rules in `.grok/config.toml` (syntax unverified) that still allow
read-only shell commands and your test commands, so the verifier can run probes; the
disposable worktree is the write isolation. Do not add `--always-approve`.

**Subagent**: `readonly: true` (documented); `effort` goes in `model` as
`<model>[effort=high]`. It is `attested_by: self`.

**Stop hook**: `failClosed: true` is always set (D6), so a crash or non-zero exit blocks
instead of failing open. Non-blocking prints `{}`; `--block` returns `followup_message`
(capped by the tool's `loop_limit`).
