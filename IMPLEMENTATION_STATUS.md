# Implementation status

Last updated: 2026-12-20

## Requirement Intelligence V4 — deep discovery slice (2026-12-20)

- Added versioned analysis-dimension metadata to capability definitions. Coverage is assessed from current canonical decisions, linked requirements, and workflow details; inferred or missing information is not counted as understood. Stable gap identities include explicit rationale, impact, owner, and a suggested next action. Decision-level exclusions and conditional parent decisions no longer create current-scope gaps, and ownership follows the canonical decision instead of being guessed from its dimension. Rejected/inactive capabilities are shown as not applicable and do not create open questions.
- Removed title/category keyword matching as a basis for claiming analytical coverage; a matching phrase alone cannot mark an unfamiliar dimension understood or partially understood.
- Added a bounded, backend-guided semantic gap investigation. It is considered when a supported registered capability or a project-scoped semantic capability has at least two unresolved high-impact decision targets. Unknown capabilities qualify only when linked to a source-supported requirement; excluded scope is skipped. One supplemental provider operation may add candidates, and actual provider attempts are recorded; it cannot replace or revise first-pass identities. Provider failure or concurrent project-state changes preserve the validated first pass and flag the analysis as incomplete. Project context is minimized and project scoped.
- Closed a V4 targeting hole where a clear confirmed requirement could match a reviewed registry capability but the supplemental investigation would not inspect that capability unless Gemini also emitted a capability candidate. The same capability resolver now derives bounded investigation targets from exact source-backed candidate quotes; unsupported quotes and excluded requirements do not qualify. Regression tests cover both cases. This improves coverage opportunity, but does not establish model quality.
- Prevented cached supplemental provider failures and state-race skips from being automatically retried solely because applying the first-pass analysis changed the project context fingerprint. The failure remains visible and repeat cache hits preserve the recorded cache result; a changed source/cache identity is needed to retry. This fixes a regression found by the full backend suite.
- Client questionnaire generation now excludes developer-owned and external-stakeholder decisions, including stale questions already present in a draft; client and joint decisions remain eligible for client clarification.
- Persisted project-specific capability decision proposals in a new JSON field. Unknown capability proposals remain review-required; developers can approve or reject them from the architecture inspector. Approval materializes stable, project-scoped missing decision records and recalculates the graph and client question draft. Reanalysis, requirement edits, workflow edits, and client answers reconcile active capability decisions without deleting their history. Removed proposal decisions become inactive, and a rejected capability cannot reactivate or retain active graph edges after reanalysis. Project-specific proposal wording is kept as the generated client question instead of being wrapped in a generic “what should be included” prompt.
- Expanded workflow analysis and persistence with required information, business rules, state transitions, recovery paths, and acceptance criteria. These fields remain developer-reviewable and preserve manual edits through reanalysis. Workflow edits continue to recalculate linked decisions, architecture, and questions.
- Exposed discovery coverage in the brief API and workspace with progressive disclosure. Older or partial brief payloads remain renderable without the optional coverage data.
- Added additive migration `8b6d2f4c1a90` for project-specific decision proposals. A fresh PostgreSQL 17 database upgraded, downgraded the new migration, re-upgraded, and `alembic check` reported no drift.
- Verification for this worktree: backend suite `123 passed, 1 skipped`; PostgreSQL concurrency/rollback integration `1 passed`; Ruff (`app`, `tests`, `scripts`, and the new migration), frontend lint, TypeScript check, production build, and Playwright (`6 passed`) passed. The default backend skip is the opt-in PostgreSQL integration test, which passed separately against PostgreSQL 17.
- Evaluation limitation: this checkout has no configured Gemini credential, so no V4 live semantic comparison or token/latency measurements were made. Existing V3 held-out results remain the baseline and are lexical proxies only. The targeted second-pass path is covered with mocked provider success/failure regression tests, not represented as live model quality evidence.
- Not complete: V4 held-out semantic evaluation, human review, a live second-pass Gemini run, and proof that the new coverage improves requirements/question quality on unseen projects. Continue reporting this milestone as in progress until those checks are available.

## Requirement discovery and decision intelligence V3 — current implementation slice (2026-12-18)

