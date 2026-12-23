# Roadmap

The implementation target is one integrated text-first workflow. Detailed contracts, gates, acceptance cases, and tests are in [END_TO_END_TEXT_WORKFLOW_PLAN.md](docs/END_TO_END_TEXT_WORKFLOW_PLAN.md).

## Existing baseline — implemented before this roadmap

- [x] Pasted-text project intake and source preservation
- [x] Gemini structured candidate extraction and modular prompt files
- [x] Exact quote verification and confirmed/unclear/missing classifications
- [x] Stable requirement reconciliation, manual-field protection, source evidence, and conflict records
- [x] Separate extraction cache, analysis snapshots, and revisioned brief drafts
- [x] Editable requirements and brief, clarification questions, copyable checklist
- [x] SQLite tests, opt-in PostgreSQL concurrency/rollback test, migrations, CI

These items describe current repository state; they are not a claim that they were created during a future hackathon build window. Preserve and disclose the genuine history.

## Milestone A — Canonical contracts and registries

- [x] Review and finalize the [canonical domain contract draft](docs/CANONICAL_DOMAIN_CONTRACTS.md)
- [x] Finalize stable requirement, decision, capability, component, relationship, question, and revision contracts
- [x] Add validated versioned generic, website, mobile, e-commerce, SaaS, and internal-tool registries plus capability aliases
- [x] Test applicability, aliases, conditional slots, and graceful generic fallback in the real text-analysis workflow
- [x] Add durable project revisions and change records before client answers and approvals

## Milestone B — Requirements to architecture and blockers

- [x] Persist evidence-mapped capabilities and reviewable logical architecture proposals
- [x] Resolve registered components and typed dependencies deterministically
- [x] Expose graph and blocker APIs backed by canonical project state
- [x] Render the actual graph in the frontend with requirement links and blocker explanations
- [x] Separate capability proposals, component developer review, and component readiness states
- [x] Require confirmed traceability, no unresolved blocker, and developer approval before a component is ready to develop
- [x] Report unassessed/rejected component counts separately so they do not inflate architecture readiness
- [ ] Add evidence-linked, developer-reviewable Gemini component proposals alongside known registry components
- [ ] Validate hard, optional, and conditional component dependency proposals; retain them across recalculation
- [x] Validate registry dependency cycles and project graph references; retain manually reviewed component overrides through recalculation

## Milestone C — Developer-reviewed client questions

- [x] Generate a short prioritized batch from unresolved decisions, with blocker-aware ranking
- [x] Add versioned human-reviewed everyday-language templates with canonical options
- [x] Keep vague quality preferences such as “easy to use” unresolved and ask what should be easy for users to do
- [x] Allow editing, reordering, removing, and reviewing a persisted question draft tied to a project revision
- [x] Add the first deterministic capability-activated follow-up requirements and questions for account recovery, synchronization, and online payment handling
- [x] Resolve explicit image-generation scope separately from ordinary image editing
- [x] Activate manual sticker editing follow-ups only after the client selects manual editing
- [ ] Expand conditional branching to broader domain/capability combinations
- [x] Publish reviewed question drafts through scoped public questionnaire links

## Milestone D — Secure client feedback loop

- [x] Add authentication, memberships, and project-level authorization
- [x] Add scoped, hashed, expiring, revocable questionnaire links
- [x] Process known structured answers deterministically; preserve ambiguous answers for review
- [x] Reconcile responses transactionally with source evidence, idempotency, and stale-version checks
- [x] Recalculate architecture and blockers and refill the next focused question batch

## Milestone E — Recalculation, approval, and final brief

- [x] Recalculate affected capabilities, architecture, blockers, and explainable readiness
- [x] Generate editable briefs with current canonical requirements, architecture proposals, and blockers
- [x] Record explicit client approval or change requests and mark approval stale after material scope/brief changes
- [x] Verify the workspace and client response/approval path with Playwright

