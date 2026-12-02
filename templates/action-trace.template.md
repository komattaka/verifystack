# Action Trace: `<Task ID & Short Title>`

> **Recording Policy**: Record only actually executed commands, edited files, exact outputs, failures, retries, and deviations. Never fabricate missing steps or smooth over errors. Keep this structure uniform even across context-compaction boundaries.

---

## 1. Pre-Flight Lease
- **Start Time**: `YYYY-MM-DD HH:MM TZ`
- **Selected Playbook**: `<playbook-name>` (`blast-radius` rationale: `<why>`)
- **Write Scope**:
  - `<path/glob>`
- **Frozen Contracts**: `<paths / running daemons untouched>`
- **Deferred Human Actions**: `<irreversible or approval-gated actions withheld, or None>`

---

## 2. Chronological Execution Log

| Timestamp (TZ) | Playbook Phase | Exact Command / Edit | Observed Result (Exit / Count / Timing) | Deviation / Rationale |
|---|---|---|---|---|
| `HH:MM` | Discovery | `<command or files read>` | `<factual finding>` | `None` |
| `HH:MM` | Implementation | `<files created/edited>` | `<exact delta / check>` | `<why if deviated>` |
| `HH:MM` | `clean-diff` + Layer 1 | `<unit / mutation / tsc / build / e2e>` | `<pass/fail counts & timing>` | `<note any skipped/unconfigured tool>` |
| `HH:MM` | Layer 2 Audit | `LLM-as-a-Verifier` subagent (`<role>`) | `<score / verdict>` | `None` |
| `HH:MM` | Ship / Push | `<commit hash / push / gates>` | `<gate scores & final state>` | `None` |

---

## 3. Failures, Retries & Tool Friction
- Document every failed attempt, interactive CLI trap, unexpected warning, or missed item caught later (write `None` if zero occurred):
  - `<Timestamp> — [Category: Build | E2E | Lint | Audit Gap] <What failed or was missed> -> <Root cause> -> <Fix & re-verification result>`

---

## 4. Verbatim Layer 2 `LLM-as-a-Verifier` Scorecard
```text
# LLM-as-a-Verifier Scorecard
- Verdict: PASS | BLOCK
- Total Score: XX / 100
- Criteria Breakdown:
  - Correctness & Edge Cases: XX/20 — ...
  - Contract & Semantic Conflict: XX/20 — ...
  - Decision & Principle Compliance: XX/20 — ...
  - Test & Mutation Integrity: XX/20 — ...
  - Diff Hygiene & Security: XX/20 — ...
- Blockers (if any):
  - None
```
- **Non-Blocking Findings & Follow-up Decision**: `<exact file:line items resolved now vs. explicitly deferred>`

---

## 5. Playbook Compliance Matrix

| Expected Playbook Step | Executed? | Evidence | Deviation & Cause |
|---|---|---|---|
| Pre-Flight Lease & Ledger Read | `Yes \| No` | `<ref>` | `None \| <explanation>` |
| Bounded Surgical Edits | `Yes \| No` | `<diff stat>` | `None \| <explanation>` |
| `clean-diff` Before Final Verification | `Yes \| No` | `<checks>` | `None \| <e.g., ran after initial E2E then re-verified>` |
| Layer 1 + Layer 2 Dual Verification | `Yes \| No` | `<score & pass counts>` | `None \| <explanation>` |
| Atomic Commit & Gate Push | `Yes \| No` | `<commit & gate score>` | `None \| <explanation>` |