- Added an explicit `Requirement.kind` contract so user-requested behavior and choices needed to implement that behavior remain distinguishable. The additive migration also extends project capabilities with a display label, semantic description, source evidence, and review state.
- Finite domain decisions now carry canonical answer values and reviewed language aliases. The backend resolves them only from source-supported values; broad product categories, negation, uncertain wording, and alternatives do not become a specific confirmed decision. The mobile-app case now leaves Android/iOS selection open until a platform is stated.
- Added a semantic capability candidate contract and project-scoped validator. It checks source and requirement references, quotation presence, support alignment, exclusions, and conflicts. Known capabilities are normalized; valid unknowns remain review-required project proposals and do not alter the global registry.
- Added reusable registry coverage for account sign-in method, storage entitlement behavior, and recurring billing collection. Monthly paid storage can therefore expose separate decisions and architecture blockers even when Gemini misses the storage-entitlement capability. Payment integration is not inferred from recurring billing alone.
- Added registry-versioned cache identity and updated the prompt context with reviewed capability/component registries. Updated workspace labels and architecture inspection to distinguish decisions and show evidence for semantic capability proposals.
- Live Gemini Lite integration succeeded after simplifying provider JSON schema constraints (Pydantic validation remains authoritative after the response). A persisted end-to-end team-storage API run returned HTTP 200; recurring billing, membership, storage-entitlement proposals, two relevant missing decisions, and corresponding blocked components were persisted. Direct model samples still missed storage entitlements, which the deterministic registry recovered. This is a few scenario checks, not a held-out semantic evaluation or measured accuracy claim.
- Verification: backend Ruff passed; full SQLite suite `94 passed, 1 skipped` (the opt-in PostgreSQL test was skipped in that run), with one existing Starlette/httpx deprecation warning. A separate disposable PostgreSQL 17 test database ran concurrency/rollback integration (`1 passed`); a separate fresh PostgreSQL 17 database completed Alembic upgrade to `48c2f317a9d1` and `alembic check` reported no drift. Frontend lint, TypeScript check, production build, and Playwright passed (`5 passed`), including 5/15/30/55-node graph layout stress. `git diff --check` passed.
- Known limitations: finite answer extraction and negation checks are conservative alias-based rules, not general semantic entailment; the Gemini capability candidate still needs broader held-out and human-reviewed evaluation; unfamiliar capabilities remain review-required; workflow-driven expansion and multilingual/multimodal input are outside this slice.

See [Requirement Discovery V3 evaluation notes](docs/evaluation/REQUIREMENT_DISCOVERY_V3.md) for the live scenario and its limitations.

## Intelligence validation and multilingual clarification — current implementation slice

- Added a separate 15-project held-out corpus and ran it through Gemini-only, registry-only, and hybrid persisted application workflows. Thirteen cases completed; `trainer_session_calendar` and `podcast_clip_editor` failed structured-output validation. Final persisted-output term-overlap proxies are documented in [the review](docs/evaluation/V3_HELD_OUT_REVIEW.md); they are not semantic accuracy measurements, and human review remains pending.
- The observed schema failures now receive one bounded retry under the existing provider retry budget. A mocked regression test verifies this behavior. The held-out corpus was not rerun or tuned after the fix.
- Added language contracts for English, Hindi, Marathi, Bengali, Tamil, and Telugu. The public questionnaire accepts a developer-selected initial language and a client can switch languages without losing locally saved answers or canonical answer option IDs.
- Added a replaceable translation provider contract, identity provider, explicitly unavailable provider, and lazy CPU-first IndicTrans2 adapter. Runtime model download and Gemini fallback are disabled. The translation layer does not control project state.
- Added project-scoped PostgreSQL translation cache entries with model/preprocessing/terminology-aware keys, retention and size pruning, inference-latency recording, and persistent hit counters. Protected brand terms, URLs, email addresses, phone numbers, money and dates are restored only when the model preserves their placeholders.
- Structured option IDs are reconciled without translation. Localized option labels are saved as the client’s original displayed answer for provenance; written answers retain original text/language and an English translation. A failed translation stores the answer as pending and does not resolve its linked decision. Developers can correct a translation; corrections are separately attributed and send affected requirements back for review.
- Added developer response review and initial client-language selection, localized questionnaire interface files, partial translation fallback, translation cache/API regression coverage, and an optional CPU model benchmark script.
- **Real IndicTrans2 inference was not run.** The selected official distilled checkpoints require gated Hugging Face access that has not been accepted in this environment; their weights are not cached, and the optional runtime packages are absent. Checkpoint download size, actual model RSS, cold startup, inference latency and translation quality therefore remain unmeasured. The app safely falls back to English and does not fabricate translation.
- See [the bounded held-out report](docs/evaluation/V3_HELD_OUT_REVIEW.md) and [IndicTrans2 setup/benchmark notes](docs/translation/INDICTRANS2.md).

