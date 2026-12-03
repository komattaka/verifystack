# Codex adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.toml` | `.codex/agents/` |
| `hooks.json` | `.codex/hooks.json` (trust it with `/hooks`) |

**Runner** (verified against the Codex CLI reference, 2026-12-04): `codex exec`
`--sandbox workspace-write` with `-C {worktree}` (not read-only: it writes in the disposable
worktree and the temp dir, no network, so the verifier can run tests and probes; the
author-repository snapshot is what detects an escape, design §9 D14), `--ephemeral`, `--output-schema FILE`, `--output-last-message FILE`,
prompt `-` from stdin. `{schema}` is a copy of the findings schema without `$schema`/`$id`;
the output is validated against the canonical schema by the kit. To pin a model per tier add `"-m", "{model}"` and set a
concrete `model` per tier in the profile `tiers`; `-c model_reasoning_effort="{effort}"` is unverified. Unverified risk,
fail closed: strict structured output may reject optional schema properties (Windows
sandbox: TODO). Use `--sandbox read-only` if the repository's tests are not trusted to run.

**Subagent**: fields per design §2.1, unverified. Codex subagents inherit the session
sandbox, so the in-session path is not read-only; it is `attested_by: self`.

**Stop hook**: Codex expects JSON on stdout for `Stop`; non-blocking prints
`{"systemMessage": ...}` (field unverified for Codex). `--block` exits 2 with the reason
on stderr, which Codex uses as a continuation prompt.
