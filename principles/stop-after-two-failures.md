---
id: stop-after-two-failures
trigger: "When a verification step, build, test, or push gate fails twice for the same root cause"
enforcement: hard
---

# Principle: Stop After Two Consecutive Failures

Endless trial-and-error loops waste quota, corrupt working trees, and mask architectural mismatches.

1. **Attempt 1**: Diagnose tool output accurately and apply a targeted fix.
2. **Attempt 2 Failure -> STOP**: If the same gate/command fails a second time for the same underlying cause, **halt immediately**.
3. **Report Structured Facts**: State what failed, exact error logs, what assumption proved false, and the 2+ concrete options for the user or `reasoning` tier to decide. Never brute-force a third workaround or weaken checks to force green.