## Evaluation correction and reliability follow-up (2026-12-18)

- Rebuilt the benchmark approaches so Gemini-only disables registry augmentation/components, registry-only makes no model call, and hybrid combines both. All approaches now execute through isolated persisted application workflows; scoring inspects persisted requirements, components, final questions, graph edges and readiness.
- Replaced the lossy saved candidate summary with a complete Pydantic payload and added a round-trip regression test. Replay now re-runs saved candidates without provider calls while preserving evidence and answer options.
- Corrected manually reviewed canonical component aliases for the annotated inventory and marine dependency pairs. Current replay scores those persisted directed graph relationships; the small annotated sample is not broad dependency validation.
- Live Lite run: 12/12 calls succeeded, mean model latency 5.75 seconds, 17,859 input tokens, 20,783 output tokens. Hybrid requirement term coverage proxy was 0.942 (Gemini-only 0.925; registry-only 0.037). These remain lexical proxies, not semantic accuracy results.
- A live-pipeline replay exposed answer-loop behavior: registry-only successfully confirmed the Android decision and removed its linked blocker (1→0), but produced generic follow-up questions. Gemini-only and hybrid did not discover the platform decision in this case. Hybrid also missed annotated team subscription components/dependencies. These are recorded as open product failures, not masked by aggregate scores.
- Added a 5/15/30/55-node branching React Flow layout stress test; Playwright verified nodes do not overlap.
- Fixed question selection when manually reviewed questions already fill the batch. Added stable option normalization and duplicate option rejection.
- The full backend suite skipped its opt-in PostgreSQL case because `POSTGRES_TEST_DATABASE_URL` is unset. I separately ran the concurrency/rollback test against a fresh temporary `postgres:17-alpine` Docker database: `1 passed`; the container and data were removed afterward. The configured application database was not used.
- Verification: Ruff passed; backend suite passed (`86 passed, 1 skipped`); frontend lint, TypeScript check, and production build passed; Playwright passed (`5 passed`), including 5/15/30/55-node layout stress; PostgreSQL concurrency/rollback integration passed separately (`1 passed`); `git diff --check` passed.
- See [the corrected evaluation report](docs/evaluation/INTELLIGENCE_EVALUATION.md) and live/replay artifacts under `docs/evaluation/results/`.

## Architecture reliability and evaluation update

- Added additive migration `ea891eeb1a2c` for current active requirement support, durable per-component review issues, and immutable questionnaire question snapshots. Historical requirement associations remain available separately.
- Missing custom prerequisite decisions and unknown/unavailable hard dependencies now persist as component review issues. Resolver checks hard dependency cycles across the active project graph, including retained persisted edges, removes invalid cycle edges, and exposes blockers from unassessed or awaiting-review prerequisites to downstream components.
- Registry components now have reviewed semantic categories. Requirement-to-component traceability uses current active support while retaining historical links. Component approval/rejection and issue acknowledgment are available from the architecture inspector; review recalculates the graph and question draft.
- Architecture readiness now counts every active component, including unassessed and rejected states. Workflow review coverage is reported separately. An empty architecture remains unassessed (`null`).
- Questionnaire selection now considers the complete ranked candidate queue, keeps manually reviewed draft questions, and lets newer high-priority questions replace lower-priority unreviewed items within the five-question batch. Published question text/options are snapshotted on share links, while stale links remain guarded by their revision check.
- Architecture view now has semantic registry icon categories, component search, category-group filtering, selected-component focus, review issue detail, and deduplicated blocker edges.
- The initial held-out evaluation report and metrics from this slice were superseded by the corrected methodology documented above. Retain the original report artifact for provenance; use the current report for comparisons and limitations.
- Verification in this slice: full SQLite suite 79 passed, 1 skipped after the added regression coverage; Ruff passed; Alembic migration upgraded on configured PostgreSQL (`ea891eeb1a2c` head) and `alembic check` reported no drift; frontend lint, TypeScript, production build, and Playwright (4 tests) passed. PostgreSQL concurrency integration remains opt-in and was not run because `POSTGRES_TEST_DATABASE_URL` is not configured. A fresh full-history SQLite migration attempt still stops at pre-existing migration `dd0ce2fad7b1`, which uses SQLite-unsupported `create_foreign_key`; the new migration itself is verified against PostgreSQL. One template's image-generation style question was raised to high priority so it participates in the initial focused batch. A Starlette/httpx deprecation warning remains.

