---
type: principle
id: explain-the-number
read_when: "Whenever reporting accuracy, latency, benchmark gains, or tuning numeric parameters"
enforcement: hard
title: "Explain the Number & Prevent Evaluation Leakage"
audience: [reasoning, execution, researcher, verifier]
---

# Principle: Explain the Number & Prevent Evaluation Leakage

Numbers without causal explanation and split hygiene create false confidence.

1. **Explain What Moved & Why**: State dataset split, sample size, baseline vs current delta, and the mechanism that explains the movement (both improvement and tradeoff).
2. **Split Integrity**: Never tune parameters or thresholds on a `test` split. Tune only on `train`/`val`/`dev`, then measure held-out `test` once.
3. **Evaluator Isolation**: Never mix changes to evaluation/harness code and production pipeline code in the same commit ([experiment.md](../playbooks/experiment.md)).
4. **No Post-Hoc Alignment Hacks**: Never warp primary metrics or add hidden tolerance searches to inflate scores.
