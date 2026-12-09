---
type: principle
id: no-test-weakening
read_when: "Before modifying assertions, thresholds, skip flags, or CI/hook gates"
enforcement: hard
title: "Never Weaken Tests or Gates to Force Pass"
audience: [execution, verifier]
---

# Principle: Never Weaken Tests or Gates to Force Pass

Turning a failing check green by relaxing the check destroys verification integrity.

- Forbidden without explicit human approval recorded in `decision-ledger.md`:
  - Increasing tolerances/timeouts solely to hide instability or slow regressions.
  - Adding `@skip` / `xit` / `|| true`, loosening assertions, or commenting out failing E2E assertions.
  - Bypassing Git hooks (`--no-verify`) or suppressing `quality_gate` failure thresholds.
- Automated anti-tamper checks in [quality_gate.template.py](../templates/quality_gate.template.py) flag diff changes touching both production code and gate tolerances.
