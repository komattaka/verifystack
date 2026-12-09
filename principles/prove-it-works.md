---
type: principle
id: prove-it-works
read_when: "Before claiming any bugfix, feature, build, or refactor is complete"
enforcement: hard
title: "Prove It Works with Runtime Evidence"
audience: [execution, verifier]
---

# Principle: Prove It Works with Runtime Evidence

"Tests pass in theory" or "compiles cleanly" is never proof of runtime behavior.

- **Required Evidence**: Observed command output after the *final* edit covering the changed behavior (unit test, integration request, headless browser E2E, or deterministic reproduction run).
- **Zero Fabrication**: Cite only file paths, symbols, metrics, and error counts directly observed in tool output.
- **Measured vs Inferred**: Prefix untested hypotheses as **Inferred** and verified execution results as **Measured**.
- **UI Rule**: UI/rendering changes require real DOM/canvas/interaction verification (console error = 0, network error = 0), not just typechecking.