## Hybrid architecture intelligence — current slice
- Added a structured Gemini schema for project-specific logical component proposals, typed dependency candidates, required decision links, and source evidence. The harness now includes component discovery instructions and the registry component catalog; schema/harness version is `0.8.0`.
- Backend validation accepts only custom proposals linked to reconciled requirements and exact quotations from the analyzed source. Registered components remain registry-resolved. Unknown requirements, unsupported quotes, unresolved dependencies, and hard dependency cycles are surfaced for developer review; AI components remain proposals.
- Persisted custom component category and evidence and extended the relationship constraint for optional, conditional, and integration links through additive migration `c9a6b1704e21`. AI proposals and their relationships survive deterministic graph recalculation; rejected proposals are not reactivated. Developer-reviewed labels and edges survive model refresh, and custom proposals deactivate when all supporting requirements leave scope. Returning approved proposals require review again.
- Fixed a regression where registry blockers were generated only when a custom component candidate was present. Required decision edges now block on unclear, missing, conflicting, or review-required applicable decisions.
- Component readiness remains independent from review approval; unsupported nodes are unassessed, unresolved prerequisites are blocked, and only approved, supported components can be ready to develop.
- Replaced fixed-column positioning with ELK layered layout, component-category icons, and Architecture, Dependencies, Blockers, and Traceability views. Blocker records expose active linked clarification question text.
- Verification: backend suite `75 passed, 1 skipped`; the dedicated PostgreSQL concurrency/rollback integration passed (`1 passed`) using a temporary test database that was removed afterward; Ruff passed; Alembic upgrade/check passed on the configured local PostgreSQL database; frontend lint, TypeScript check, and production build passed; Playwright `4 passed`. A bounded live Gemini Lite sample returned 5 requirements and 2 exact-evidence custom components with a typed hard dependency; the validator accepted both proposals. This is one integration sample, not a semantic quality benchmark; details are in [GEMINI_EVALUATION.md](docs/GEMINI_EVALUATION.md).
- Remaining: broaden live/held-out semantic evaluation, test custom components against a wider set of projects, add visual graph layout stress cases, and review custom dependency decisions when a candidate references an inactive registered component.

## End-to-end workflow implementation

### Milestone A — Domain and capability registry slice
- Added versioned JSON definitions and Pydantic validation for generic, website, mobile application, e-commerce, SaaS, and internal-tool domains plus normalized capability aliases.
- Connected domain resolution and conditional capability rules to the real text-analysis workflow. Applicable unresolved template slots become persisted Missing requirements and client-readable questions; explicit exclusions do not activate dependent questions.
- Existing candidate extraction cache remains immutable. Registry-derived requirements, questions, and registry-version metadata are recomputed after cache lookup and saved in the analysis snapshot.
- Unsupported extracted objectives are omitted from the displayed objective and surfaced for review. Exact source-matched objectives retain quote evidence.
- Added monotonic project state revisions and append-only change events for project creation, source intake, requirement reconciliation and editing, and brief editing. Unchanged cache replays do not increment the revision.
- Added a non-destructive migration that preserves existing projects and records their current entities as a baseline revision.
- Added registry, alias, applicability, exclusion, generic-fallback, evidence, endpoint persistence, project revision, legacy-identity, and cache-stable-ID tests.
- Verified locally: Ruff passes; 29 SQLite backend tests pass, including API coverage; 30 PostgreSQL-configured tests pass including concurrency/rollback coverage; Alembic upgrade/check pass on the existing PostgreSQL database with project data; frontend lint and production build pass. No live Gemini evaluation was run.
- A separate first-class decision entity remains for the questionnaire reconciliation milestone.

