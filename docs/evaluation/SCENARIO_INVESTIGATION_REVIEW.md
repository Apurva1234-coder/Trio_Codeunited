# Scenario investigation review

The implementation keeps the existing extraction and single supplemental operation. The existing requirement targets, capability patterns and bounded breadth exploration provide the investigation map. Harness 0.21.0 asks the supplemental model to trace prerequisites, actor handovers, changes after approval and consequential failures. Four short examples show the method and explicit exclusions.

The structured candidate now carries optional investigation assessments with answered, unresolved, dependent and not_applicable states. They are model observations requiring review. The backend validates activity references, unresolved decision references and dependent prerequisites. Missing assessments remain unassessed. Validated observations and validation issues persist under the existing analysis/cache gap_investigation.coverage metadata. They never increase readiness or confirm requirements. No migration is needed.

Questions linked to several decisions remain ineligible unless an explicit assessment identifies exactly one of those decisions. Word overlap no longer guesses the target. A focused regression covers both ambiguous rejection and explicit mapping.

## Controlled development comparison

[The eleven-case report](results/scenario-investigation-comparison.json) holds initial Gemini candidates fixed and runs both instruction variants through isolated persisted Hybrid API workflows. Both variants use the same current backend and gemini-3.5-flash-lite settings. Only supplemental instructions vary. This measures the prompt addition within the current pipeline and cannot establish improvement over an earlier deployed backend. Sources include portfolio, rehearsal booking, equipment lending, editorial work, irrigation, seed lending, audio archives, kiln scheduling, costume alterations, museum loans and sticker editing. These are development examples. Each pair has one sample and independent human semantic review is pending.

The baseline used 11 provider requests, 82,791 input tokens and 10,454 output tokens, averaging 3,940 ms per supplemental operation. The scenario variant used 12 requests including a retry, 87,015 input tokens and 12,302 output tokens, averaging 5,097 ms. Every persisted run completed. These exclude historical extraction costs. Cache effectiveness was not measured because each variant creates an isolated project.

Useful observed changes include the following.

- Rehearsal booking gained a question about who configures available operating hours, alongside capacity and confirmation decisions.
- Editorial work distinguished direct editing from suggestions, submission prerequisites and version recovery permissions.
- Costume alterations gained “What should happen to ongoing alteration work if a designer rejects fitting notes?” and an explicit question about measurement maintenance responsibility.

Failures remain visible in final persisted outputs.

- The portfolio case repeats content maintenance across differently named decisions.
- Equipment lending combines notification and rejection behavior in one question.
- Kiln handling still emphasizes recording and notifying about failures rather than deciding what happens to customer work.
- Museum photographs are treated as something to integrate in the revised question, even though availability alone does not request use.
- Seed lending lost a checkout/return question present in the baseline.
- Sticker questions did not change and retain redundant creation detail.

[A separate fixed-extraction bakery pair](results/scenario-bakery-comparison.json) returned the same final seven questions in both variants. Its source mentions cake browsing, custom-order contact, a fox mascot and current Instagram maintenance. It does not contain pickup selection or promised photo supply. This run cannot verify those additional facts. The baseline used one request, 6,728 input tokens, 1,001 output tokens and 3,655 ms. The scenario pass used one request, 7,201 input tokens, 940 output tokens and 3,497 ms.

The results demonstrate useful discoveries in some domains and better visibility into reported concerns. They do not establish a consistent semantic improvement. Further work should address decision duplication and how model assessments reach the final question queue. Adding more instructions or recursive calls has no demonstrated justification from this sample.

## Verification and limits

The full backend suite passed with the provider key disabled, with 211 tests passed and one opt-in PostgreSQL test skipped. Ruff, frontend lint, TypeScript checking and the production build passed. Six Playwright browser tests passed with mocked APIs, including the developer/client journey and graph layout stress. Live evaluation separately exercised actual Lite inference and isolated SQLite persistence. PostgreSQL integration and independent human review were not performed for this slice.

The paired report saves exact measured instructions. A later small instruction clarifies exact activity labels and assessment provenance, and a regression-tested mapping improvement accepts explicit single-decision references. Those final adjustments are not included in the eleven-case measured results. The bakery pair includes them.

## Research guidance

[ReqElicitGym](https://arxiv.org/abs/2602.18306) documents incomplete elicitation in a website benchmark. [OntoAgent](https://arxiv.org/abs/2605.05828) reports benefits from selecting concerns using an experience ontology in its website experiments. [Follow-up question generation](https://arxiv.org/abs/2507.02858) studies guidance based on interviewer mistakes. These motivate the experiment. Their numerical results are not BriefReady accuracy estimates.