## Deferred until the text loop is verified

- [ ] PDF, image, audio, and video ingestion
- [ ] Automatic project pricing

## Intelligence validation and multilingual clarification — in progress

- [x] Run a bounded held-out corpus through isolated persisted Gemini-only, registry-only, and hybrid workflows
- [x] Correct bounded retries for structured-output validation failures
- [x] Add six-language client questionnaire selection and versioned static interface strings
- [x] Add project-scoped persistent dynamic-translation cache and original/translated answer provenance
- [x] Keep structured answers on canonical option IDs without reverse translation
- [x] Preserve written answers as pending when translation is unavailable
- [ ] Obtain gated IndicTrans2 checkpoint access and run actual CPU model inference benchmarks
- [ ] Complete qualified-speaker translation review and multilingual browser acceptance tests
- [ ] Document a measured hosting plan after model resource benchmarks

Held-out V3 results are documented in [V3_HELD_OUT_REVIEW.md](docs/evaluation/V3_HELD_OUT_REVIEW.md). The evaluation used lexical overlap proxies; human semantic review is still needed. Model setup and the current gated-weight blocker are documented in [INDICTRANS2.md](docs/translation/INDICTRANS2.md).

## Requirement Intelligence Engine V2 — in progress

- [x] Audit and fix verified CORS, multiple-choice, and ambiguous-answer reliability defects
- [x] Add canonical applicability and capability-parent provenance with an additive migration
- [x] Add bounded, idempotent three-valued capability expansion and stable derived decision IDs
- [x] Recalculate derived requirements, architecture, questions, and readiness after structured client answers
- [x] Compose verified secondary domains and deduplicate shared requirement slots
- [x] Persist evidence-backed business/user goals and link requirements to stable goals
- [x] Include goal evidence and requirement-to-goal traceability in the brief and review UI
- [x] Persist source-verified user workflow candidates with stable requirement links and developer-review state
- [x] Link workflow candidates to stable, evidence-backed project goals
- [x] Include workflow steps, outcomes, exceptions, and source evidence in the editable brief
- [x] Let developers edit workflow steps and failure scenarios, then approve or exclude inferred workflows
- [x] Stale earlier client approval when a workflow is materially reviewed or changed
- [x] Add an end-to-end appointment-booking capability with decisions, questions, architecture, and client-answer follow-up
- [x] Keep active and historical capability supporters separate and combine shared-slot activation order-independently
- [x] Propagate hard dependency blockers downstream with traceable paths
- [x] Keep inactive and explicitly excluded historical decisions out of active blocker generation
- [x] Use propagated blockers consistently for initial and follow-up question ranking
- [x] Recalculate deterministic derived state after workflow review changes
- [x] Mark empty architecture readiness as unassessed
- [x] Keep component readiness independent from developer approval
- [x] Validate Gemini-discovered custom components against canonical requirements and exact source evidence
- [x] Persist typed custom component dependency proposals without promoting them to approved architecture
- [x] Preserve AI proposals and their relationships across deterministic recalculation
- [x] Attach active clarification question text to blocker traces
- [x] Replace fixed graph columns with ELK layout and architecture/dependency/blocker/traceability views
- [x] Derive missing exception decisions and scenario-specific questions from developer-accepted workflows, retaining history when inactive
- [ ] Add a distinct workflow-coverage readiness measure and replace deferred questions in a full batch by shared priority
- [ ] Broaden capability coverage through additional reviewed modules
- [ ] Add goal decomposition, workflow, quality-attribute, and project-specific semantic gap discovery
- [ ] Improve transitive blocker explanations and answer-driven branch coverage
- [ ] Build held-out evaluation cases and compare the current hybrid approach with baselines
- [ ] Verify representative V2 journeys with live-model and browser tests without treating mocked results as AI quality evidence
- [ ] Resolve/review custom proposal dependencies that refer to registered components inactive in the current project
- [ ] Add layout stress tests and held-out graph evaluation at 5, 15, 30, and 50+ nodes
- [x] Verify one unfamiliar-domain live component-discovery path through structured output and evidence validation
- [ ] Complete held-out live Gemini component-discovery evaluation and document model quality across varied domains