### Milestone B — Persisted architecture and dependency slice
- Added a validated, versioned logical component registry. Components are proposed from evidence-backed capabilities or the resolved domain; the registry does not choose frameworks, payment providers, cloud hosting, or AI services by default.
- Persist normalized capability rows with their supporting requirement IDs, stable architecture component IDs, and typed, direction-aware project relationships.
- Resolve requirement-to-capability-to-component links, registered component dependencies, and blockers from applicable unresolved decisions. Recalculation preserves manually reviewed component labels and decisions.
- Added project architecture GET and component review PATCH APIs, with revision history for review changes.
- Connected the workspace to an interactive React Flow architecture view with source requirement links, proposed/approved/rejected states, blocker explanations, and developer review controls.
- Added API coverage for real graph output, unrelated auth/payment components remaining absent, platform-answer blocker removal, cache stability, and preservation of developer component approval.
- Added migration `dfd191a38780`; it is additive and refuses downgrade when graph records exist. Fresh and existing PostgreSQL schema checks pass.
- Verified locally: 28 SQLite tests pass; 28 PostgreSQL-configured tests pass including concurrency/rollback integration; Ruff, Alembic upgrade/check, frontend lint, and production build pass. No live Gemini evaluation was run.
- Remaining: deterministic conditional follow-up branching from structured answers.

### Milestone C — Persisted developer-reviewed question drafts
- Added a validated, versioned question template registry with plain-language prompts, internal intent, canonical answer values, helper text, and input types for common decisions.
- Generate and persist a short prioritized question batch from unresolved requirements. Priority increases for critical requirements and questions that block architecture components.
- Added stable question IDs, related requirement IDs, question draft revisions, and append-only project change events. Manual wording, priority, order, and removal survive cached reanalysis.
- Added API support to retrieve and edit question drafts. The workspace displays canonical choices and internal intent, and supports edit, reorder, remove, copy, and priority review.
- Reanalysis and requirement title edits preserve question-to-requirement links. Confirming a requirement closes its active linked question.
- Authenticated developers can publish and revoke expiring questionnaire links. Tokens are generated with high entropy and only hashes are persisted; the client view returns client-facing question fields without internal intent.
- Client responses are stored with answer values and source provenance. Known structured decisions reconcile to stable requirement IDs transactionally; contradictions remain reviewable. Architecture, blockers, readiness and the next short question batch are recalculated after submission.
- Verified locally at that milestone: 33 SQLite backend tests pass; the full suite passes 34 tests against a fresh migrated PostgreSQL integration database; existing PostgreSQL application migrations upgraded without losing project data; Ruff and Alembic schema check pass. No live Gemini evaluation was run.
- Remaining: deterministic conditional branching, model-assisted interpretation for ambiguous free text, and browser-level end-to-end tests.

### Milestone D — Authenticated client feedback and approval
- Added Argon2-backed accounts, expiring/revocable hashed bearer sessions, owner memberships, project filtering, and server-side project authorization.
- Added scoped and revocable questionnaire links, idempotent public submissions, client response evidence, deterministic canonical updates, conflict preservation, graph recalculation, readiness metrics, and adaptive question batch refill.
- Added version-bound public scope review links that expose the current requirements, verified quotations, deliverables, and proposed components without source-document access. Clients can explicitly approve or request changes; neither decision is inferred.
- Readiness reports weighted completeness, architecture readiness, critical blockers, unresolved decisions, and approval state. Saved brief or material scope changes make the previous approval stale.
- Added an additive PostgreSQL migration for accounts, shares, responses, approvals, and project scope revision. Existing database records were preserved during upgrade.
- Remaining: richer conditional branching, model-assisted interpretation for ambiguous open text, distributed public-endpoint rate limiting, and browser-level end-to-end tests.

## Reliability and state integrity milestone
- Replaced destructive project-wide requirement replacement with stable transactional reconciliation.
- Manual edits survive later analyses; new verified evidence attaches to matched requirements.
- Contradictory inclusion/exclusion decisions create persistent conflict records and require review. Open conflicts remain until a person resolves them.
- Unsupported model quotations are rejected into analysis review items instead of becoming false Missing decisions.
- Added basic deterministic rules for negation, explicit exclusion, uncertainty, and contradictory clauses. These rules are limited and do not claim full semantic entailment.
- Added normalized source-linked evidence while preserving legacy evidence JSON compatibility.
- Separated immutable candidate cache entries, source-specific analysis snapshots, and user-authored brief drafts with revision numbers.
- Fixed draft retrieval in the API and removed frontend state resets that discarded saved edits.
- PostgreSQL project row locking serializes concurrent source deduplication and analysis reconciliation.
- Added SQLite regression coverage and opt-in PostgreSQL concurrency/rollback integration coverage, enabled in CI.
- Added migration `dd0ce2fad7b1`; the local PostgreSQL database upgraded and `alembic check` found no schema drift.
- Verified: Ruff passes; 14 SQLite tests and 1 PostgreSQL integration test pass locally; frontend lint and production build pass.
- A fresh PostgreSQL migration test with seeded legacy records confirmed requirements and evidence survive, brief text moves into `BriefDraft`, and cached draft text is removed.

