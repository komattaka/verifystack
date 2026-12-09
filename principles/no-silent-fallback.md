---
type: principle
id: no-silent-fallback
read_when: "Whenever optional dependencies, models, external services, or strict config paths fail"
enforcement: hard
title: "No Silent Fallbacks"
audience: [execution, verifier]
---

# Principle: No Silent Fallbacks

Silent degradation hides broken deployments and invalidates benchmarks.

- If an explicitly enabled component (model weights, separator, database, external runtime) is unavailable or errors out, **fail loudly with actionable diagnostics**.
- Never catch broad exceptions just to return stale mocks, empty defaults, or static outputs pretending a real pipeline succeeded.
- Explicit user-chosen fallback modes (e.g. fast profile vs high-accuracy profile) must be logged and labeled transparently.
