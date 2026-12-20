# Requirement intelligence evaluation

## Corrected live evaluation

Live run: [`run-20261218T060400Z.json`](results/run-20261218T060400Z.json)
Current-pipeline replay with manually reviewed dependency aliases: [`run-20261218T060725Z.json`](results/run-20261218T060725Z.json)
Dataset: [`held_out_projects.json`](held_out_projects.json), 12 synthetic cases across 12 categories
Model: `gemini-3.5-flash-lite`

The live run made 12 provider calls, all successful, with a mean model latency of 5.75 seconds. Provider usage was 17,859 input tokens and 20,783 output tokens. Each candidate was then evaluated through three isolated project records and the normal analysis, persistence, architecture, readiness, and questionnaire endpoints (36 approach runs total).

The saved reports above predate the V4 targeted gap-investigation operation. Since that operation was added, the current evaluation runner has explicitly isolated its approaches:

- **Gemini-only:** raw model candidate, registry requirement augmentation and registry architecture components disabled; the hybrid targeted gap pass is also disabled.
- **Registry-only:** no provider response; deterministic domain/source rules feed the same application workflow, with no targeted model pass.
- **Hybrid:** raw model candidate plus registry augmentation and components. A live run may perform one bounded targeted pass. Replay disables that pass so it never requires a provider.

Scoring reads final persisted state. The earlier report did not satisfy this: the Gemini-only path could include registry components, and question scoring used model candidates instead of the final questionnaire. The current runner also disables the V4 second pass for both baselines, preserving a genuinely separate candidate path. It records initial provider retry attempts and hybrid supplemental requests, token usage and latency. The replay format preserves complete validated candidate payloads (including evidence and options) so they can be replayed without a provider call.

## Current results and limits

The following are lexical coverage proxies over persisted output, not semantic accuracy. Dependency matching compares directed canonical component pairs; expected aliases in the dataset were manually mapped for the inventory and marine-acoustics cases. Human review remains necessary.

| Approach | Requirement coverage proxy | Component coverage proxy | Final question coverage proxy | Dependency precision proxy | Dependency recall proxy |
|---|---:|---:|---:|---:|---:|
| Gemini-only | 0.925 | 0.056 | 0.056 | 1.000* | 0.333 |
| Registry-only | 0.037 | 0.056 | 0.028 | N/A | 0.000 |
| Hybrid | 0.942 | 0.222 | 0.056 | 0.667 | 0.667 |

\* Gemini-only precision is based on one persisted dependency edge; that edge matched the annotated marine-acoustics relationship. The hybrid matched the annotated inventory and marine edges, but missed the two expected team-subscription dependencies. Registry-only produced no edge for the annotated cases.

The previous all-zero dependency score was not evidence that the graph contained no dependencies: it came from phrase-based scoring instead of checking final persisted edges. The corrected cases use manually reviewed canonical aliases and score persisted directed edges. The current live candidate produced the annotated inventory and marine edges in the hybrid approach; it still missed both annotated team-subscription edges. Earlier live attempts also returned a mismatched custom dependency key for the marine case, which the backend correctly refused to resolve; the exact-key harness instruction is now in place. This three-case sample remains too small to establish broad dependency quality.

The answer-adaptation check exercises a published link and real public response endpoint. In the registry-only sticker case, the Android answer changed the supported-platform requirement from Missing to Confirmed and removed its linked blocker (1 to 0). Readiness stayed at 0 because other project decisions remain unresolved. The resulting follow-up batch was generic (timeline, objective, scope, target users), not tightly focused on sticker creation. In the Gemini-only and hybrid cases, the supported-platform decision was not discovered, so no answer could be submitted. This is a concrete discovery and follow-up relevance failure that needs work.

Question coverage remains especially weak as a lexical proxy: semantically equivalent wording such as “Which phones should the app support?” does not match the annotation “platform.” The reported question scores should not be read as question usefulness. Human review should score whether the final questions resolve the intended decisions, use understandable language, avoid repetition, and follow client answers.

Other observed limitations include the hybrid team-subscription graph retaining only a website interface and missing expected payment/data dependencies. This suggests current hybrid architecture discovery still misses some requirements on held-out cases. Zero forbidden-term matches is not a measured unsupported-claim rate. Exact quotations establish source presence, not semantic support.

## Reliability checks

- Fixed question-batch selection to stop cleanly when reviewed questions already fill the batch; added regression coverage.
- Added stable option values for model-proposed questionnaire choices and rejected duplicate values.
- Added a candidate serialization round-trip test so replay retains the evidence and structured options used by validation.
- Browser layout stress used branching synthetic graphs of 5, 15, 30, and 55 components; the Playwright overlap assertions passed.
- The full backend suite skips its opt-in PostgreSQL test when `POSTGRES_TEST_DATABASE_URL` is unset. I separately ran that integration test against a fresh, temporary `postgres:17-alpine` Docker database: **1 passed**. The container and its data were removed afterward; the configured application database was not used.
- Application cache effectiveness was not measured; the comparative runs use separate isolated projects.
- Human review of the corpus has not been completed. Proxy-based comparisons are not a substitute for the supplied human scorecard.

## Reproduction

From `backend/`:

```sh
uv run python scripts/evaluate_intelligence.py --live --limit 12
uv run python scripts/evaluate_intelligence.py --replay ../docs/evaluation/results/run-20261218T060400Z.json --limit 12
```

A live run calls the configured Lite model for the initial candidate and may call it once more for the hybrid targeted-gap pass. The report counts provider attempts including bounded retries for both operations. Replay makes no provider calls and sends saved candidates through the current persistence pipeline. Replay output records zero current `provider_calls`; original candidate token counts are reported separately as replayed usage.

## Current pipeline replay (2026-12-20)

Replay: [`run-20261220T113206Z.json`](results/run-20261220T113206Z.json), using the saved 12-case candidate set above through the current persistence pipeline. All 12 cases completed (36 approach runs), with **0 provider calls**; the report separates prior candidate-generation token totals from current replay usage. Answer adaptation submitted in the Registry-only and Hybrid runs wherever the annotated decision and option were present. This replay had no V4 supplemental Gemini pass and provides no semantic-quality measurement. Its persisted-output term-overlap fields remain lexical proxies.

## Next evaluation work

- Human-score a representative subset with [`HUMAN_REVIEW_TEMPLATE.csv`](HUMAN_REVIEW_TEMPLATE.csv).
- Expand annotated dependency pairs and aliases, especially for payment, storage, and conditional relationships.
- Add answer-adaptation scenarios for multiple domains and score whether follow-ups target newly unresolved decisions.
- Improve hybrid discovery for decisions already explicit or implied by the source, without adding unnecessary questions.
- Measure application cache hits through repeat API analysis.
- Keep tuning cases separate from held-out evaluation cases and report live provider failures without replacing them with mocked success.