## Requirement Intelligence Engine V2 — first deterministic expansion slice
- Verified the V2 baseline and fixed actual reliability defects: CORS now permits `Idempotency-Key`, multiple-choice reconciliation is type-safe, and vague free text such as “something modern and nice” stays unresolved.
- Added additive requirement fields for applicability, canonical answer values, activation rationale, parent requirements, and parent capability provenance. Migration `a18c4d62b7f1` was upgraded, downgraded, and re-upgraded on a fresh PostgreSQL integration database; `alembic check` reports no schema drift. The configured local PostgreSQL database also applied the additive migration successfully.
- Upgraded the capability registry to version `2.1.0` with validated activation predicates and derived requirement definitions. Focused modules cover account recovery, cross-device data recovery/synchronization, online payment follow-ups, and explicit image generation from a written description.
- Added a bounded deterministic expansion service with three-valued condition evaluation, stable UUID5 requirement identities, conditional/not-applicable states, idempotent recalculation, and preservation rather than deletion when a decision changes.
- Added evidence-backed secondary-domain composition: the Gemini candidate schema can return additional domains only with source quotations, and a secondary domain is activated only when its exact quotation contains a reviewed domain alias. Shared slot keys are deduplicated with primary-domain wording taking precedence. The same combined domain set drives architecture resolution.
- Added explicit image-generation capability rules, reviewable follow-up decisions, and a logical generation-service component. A request for manual image editing does not activate it; a verified description-to-image requirement does.
- Connected expansion to initial analysis and client answer reconciliation. Activated capabilities drive persisted architecture components; conditional requirements do not enter client question batches or readiness denominators. Follow-up question templates remain mapped to stable requirement identities. Readiness for an empty applicable set is 0%, not 100%.
- The requirement review displays conditional applicability and rule-derived provenance.
- Verified after the capability and domain slices: 50 SQLite backend tests pass, 1 opt-in test is skipped in the default run; PostgreSQL concurrency/rollback integration passes (1 test); Ruff passes; Alembic upgrade/downgrade/re-upgrade and schema checks pass; frontend lint, TypeScript check, and production build pass; Playwright passes 2 browser tests. No live Gemini evaluation was run.
- Still open in V2: broader capability modules, reusable workflow and quality-attribute discovery, project-specific semantic gap discovery, deeper graph/blocker propagation, explicit branching beyond conditional requirement activation, held-out AI evaluation corpus, and full production security hardening. Domain/capability activation is conservative and lexical; this does not demonstrate system-wide requirement recall or semantic accuracy.

### Evidence-backed goal traceability slice
- Added a persistent `ProjectGoal` entity with stable project-scoped identity, source evidence, uncertainty, origin, review state, and manual-field ownership. Added a nullable requirement-to-goal foreign key through additive migration `5c5f9e2e1c74`.
- Extended the structured extraction contract and extraction harness to accept business/user goals only with verifiable source quotations. Goals are reconciled without replacing stable goal IDs; new evidence accumulates, while manually owned fields remain protected.
- Linked extracted requirements to validated goals, included goals and their evidence in the canonical brief response, and surfaced “supports goal” traceability in requirement review.
- Bumped extraction harness/schema cache versions to `0.4.0` so old structured cache entries are not treated as current-schema output.
- Added an API regression test covering stable goal identity and requirement traceability across reanalysis.
- Verified: Ruff passes; SQLite backend suite passes (51 passed, 1 opt-in PostgreSQL test skipped); dedicated PostgreSQL concurrency/rollback integration passes; the additive migration upgraded, downgraded, and re-upgraded on a dedicated test database and `alembic check` reported no drift; frontend lint, TypeScript check, and production build pass; Playwright passes 2 browser tests. No live Gemini quality evaluation was run.
- Limitations: goal extraction is evidence-gated but semantic entailment is not independently proven; goal editing and goal-level conflict resolution are not yet exposed as a dedicated workflow. Workflow decomposition, quality attributes, broader capability expansion, held-out evaluation, and richer blocker paths remain future V2 slices.

