# Requirement intelligence evaluation

## Live held-out run

Run: `docs/evaluation/results/run-20261217T205816Z.json`
Dataset: `docs/evaluation/held_out_projects.json` (12 synthetic cases across 12 project categories)
Model: `gemini-3.5-flash-lite`
Provider calls: 12 successful, 0 failed
Mean model latency: 5.4 seconds (range 3.0–10.7 seconds)
Reported usage: 17,295 input tokens and 14,325 output tokens.

The same Gemini result was evaluated as a raw Gemini-only baseline and after deterministic registry augmentation. Registry-only used the case's annotated domain plus its source text, without a Gemini request. This is a first-pass comparison, not a controlled scientific benchmark: the automatically calculated values below are lexical proxies and were not human-scored.

| Approach | Explicit requirement term coverage proxy | Exact quote match | Expected component term coverage proxy | Expected question term coverage proxy | Expected dependency coverage proxy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini-only | 0.946 | 1.000 | 0.222 | 0.305 | 0.000 |
| Registry-only | 0.037 | N/A | 0.056 | 0.028 | 0.000 |
| Hybrid | 0.983 | 1.000 | 0.222 | 0.305 | 0.000 |

The exact quote metric only verifies that returned quotations occur in the source. It does not establish that a quotation semantically supports the associated claim. The assumption check found zero mentions from the limited per-case forbidden-term lists; that is not a measured hallucination rate. Component, question and dependency scores are phrase matching only. The low dependency score is a signal to inspect component dependency discovery on the held-out cases.

Human review is pending. `HUMAN_REVIEW_TEMPLATE.csv` provides a scorecard for requirement precision, critical missing decisions, evidence support, component and dependency relevance, client question quality, and answer adaptation. Do not present the proxy scores as human-reviewed accuracy.

The runner calls Gemini directly and bypasses the application cache, so cache effectiveness was not measured in this run. It also did not exercise full client-answer adaptation, PostgreSQL persistence, or browser workflows. No cost estimate is included because price metadata was not independently verified.

## Reproduction

From `backend/`, run:

```sh
uv run python scripts/evaluate_intelligence.py --live --limit 12
```

The script uses the configured default model, currently the Lite model. It does not switch to the advanced model. Each run writes a separate JSON result under `docs/evaluation/results/` and records provider failures per case.

## Next evaluation work

- Human-score a representative subset using the supplied template.
- Improve the held-out component and dependency expectations before prompt tuning.
- Add explicit answer/reconciliation cases and measure adaptation separately.
- Measure application-level cache hits using a repeat analysis through the authenticated API.
- Keep a new held-out set separate from examples used to tune the harness or registries.
