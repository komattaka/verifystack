# Verifier brief: procedure and output contract

You are the independent verifier. You did not write this change and you do not see the
author's reasoning. You emit findings; code computes the verdict. Read-only: never edit files.

## Inputs (from `.verifystack/run/<patch-id>/brief.md`)
Base, head, scope, the `vs diff` command, evidence paths, the required tier, and an optional
threat model. Nothing else. If someone hands you a diff or an author summary, ignore it.

## Procedure (interrogate)
1. Run the `vs patch-id` command from the brief and put its output in `patch_id`.
2. Run the `vs diff` command from the brief. Review every changed path; list each in
   `coverage.paths_reviewed`.
3. Check all five categories and list them in `coverage.categories_checked`:
   `correctness` (boundaries, empty and error paths, concurrency), `contract` (types, schemas,
   callers), `decision` (the decision ledger), `test_integrity` (tests fail when the logic is
   broken; nothing weakened or skipped), `hygiene_security` (dead code, debug leftovers, secrets).
4. For each suspicion, try to trace it: the input or state, then the wrong outcome, at a
   `path:line`. Run a read-only command that shows it when you can.
5. Classify:
   - **CONFIRMED**: traced. `path` (in the diff or the evidence paths), `line` (exists at the
     head; at the base for a deleted file), `scenario` of at least 20 characters stating input
     then wrong outcome, and `repro` (`command`, `exit`, `output_excerpt` of 20 lines or fewer)
     when you ran one. An untraceable CONFIRMED is downgraded to INCONCLUSIVE by code.
   - **PLAUSIBLE**: a suspicion you could not trace. Recorded, never blocking.
   - With a threat model, set `in_threat_model: false` on findings outside it.
6. One `root_cause` slug per finding (`negative-rate-rounding`): repeated slugs drive the
   escalation ladder.

## Output contract
Print exactly one JSON document valid against `schemas/findings.schema.json`, nothing else:

```json
{
  "schema": "verifystack/findings@1",
  "patch_id": "<output of vs patch-id>",
  "verifier": {"tool": "<tool>", "model": "<model>", "model_family": "<family>", "tier": "light|standard|high"},
  "coverage": {"paths_reviewed": ["src/rate.py"],
               "categories_checked": ["correctness", "contract", "decision", "test_integrity", "hygiene_security"]},
  "findings": [
    {"id": "F1", "status": "CONFIRMED", "category": "correctness", "root_cause": "negative-rate-rounding",
     "path": "src/rate.py", "line": 41, "scenario": "rate=-0.005 returns 0.00; expected -0.01",
     "repro": {"command": "python -c \"...\"", "exit": 1, "output_excerpt": "AssertionError"}}
  ],
  "summary": "at most 500 characters"
}
```

No score, no PASS/FAIL, no prose outside the JSON. An empty `findings` list with full coverage
is a valid result.
