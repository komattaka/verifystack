---
name: clean-diff
description: Safe slop-removal and diff hygiene pass (improved unslop) guarded by automatic test and mutation-kill parity re-verification so pruning never deletes real edge-case protection.
---

# Skill: Safe Diff Hygiene (`clean-diff`)

> Implements [minimal-surgical-diff.md](../../principles/minimal-surgical-diff.md) while protecting [mutation-backed-tests.md](../../principles/mutation-backed-tests.md).

## Role
- `execution` (with Layer 1 regression guard)

## Why This Improves Over Plain `unslop`
Naively deleting "extra checks" or helper code from an AI-generated diff can silently strip subtle edge-case guards, accessibility attributes, or test assertions. `clean-diff` makes pruning **mutation-safe**.

## Procedure
1. **Baseline Check**: Record current test pass count and mutation-kill count before touching anything.
2. **Inspect Only Changed Files** (`git diff` / `git diff --cached`):
   - Before invoking linter CLIs that prompt interactively when unconfigured (e.g., `npx next lint`), check whether a linter configuration file exists (`.eslintrc*`, `eslint.config.*`, `ruff.toml`); if absent, run non-interactive compiler unused checks (`npx tsc --noEmit --noUnusedLocals --noUnusedParameters`) instead of triggering interactive prompts.
   - Remove unused imports, dead local variables, debug print statements, and redundant comments that only narrate obvious syntax ("increment i"). Preserve meaningful docstrings and "why" comments.
   - Remove speculative compatibility shims or silent `try/catch` fallbacks forbidden by [no-silent-fallback.md](../../principles/no-silent-fallback.md).
   - Collapse genuinely duplicated blocks added in the *same* diff into one local helper; avoid speculative over-abstraction across unrelated modules.
   - Confirm no temporary/untracked artifacts or secrets sit in the staging scope.
3. **Mandatory Guarded Re-Verification**:
   - Re-run the full unit + property + mutation-kill suite immediately after cleanup.
   - **Auto-Revert Rule**: If any test fails or mutation-kill parity drops (even 1 mutant survives that died before), **immediately revert the over-pruned hunk** — that "redundant" check was protecting a real invariant!