### Adaptive manual image-editing decisions
- Upgraded the validated capability registry to `2.2.0` with a manual image-editing module that activates only when the client selects manual editing. It does not activate for an unresolved choice or for generation from a description.
- Added stable derived decisions for editing tools and where finished stickers are kept, with plain-language client question templates. Existing image-processing architecture resolution remains the logical component output; no AI-generation service is inferred from manual editing.
- Added deterministic expansion tests for conditional activation/deactivation and an API-level client questionnaire test proving an answer activates the derived decisions and a follow-up question.
- Verified: Ruff passes; backend suite passes (53 passed, 1 opt-in PostgreSQL test skipped); Playwright passes 2 browser tests. The running local frontend and API both return HTTP 200. No provider call was used by these tests.
- Limitation: the current discovery system exposes a bounded reviewed set of rules. This slice does not yet implement general workflow decomposition, broad quality-attribute discovery, or a held-out semantic evaluation corpus.

### Evidence-backed workflow capture
- Added structured workflow candidates for actor, goal, trigger, preconditions, steps, expected outcome, alternate paths, failure scenarios, related requirement titles, and source evidence.
- Added persistent `ProjectWorkflow` records with stable actor/goal identity, project-scoped requirement links, evidence accumulation, and additive migration `9df72ab3c001`. Workflows survive later analyses; existing records are not deleted when a later source omits them.
- Added explicit links from workflows to validated project goals via migration `4d5c6a8b2e10`. Unrecognized goal keys are omitted with a review item; the workflow and its independently verified evidence remain available.
- Added source quote validation and requirement-link resolution. Workflow candidates with unverifiable quotations are rejected into review items; accepted AI-interpreted workflows remain explicitly `developer review required` because quote matching does not establish that each step is semantically entailed.
- Added workflows, goal links, and evidence to the canonical brief API and editable brief output. The extraction harness and cache/schema versions are now `0.6.0`.
- Added an authorized workflow review API and workspace tab. Developers can edit ordered steps and failure scenarios, approve or exclude a workflow, and return it to review. These changes advance the material scope revision, making earlier client approvals stale; reviewed fields survive reanalysis.
- Added a reviewed appointment-booking capability with deterministic availability and cancellation decisions, plain-language question templates, and a logical appointment-management component. Its API regression covers discovery, the initial focused question, a client response, and the next relevant question.
- Fixed requirement-to-domain-slot classification to match the candidate title/category instead of incidental description words. The appointment test caught a request about booking being relabeled as generic target users; the canonical booking requirement now survives and activates its own module.
- Fixed conditional discovery so stale canonical values under conditional or inactive parents do not activate capabilities. Multiple modules can share only an identical reviewed requirement slot; expansion combines their current support independent of registry order and preserves historical supporters separately from active supporters. Added additive migration `04af9aadd50d`.
- Architecture resolution now excludes conditional, unclear, and explicitly excluded evidence from active capability inputs. Empty architecture readiness is `null`/unassessed instead of 100%.
- Capability graph nodes are now labeled proposed rather than confirmed. Component review state and readiness are separate; readiness distinguishes unassessed, awaiting clarification, blocked, awaiting developer review, ready to develop, and rejected. Only approved, supported, unblocked components count as ready. Readiness reports the state counts and excludes unassessed/rejected components from its percentage.
- Hard `depends_on` paths propagate blocker explanations to downstream components with cycle-safe traversal and full dependency paths. Initial and follow-up question ranking now use this same propagated blocker set; follow-up builds a larger ranked queue before filtering covered questions.
- Registry blockers now reference canonical requirement identities rather than display titles. Known written decision types use a conservative relevance check so nonresponsive responses remain unresolved instead of becoming confirmed decisions.
- Architecture blocker generation ignores decisions that are inactive, excluded, or conflicting, even when their historical certainty field remains missing or unclear.
- Workflow edits and approval trigger capability expansion, architecture resolution, and question batch refresh inside the same transaction. Developer-accepted workflow failure scenarios now create stable missing decisions linked to the workflow's related requirements; rejecting or removing a scenario makes its decision inactive without deleting history. Re-activation requires reconfirmation of an earlier answer. The shared question engine creates a scenario-specific client question for each active decision.
- Workflow lifecycle regression verifies accept → decision/question discovery → reject/deactivation → reaccept with stable ID and answer reset. This follows developer review of the workflow; AI-proposed failures remain non-authoritative until accepted.
- One live request through the configured Gemini Lite model returned 10 requirements and 5 questions. It incorrectly treated “easy to use” as confirmed, revealing a gap: the preference is explicit but has no testable meaning. Deterministic verification now keeps this quality preference unclear and uses a focused follow-up template. Replaying the same request from the extraction cache applied the fix successfully (`cache_hit: true`) without another model call; this is one synthetic case, not a quality benchmark.
- Added API coverage for source evidence, requirement traceability, stable workflow IDs, and evidence accumulation across two distinct sources.
- Verified after the architecture readiness change: 68 backend tests passed and 1 opt-in PostgreSQL test skipped; Ruff and Alembic schema checks passed; frontend lint, TypeScript, production build, and all 3 Playwright tests passed. The opt-in PostgreSQL concurrency/rollback test was unavailable because `POSTGRES_TEST_DATABASE_URL` is not configured. No held-out Gemini quality evaluation was completed.
- Limitations: workflow review currently edits steps and failure scenarios only; actor, trigger, outcome, and linked requirements are read-only. Workflow-derived questions enter the ranked candidate queue and may be deferred when a full active batch is retained. Workflow exception decisions affect general completeness, but there is no separate workflow-coverage readiness score. Project-specific semantic discovery and broad workflow decomposition remain unimplemented.
- At that recorded point the component set was registry-driven; the current hybrid proposal slice is documented above.

