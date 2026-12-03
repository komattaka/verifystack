# Brief template (hand work to a native subagent or explorer)

Copy, fill every field, keep it short. Give file pointers, never file contents.

- **Goal**: one sentence, the outcome wanted.
- **Already ruled out**: what was tried or excluded, and why (so it is not repeated).
- **Scope**: paths or modules it may read or touch; everything else is off limits.
- **Output contract**: conclusions only; every claim with `path:line` and `Measured` or
  `Inferred`; no pasted file body over 3 lines; at most 40 lines.
- **Tier**: `light` | `standard` | `high`, plus a one-line reason (for example
  `light: read-only survey`).
- **Pointers**: the files, symbols and commands to start from.

This is not the verifier brief: the verifier gets `vs review --prepare` (see
[verifier-brief.md](verifier-brief.md)), which carries no author summary and no diff text.
