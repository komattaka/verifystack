# Codex adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.toml` | `.codex/agents/` |
| `hooks.json` | `.codex/hooks.json` (trust it with `/hooks`) |

**Runner** (verified against the Codex CLI reference, 2026-12-04): `codex exec`
`--sandbox read-only`, `--ephemeral`, `--output-schema FILE`, `--output-last-message FILE`,
`-C DIR`, prompt `-` from stdin. To pin a model per tier add `"-m", "{model}"` and set a
concrete `model` per tier in the profile `tiers`; `-c model_reasoning_effort="{effort}"` is unverified. Unverified risks,
both fail closed: strict structured output may reject optional schema properties, and the
read-only sandbox may block the temp directory `vs patch-id` needs (Windows sandbox: TODO).

**Subagent**: fields per design §2.1, unverified. Codex subagents inherit the session
sandbox, so the in-session path is not read-only; it is `attested_by: self`.

**Stop hook**: Codex expects JSON on stdout for `Stop`; non-blocking prints
`{"systemMessage": ...}` (field unverified for Codex). `--block` exits 2 with the reason
on stderr, which Codex uses as a continuation prompt.
