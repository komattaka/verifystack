# Agent-Agnostic Project Onboarding Prompt (`verifystack`)

> Paste this prompt into **any** AI coding agent (Antigravity, Claude Code, Codex, Grok Build, or another tool) after running `python3 scripts/init_project.py --target <repo>` (Windows: `py -3 scripts/init_project.py ...`). Zero vendor-specific CLI commands are required.

```markdown
You are onboarding `verifystack` into this repository. Inspect the codebase carefully and propose concrete, domain-tailored drafts first so the user only confirms or adjusts (never force the user to invent eval designs from scratch), and never overwrite existing human decisions or domain code.

## Phase 1 — Inspect the Repository, Pre-Scan Brief & Harness Profile
1. Read `.verifystack/onboarding-brief.md` (note the selected **Adoption Tier** `full` vs `light`, detected stacks, directories, README signals, hub files, and harness `replay_execution` info).
2. Read `README.md`, core domain source modules, and existing test files to understand what this product actually does (whether fintech, legal tech, HR tech, physical AI, security, web, ML/DSP, CLI, etc.).
3. Read `.verifystack/profile.yaml`, `.verifystack/AGENTS.md`, and `.verifystack/skills/trace-eval/SKILL.md`.

## Phase 2 — Proactive AI Proposal & Targeted Interview (3–5 Questions Max)
Before editing repository config files, present a concise **AI Draft Proposal** grounded in the code you just read, then ask the user to confirm or adjust in 3–5 quick questions:

1. **Q1 — Adoption Tier (`light` Escape Hatch vs `full` Dual-Layer)**:
   Confirm whether to keep the pre-selected tier or switch:
   - **Light Mode (Quick Start Escape Hatch)**: Enforce only a thin root `AGENTS.md` (`<= 90` lines), `D-001` hard invariants in `docs/decisions/decision-ledger.md`, and existing Layer 1 checks in `.verifystack/gates.json`. Defer mandatory independent-verifier runs and `N = 10–15` Mode B replay until a graduation trigger occurs.
   - **Full Mode (Dual-Layer + Multi-Trial Eval)**: Full Dual-Layer Verification plus a domain-specific `N = 10–15` Mode B replay benchmark.
2. **Q2 — Proposed Domain Failure Modes & Hard Invariants (`D-001`)**:
   Propose 2–3 high-cost failure modes specific to this product's domain (e.g., contract/compliance misinterpretation in legal tech, invariant/collision violation in robotics/physical AI, ledger/rounding drift in fintech, silent fallback or leakage in ML/web) and candidate `D-001` rules to confirm/refine.
3. **Q3 — Confirmed Layer 1 Commands & Shared Hub Contracts**:
   Present the detected non-interactive test/typecheck/lint/build commands and candidate hub files (`package.json`, schemas, core routers) for quick sign-off.
4. **Q4 — Proposed Verification Plan (Tier-Specific)**:
   - **If `full`**: Proactively **draft 2–3 concrete `N = 10–15` Mode B replay scenarios** (`Defect Audit`, `Bugfix + Regression Replay`, `Ladder/Ledger Adherence`) using real files/fixtures from this repo (agent-visible tasks in `.verifystack/eval/tasks/`; graders written to a directory OUTSIDE the repository, never committed) AND show how to execute them cleanly using `replay_execution` in `.verifystack/profile.yaml`. Ask the user to approve/adjust.
   - **If `light`**: Confirm the minimal starter checklist and the 3 graduation triggers (model upgrade, AI-missed production bug, or multi-agent scaling) recorded in `.verifystack/eval-benchmark.md`.

## Phase 3 — Tailor Repository Assets (Non-Destructive)
After the user confirms:
1. **Create or refine root `AGENTS.md` (`<= 90` lines)**:
   - Establish Precedence #1 (`docs/decisions/decision-ledger.md`) > Active Plans > Architecture Docs > `.verifystack/AGENTS.md`.
   - Record Adoption Tier (`light` or `full`), confirmed Hard Invariants, Shared Hub files, and exact Layer 1 commands.
2. **Update `docs/decisions/decision-ledger.md` (Append-Only)**:
   - Preserve all existing `D-XXX` entries untouched; append confirmed baseline decisions (`D-001`, etc.).
3. **Configure `.verifystack/gates.json`**:
   - Store verified non-interactive commands under `{"quality_gate_commands": [[...], ...]}` (never invoke interactive linters such as unconfigured `next lint`).
4. **Create `.verifystack/eval-benchmark.md` from `.verifystack/templates/eval-benchmark.template.md`**:
   - **In `full` mode**: Populate pinned snapshot, AI-proposed `N = 10–15` domain scenarios as agent-visible task prompts only (the scoring commands and thresholds go to the grader directory outside the repo, not into this file), and harness `replay_execution` steps from `.verifystack/profile.yaml`.
   - **In `light` mode**: Set `Status: Deferred (Light Tier)` with clear graduation triggers so the user can scale up later in seconds.

## Phase 4 — Verify & Hand Back
Run:
- `python3 .verifystack/quality_gate.py --repo-root . --static-only` (Windows: `py -3 ...`)
- `python3 .verifystack/quality_gate.py --repo-root .` (once `.verifystack/gates.json` is configured; Windows: `py -3 ...`)
- Confirm root `AGENTS.md` has `<= 90` lines and every relative link resolves.
Report exact outputs cleanly.
```

---

## Reference Templates in This Directory
- Generic workflow entry router: [AGENTS.md](../AGENTS.md)
- Dual-Mode behavioral evaluation protocol: [trace-eval](../skills/trace-eval/SKILL.md)
- Multi-Trial Offline Benchmark template: [eval-benchmark.template.md](eval-benchmark.template.md)
- Quality Gate runner template: [quality_gate.template.py](quality_gate.template.py)
- Starter Decision Ledger template: [decision-ledger.md](decision-ledger.md)