### Provider response boundary hardening
- A synthetic request through the configured Gemini Flash Lite model exposed a dangling `parent_goal_key`: Gemini returned a requirement linked to a goal it had omitted. Rejecting the whole candidate discarded otherwise evidence-backed requirements.
- Changed the boundary so the requirement is retained after evidence validation, the invalid goal link is omitted, and the unresolved relation appears as a review item. Added an API regression test for this case.
- Verification: Ruff passes; backend suite passes (55 passed, 1 opt-in PostgreSQL test skipped). One live request produced the dangling reference; a second synthetic request received a provider `ServerError`. No successful live workflow extraction or AI quality evaluation is claimed.

## Working
- Next.js App Router workspace with responsive project creation, review, and source views.
- FastAPI REST API backed by PostgreSQL and an Alembic initial migration.
- Gemini provider adapter using the configured `gemini-3.5-flash-lite` default model, structured JSON output, versioned prompts, bounded retries, and request timeout.
- Live Gemini call verified with a synthetic client request. A provider 504 was retried; the successful response was saved in PostgreSQL. The first measured full analysis took about 209 seconds, so long-running analysis feedback and model latency remain active work.
- Original source text is preserved and displayed exactly as submitted.
- Confirmed/unclear requirements require exact verified quotations; unsupported candidates are omitted from canonical requirements and surfaced for review.
- Deliverables are included only when the model supplies a matching source quote.
- Immutable project-scoped extraction cache key includes project, source hash, model, harness version, schema version, and operation.
- Questions map to stable requirement IDs and remain linked after title edits.
- Users can edit requirement titles/status, save versioned brief drafts, and copy the brief, checklist, and questions.
- Automated tests cover verification, cache isolation/reuse, persistence, state-preserving reanalysis, evidence accumulation, unsupported claims, negation and provider failure preservation.
- Root `.env` is ignored by Git and mode 600. The actual key is local only.

## Not yet complete
- Distributed rate limiting, source deletion, and production security review/deployment hardening.
- PDF/image/audio/video ingestion and localization.
- Conditional question branching, model-assisted ambiguous free-text interpretation, and broader browser-level end-to-end automation.

## Known limitations
- Project APIs now enforce account membership. The workflow has not had a security review or hosted deployment hardening; do not expose it publicly or process sensitive production client data yet.
- Live Gemini generation can be slow or return transient 5xx/504 errors; retries are bounded and failed analyses are not cached.
- Identity matching is deterministic and conservative; substantially different synonymous requirement titles may need manual reconciliation.
- Source semantic validation is rule-based and limited. Human review remains necessary for nuanced language.
- The configured default and advanced model are editable through environment settings; model availability can vary by account and provider.
