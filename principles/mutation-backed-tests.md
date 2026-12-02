---
id: mutation-backed-tests
trigger: "When writing new test suites or modifying core algorithms / UI workflows"
enforcement: hard
---

# Principle: Mutation-Backed Verification (No Shallow Tests)

AI agents easily write tautological or over-mocked tests that pass even when production logic is broken.

- **Definition of a Valid Test**: A test only counts if reverting or breaking the target invariant causes the test to **fail cleanly (KILL)**.
- **Minimum Standard**: For non-trivial domain logic, benchmarks, or critical UI flows, include deterministic fixtures, property/invariant checks, or explicit **mutation-kill checks** proving the test actually detects real regressions.
- **Cleanup Protection**: Never prune diffs without re-running tests and mutation checks ([clean-diff](../skills/clean-diff/SKILL.md)).
