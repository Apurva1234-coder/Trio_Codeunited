# Decision handling and discovery review

The December 20 UTC evaluation compared the prior saved hybrid outputs with two new live runs of six benchmarks and two new briefs. All used gemini-3.5-flash-lite. Each live run used a fresh project per brief. Repeated briefs had code changes between rounds, so the results do not estimate same-build repeatability.

| Brief | What the final persisted output shows |
|---|---|
| Portfolio | The four pages, supplied assets, WhatsApp and exclusions survived. Two questions still ask who maintains content after delivery. Hosting was asked in the first round and absent in the second. |
| Rehearsal studio | Availability and booking extensions now get questions. The final extension question leaves the consequence for the next booking implicit. No question establishes whether existing paper bookings need transferring. |
| Equipment lending | Faculty approval is captured. Spreadsheet integration still appears as confirmed despite evidence establishing only ownership. The earlier generated question about customers requesting a faculty approval workflow disappeared after narrowing the backend fallback. |
| Editorial platform | Concurrent editing during review gets attention. Reapproval after a post-approval revision is still missing. One question combines notification and editing permissions. |
| Smart irrigation | The first round asked what stops automatic irrigation. The final round asks what stops manual pumping but loses the automatic stop decision. Its offline question asks the client to choose local-only control. |
| Seed library | Rare seed limits and member identification get questions. “Seed borrowing” persists, and the intended digital product is unclear. |
| Oral history archive | The staff review question is actionable. Two near-identical questions presume physical consent cards must be incorporated. |
| Ceramics workshop | Questions cover collection notifications, firing failures, kiln compatibility and drop-off information. These would help staff explain the actual process. |

## Changes and limits

The existing supplemental call receives a provisional decision list. It can withdraw a provisional unsupported confirmation or identify two missing decisions with the same answer. The backend validates their titles and retargets candidate links before persistence. Accurate model judgments remain necessary. Candidates added during investigation have less review than the initial extraction, and backend enrichment and title matching can still affect the result.

The backend now limits negation scope across independent predicates, flags exclusion disagreements for review, accepts contextual questions beginning with ordinary information requests, and selects commercial slots by linked identity. It retries failed investigations, respects an existing empty questionnaire and preserves written answers with notes in the source used for evidence offsets. The frontend separates exclusions in the brief export and describes the actual empty question state.

## Evidence and verification

- [First six](results/run-20261220T225244Z.json) and [first fresh pair](results/run-20261220T225303Z.json) used 16 provider requests.
- [Final six](results/run-20261220T225520Z.json) used 12 requests, 69,721 input tokens and 22,728 output tokens. Mean reported latency was 10.67 seconds per case. [Final fresh pair](results/run-20261220T225612Z.json) used 4 requests, 21,901 input tokens and 6,466 output tokens, averaging 9.02 seconds. No case failed in these batches. These runs preceded the final review-state flag for exclusion disagreements.
- [Two live answer paths](review_answer_paths.json) used six additional provider requests. An isolated FastAPI process, a migrated temporary PostgreSQL instance and an authenticated freelancer published real questionnaires. A separate unauthenticated client submitted each written answer and note. The concrete budget resolved the decision and the undecided answer left it open. Previous confirmed requirements retained their descriptions and status.
- Backend suite passed 203 tests with the opt-in PostgreSQL test skipped. That test passed separately on PostgreSQL 17 after the fixture explicitly supplied the platform decision it asserted. Frontend lint and production build passed. Six browser tests passed against an isolated Next.js process with mocked API routes. The tests and local HTTP workflow do not verify a public deployment. A preliminary attempt to run all Alembic migrations on SQLite failed at an unsupported constraint alteration.
- The live evidence supports specific lifecycle fixes. It leaves overall semantic reliability and discovery completeness unproven. Independent human scoring and a same-build repeated-run study remain outstanding.
