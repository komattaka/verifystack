---
type: skill
name: promote-feedback
description: Use when the human gives the same correction a second time, or says "always" or "never". Turns it into a mechanical check, a principle, or a D-XXX decision instead of leaving it in a tool's memory. Do NOT use for one-off preferences or to keep a log of corrections.
audience: [reasoning, human]
---

# Skill: Promote Feedback to Policy (`promote-feedback`)

> A rule that lives only in memory is not policy. Memory is per tool and per person; a gate,
> a principle or a decision is shared by every tool and every session.

## Roles
- `reasoning` drafts the change; the human approves the diff.

## Trigger
The same human correction occurs a second time, or the human says "always" or "never".

## Procedure
1. **Search first.** Look in `principles/` and `docs/decisions/decision-ledger.md` for an existing rule. If one exists, the fix is to follow or sharpen it, not to add another.
2. **Prefer a mechanical check.** A `gates.json` entry or a scan pattern that fails the commit beats prose ([no-test-weakening.md](../../principles/no-test-weakening.md) applies to the check itself).
3. **Otherwise one principle.** Amend one existing principle, or draft a new one (`type`, `id`, `title`, `audience`, `read_when`, `enforcement` in the front matter; one file = one rule).
4. **A product or architecture choice** becomes a `D-XXX` entry in the decision ledger ([ledger-precedence.md](../../principles/ledger-precedence.md)), not a principle.
5. **Human approves the diff.** Show the exact change; nothing merges policy on its own.
6. **Replace the memory note with a link** to the new check, principle or decision. Keep no log of corrections.

## Where each tool keeps memory (convenience, not a guarantee)
Claude Code: `CLAUDE.md` and auto-memory. Codex: `AGENTS.md`. Grok Build: `AGENTS.md` and rules. Antigravity: `GEMINI.md` and rules.
