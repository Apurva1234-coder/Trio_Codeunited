# Requirements intelligence evaluation: final review

## Verdict

The focused changes improved scope accuracy and question traceability, but the six briefs do not establish consistently excellent discovery. The strongest gains are explicit exclusion handling, source-grounded product format, and a clear separation between initial asset supply and later maintenance. Question wording and semantic deduplication remain inconsistent, so this is a partial quality improvement rather than a completed success criterion.

## Baseline weaknesses

The first six-case live run persisted explicit exclusions as included requirements. The portfolio output activated sign-in and payment components even though the client ruled out accounts and online payments. The seed-library result also triggered a lexical “sell seeds” warning despite its non-commercial scope. Question generation asked about known content supply and used title-derived wording such as “What should be included in no contact form?” The studio run produced two questions about handling extra time. A model label such as “website” could activate web pages, design, and maintenance questions without source evidence establishing a website.

These came from shared behavior: comma splitting discarded negation scope; model-proposed conflicts survived without matching source support; registry selection trusted an unverified product format; fallback generation converted every unresolved title into a question; and standard budget/timeline decisions were treated as optional context inside the same batch limit.

## Focused changes

- Negation now carries across coordinated lists, while strong contrast words reset its scope. Conflicting disposition labels require source support.
- Registry-specific slots activate only when a product format is in client evidence or was established earlier in the project. Follow-up messages retain existing format context.
- Questions linked to multiple unresolved decisions are narrowed only when wording clearly names one; otherwise they are omitted. Mechanical “what should be included / what information should…” questions are not published, and unresolved decisions remain in the backlog.
- Budget and timeline questions are added when absent and sit outside the maximum of 12 project-specific questions.
- Explicit supplied-material responsibilities are retained separately, including coordinated lists, and an answered initial-supply question is reframed as post-delivery maintenance.
- The evaluation artifact now stores the persisted brief and full requirement descriptions for new runs.

## Before and after examples

| Case | Before | Final run |
|---|---|---|
| Portfolio website | “No online payments” and “No user accounts” were included; architecture proposed payment processing and sign-in. | Contact form, accounts, and payments persisted as excluded; no payment or authentication component. Client-provided photos, written content, and logo persisted as separate facts. |
| Rehearsal studio | Two near-duplicate extra-time questions; web-related content and design questions appeared. | One extra-time question, one booking-confirmation question, and budget/timeline; no website interface after product-format evidence validation. |
| Equipment lending | Generic customer wording about “faculty approval requirement”; broad workflow gaps. | Student request details, spreadsheet migration, faculty assignment, and late/damaged-return handling are asked in client language. |
| Seed library | The evaluator flagged “sell seeds” in an explicitly non-commercial case. | No sales component was generated. A lexical forbidden-term check still reports “sell seeds” because the result contains non-commercial language; manual review identifies this as a scoring false positive. |

The system still has a portfolio weakness: it asks two similar questions about who updates content after launch, linked to separate unresolved requirement rows. The studio still has a “booking party size” decision whose value should be judged by the client’s room-capacity process. These are genuine remaining quality issues; question count is not being used as proof of improvement.

## Generalization and progressive answers

The three unseen briefs covered a volunteer repair café, an arts residency, and offline field-sample capture. The pipeline captured their main actors and workflows, retained the repair-payment and public-dashboard exclusions, and generated relevant follow-ups. One supplemental investigation failed on the field-sample case, while all three initial analyses and persisted outputs completed. The repair-café output also proposed an unrequested user-access-control decision, so generalization is not clean.

Six existing answer-path regression cases passed across different design, payment, and editing choices. They activate different follow-ups. The live evaluation runner did not perform answer adaptation for these six source briefs (`not_configured`); answer-path confidence comes from those backend tests, not the live corpus run.

## Verification and provider use

- Final six briefs: two live batches, six cases completed, zero case failures, 12 provider requests (6 initial, 6 supplemental), model `gemini-3.5-flash-lite`; 66,474 input and 29,793 output tokens; mean reported latency 14,853 ms.
- Three unseen briefs: 7 provider requests (3 initial, 4 supplemental), 26,816 input and 14,027 output tokens; zero case failures, with one supplemental pass failure.
- An earlier unbatched retry hit Gemini 503/429 limits for two cases. It is saved for transparency and is not counted as the final six-case run.
- Backend/database suite: 199 passed, 1 skipped. Frontend ESLint and TypeScript passed. Playwright reported 6/6 passing, but reused the already-running local services from the other checkout; no frontend production files changed, so this is not presented as an isolated Trio end-to-end run.
- Semantic coverage values remain lexical proxies. The qualitative findings above come from inspecting the persisted outputs and independent expectations in `client_briefs_baseline.md`; a separate human panel review has not been run.

## Remaining work

The most important unresolved issue is semantic identity across different requirement titles: two requirements can still represent one decision and publish duplicate questions. Some candidate decisions remain broader than the source supports, and the supplemental call can fail even when initial analysis is persisted successfully. These should be addressed before describing BriefReady as consistently development-ready.

## Saved artifacts

- Baseline expectations: [`client_briefs_baseline.md`](client_briefs_baseline.md)
- Original corpus: [`client_briefs.json`](client_briefs.json)
- Unseen corpus: [`client_briefs_heldout.json`](client_briefs_heldout.json)
- Final first three: [`run-20261220T222242Z.json`](results/run-20261220T222242Z.json)
- Final last three: [`run-20261220T222434Z.json`](results/run-20261220T222434Z.json)
- Unseen cases: [`run-20261220T222620Z.json`](results/run-20261220T222620Z.json)
- Initial baseline: [`run-20261220T215600Z.json`](results/run-20261220T215600Z.json)
- Rate-limited retry: [`run-20261220T221128Z.json`](results/run-20261220T221128Z.json)