Current implementation and verification details are recorded in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Requirement Discovery V3 — active slice

- [x] Separate requirement records from explicit implementation decisions in the candidate and persisted contracts.
- [x] Keep finite mobile platform choices unresolved unless source evidence supports Android/iOS values.
- [x] Validate semantic capability proposals against project evidence and canonical requirements; preserve novel proposals as review-required and project-scoped.
- [x] Add reusable account sign-in, recurring-billing collection, and storage-entitlement decisions with client-facing question templates.
- [x] Avoid proposing a payment integration solely because recurring billing is present.
- [x] Include domain, capability, and component registry versions in extraction cache identity.
- [x] Show decision kind and semantic capability proposal evidence in the workspace.
- [x] Exercise a persisted live Lite workflow for mobile platform selection and team storage/billing; document exact observations and limits in [the V3 evaluation notes](docs/evaluation/REQUIREMENT_DISCOVERY_V3.md).
- [x] Run PostgreSQL concurrency/rollback, fresh migration/schema checks, frontend lint/typecheck/build, and Playwright verification for this slice.
- [ ] Build a held-out, human-reviewed evaluation for requirement, capability, component, question, and dependency quality before claiming general semantic improvement.

## Requirement Intelligence V4 — deep discovery (in progress)

- [x] Add explicit applicability-aware capability analysis dimensions and stable, explainable coverage-gap reads.
- [x] Persist expanded workflow behavior detail and preserve manual edits during reconciliation.
- [x] Add one bounded backend-guided supplemental Gemini pass for high-impact capability gaps; keep proposals non-authoritative and preserve the initial candidate on failure or state races.
- [x] Surface coverage and open analysis areas in the brief API and workspace without treating unexplored areas as requirements.
- [x] Persist unresolved decisions proposed by unfamiliar capabilities; require developer approval before creating stable project decisions and client clarification questions.
- [x] Reconcile those decisions and the graph after capability review, source analysis, client answers, requirement edits, and workflow edits; preserve inactive decision history.
- [x] Keep developer-owned and external-stakeholder decisions out of client questionnaires and preserve project-specific question wording.
- [x] Verify the additive workflow migration on fresh PostgreSQL, and add success/failure, persistence, and UI compatibility regression tests.
- [x] Prepare a distinct 15-case V4 held-out corpus spanning familiar, compositional, excluded, contradictory, and unfamiliar project requests; annotations are not yet independently human-reviewed.
- [ ] Run a V4 live held-out semantic comparison and human review. No Gemini credential is configured in this checkout; V3 lexical results are not evidence of V4 semantic quality.
- [ ] Validate improvement on unseen client requests, including question usefulness and client-answer adaptation, before marking V4 complete.

Current implementation notes and evaluation limits: [Requirement Discovery V4](docs/evaluation/REQUIREMENT_DISCOVERY_V4.md).

Multilingual, multimodal, and pricing work remain deferred until the text workflow’s semantic and persistence quality is evaluated more broadly.

## Contextual discovery checkpoint (2026-12-20)

Implemented context-sensitive harness instructions, bounded breadth/depth targeting, safer question refresh and reviewed conditional design follow-ups. Evaluated actual persisted outputs for five development briefs plus five contrasting controls. [Results and failures](docs/evaluation/CONTEXTUAL_DISCOVERY_REVIEW.md) distinguish observed improvement from semantic-quality claims.

Next bounded work is independent output review and refinement of cross-title duplicate decisions and respondent ownership. Do not start a new intelligence architecture: current results still vary for bakery/booking requests, and similar subscription billing questions can remain. Multilingual and multimodal expansion should not be used as substitutes for this quality check.
