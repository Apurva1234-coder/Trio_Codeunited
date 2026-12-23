# Bounded breadth exploration experiment

The experiment adds an internal queue and visited set to the existing project_context:breadth target. Three layers contain exact-source-supported confirmed or unclear requirements, linked capability/workflow proposals, and linked unresolved client decision leads. Shared nodes retain multiple parents. The serialized plan visits at most 48 nodes across three levels, with independent roots processed first. Missing registry entries are allowed. Investigation leads remain candidate planning data. Existing persistence, evidence validation, question selection and API call structure remain in use.

Harness version is 0.19.0. Gemini receives instructions to inspect major activities first, trace meaningful behavior and exceptions, clarify prerequisite scope, discover omissions from source, and return one decision per question. Broad initial functionality remains eligible when unclear. The plan's exact quotation checks establish provenance and do not prove semantic entailment.

## Persisted output comparison

Comparison uses the saved pre-experiment six-case run at harness 0.18.0 and a fresh live run with gemini-3.5-flash-lite, temperature 0.1 and unchanged thinking configuration. Initial extractions were regenerated. Variation between those initial extractions, provider retries and intermediate graph corrections during the run prevent causal attribution to BFS alone.

| Case | Before | After and assessment |
|---|---|---|
| Portfolio | Two content maintenance questions. Four individual pages recorded. | Still two maintenance questions. The page list became a broad unclear Pages and content row. The initial extraction and downstream normalization still lose precision. |
| Studio | Asked availability and extensions, plus party size. | “What administrative capabilities does the receptionist need in the new digital system?” is useful. Availability is absent from the final question batch, and the effect of an overrun on the next booking remains implicit. |
| Equipment lending | Spreadsheet integration confirmed from possession. | Still confirms “Existing spreadsheet import or migration”. Its maintenance question presumes migration. Asking about collection windows adds specificity but does not repair the unsupported claim. |
| Magazine | Asked about editing during review and rejection. | Submission formats, rejection and publication handover remain. Concurrent editing during review disappeared. Reapproval after an approved article changes is still absent. |
| Irrigation | Asked manual pump duration. The offline question proposed local-only control. | “How should the system determine when to stop watering once irrigation is started?” recovers a consequential decision. “How should the system operate locally when internet connectivity is lost?” leaves behavior more open, though it still presumes local operation. Sensor failure and automatic/manual precedence remain absent. |
| Seed library | Borrowing framing and a question about initial seed inventory. | Taking and donation tracking replaces borrowing in the main row. “Seed return verification rule” and question wording still risk treating donation as a required return. Intended software scope remains insufficiently established. |

Two previously unused briefs were written before their live run. Theatre costume alterations preserved supplied budget and timeline without asking again. It asked team permissions, but confirmed notebook migration without a request and missed what role changes do to approved fitting work. Museum loans asked how damage and receipt acknowledgments should be handled. Existing photographs stayed an availability fact with a separate usage question. Dispatch/arrival tracking was not retained as its own confirmed requirement. These are mixed outcomes.

## Verification and API use

- Full backend suite passed 205 tests, with the opt-in PostgreSQL test skipped. After adding one further traversal test, all 66 discovery tests passed. Tests cover unclear roots, independent breadth, shared proposals and leads, exclusions, answered/developer-owned leads, bounds and candidate immutability. Existing answer-handling regressions passed in the full suite.
- Pre-experiment six cases used 12 requests, 69,721 input and 22,728 output tokens, averaging 10.67 seconds per case.
- Experiment six cases used 16 physical requests, including retries, with 72,635 reported input and 20,631 output tokens, averaging 17.27 seconds. All six persisted successfully.
- Two new cases used 5 physical requests, including a retry, with 24,674 input and 10,381 output tokens, averaging 22.81 seconds. Both persisted successfully.
- Retry failures can consume unreported tokens. The reported token counts come from successful provider usage metadata. Two logical analysis calls remain, with existing bounded provider retries.
- An additional repeat of the prior archive/workshop corpus was run and saved separately. Higher thinking levels were not tested. Frontend and database implementation did not change. A public deployment was not tested.

## Artifacts and conclusion

[Before six](results/run-20261220T225520Z.json), [BFS six](results/run-20261221T105700Z.json), [new theatre and museum cases](results/run-20261221T105645Z.json), [new corpus](bfs_unseen.json), and [reconstructed exploration plans from saved initial candidates](bfs_plans.json) include actual requirements, questions, workflows, architecture and generated briefs. Reconstructed plans reflect the final code. Early cases in the live batch preceded the final correction for excluded evidence and explicit workflow decision links.

BFS supplies a bounded review order. These outputs do not demonstrate reliable improvement in discovery depth, semantic accuracy or deduplication. Unsupported confirmations and later normalization still dominate several failures. This experiment should remain provisional pending repeated comparisons with identical initial candidates and independent human review.
