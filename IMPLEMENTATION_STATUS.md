# Implementation status

## Clarification question controls

- Refined question cards, priority labels, editing controls, and mobile actions.
- Added visible icons to question actions and client link creation.
- Keep the question editor open when saving fails; report refresh failures separately after a successful save.

## Interactive workspace background

- Added a WebGL fluid simulation with pointer-driven flow, tap ripples and
  ambient motion. It adapts rendering resolution and pauses when hidden.
- Reduced motion, unsupported graphics and low-powered devices use a static
  background. The clarification toolbar uses the default language for links.

## Local workspace access

- Local development can use the explicit development-only authentication
  bypass to open the workspace without a sign-in screen. Production retains
  authentication enforcement.

## Analysis failure handling

- Initial analyses without verifiable requirements are rejected before
  reconciliation or caching. Saved source text remains available for retry.
- Projects without a completed requirements analysis reopen in intake instead
  of displaying an empty results dashboard.

## Workflow review presentation

- Workflow review offers a journey diagram and a detailed view with source
  evidence, behavior, and review actions. Diagrams adapt to available width.
- Editing, approval and exclusion retain the existing workflow API and state.

## Interactive analysis activity

- Intake shows a live request state, elapsed time and an animated, explorable
  source/evidence/brief guide while analysis runs.
- The guide supports pausing and reduced motion. It does not estimate model progress.

## Workspace presentation and sharing

- Refined workspace typography, spacing, responsive controls and the media drop area.
- Questionnaire and scope-review links have a dedicated field, copy feedback,
  email composition and native sharing when supported. Link revocation remains available.
- Browser regression coverage includes clipboard denial and narrow screens.

## Blocker intelligence

- Added scoped blocker evaluation, typed propagation and revision-consistent
  graph and readiness snapshots. Traceability includes decisions, evidence,
  questions and blocker impacts.
- See [blocker intelligence](docs/BLOCKER_INTELLIGENCE.md) for behavior,
  verification and limitations.

## Project reevaluation

- Added existing-project intake, persisted assessment change reports and
  contextual extraction through the existing reconciliation pipeline.
- See [reevaluation guide](docs/REEVALUATION.md) for manual checks and limitations.

## Readiness score

- Added explainable module and overall planning readiness to the existing
  readiness response and project summary. See [method and manual checks](docs/READINESS_SCORE.md).

## Architecture Visualization

- All eight implementation and validation phases completed in the original workspace.
- Interactive React Flow views now use cached ELK layouts, typed connections,
  blocker paths, grouped filters, source references and keyboard navigation.
- The existing backend graph, V4 engine, media pipeline and database remain unchanged.
- Backend tests passed 313 with one opt-in PostgreSQL skip. Browser tests passed
  29 distinct cases across the suite and a separate rejection check. No failures.
- Manual review is pending. See the [guide and checklist](docs/ARCHITECTURE_VISUALIZATION.md)
  for measurements, startup instructions and limitations.

## Recording compatibility

- Expanded media intake to 34 tested recording extensions. PyAV detects audio-only
  containers, validates decoding before transcription and generates a first-minute
  WAV preview. No application database change or new provider is required.
- Added recording tests with real codecs, mocked Gemini, corrections and repeat
  analysis on the same project. See [the format matrix](docs/MULTIMODAL.md).
- Live speech quality, device-specific exports and PostgreSQL remain separate checks.

## Multimodal intake

- Added mixed-file review, project-scoped original storage, page and time references,
  Gemini media extraction and reuse of the existing analyses endpoint.
- Automated media checks use local codecs with mocked Gemini. Live accuracy,
  production worker recovery and hosted storage remain unverified.
- See [usage and limitations](docs/MULTIMODAL.md).

## Question counts after client submissions

- The Questions badge counts the current open draft. Submitted answers can resolve decisions and reduce that count.
- The questions view now shows the last submission's shared, answered, and still-open counts, with the original shared questions available for review.
- Reconciliation retains still-open questions ahead of newly ranked questions after a submission, including conflicting decisions that need follow-up.

## Workspace dashboard refresh

- Restyled the workspace and client views with a near-black, red, orange, and cream palette. Added a custom workflow illustration and a local sample intake action.
- Added a responsive intake dashboard with a visual explanation of the source-to-brief workflow and retained existing project review actions.
- Increased readability of review tabs, evidence, and brief content. The illustration is explanatory and does not represent live project data.
- TypeScript, changed-file ESLint, and a production webpack build passed in a verification copy.

## Bounded complexity discovery (2026-12-21)

- Expanded the active domain and capability registries and added reviewed complexity nodes with conditions, discovery paths, context requirements and optional component blockers.
- Integrated breadth-first traversal and source-linked relevance assessment into the existing supplemental Gemini call. Unassessed roots remain conditional.
- Reevaluate affected complexity branches after client answers while preserving decision identities and inactive history. Existing architecture and readiness recalculation remains connected.
- Added deterministic regression tests and an eight-scenario offline comparison. See [the workflow and evaluation notes](docs/COMPLEXITY_DISCOVERY.md).
- Backend verification passed with 227 tests and one PostgreSQL-dependent skip. Application, test and script lint passed. Historical migration lint warnings remain.
- Live Gemini comparison and independent semantic scoring remain pending. The offline comparison uses simulated relevance approval.

Last updated: 2026-12-20

## Breadth-driven investigation and complete question backlog (2026-12-21)

- Added selected concern lenses to the existing bounded BFS investigation plan, including contextual design/assets and data/system lenses when source evidence makes them relevant. Removed first-four dependency-check truncation and short source excerpt slices.
- Expanded supplemental activity targets to the existing 48-item bound; requirement-depth targets now precede registry coverage targets. Investigation assessments must reference selected lens IDs, and missing concerns remain unassessed.
- Question generation now returns the complete ranked pool by default. The normal 12-question display batch remains separate; all persisted backlog questions are now captured in evaluations. Contextual model wording survives registry normalization, while templates can supply canonical options. Manual review is retained beyond the current batch size.
- Pinned the comparison baseline to commit `3d122441146e580196f692e8ba22e785d4124688`. A five-case live Lite-model comparison found one useful approval-routing question and one sensor-failure question, with a missed irrigation stop condition, repeated portfolio maintenance questions, and one failed historical provider run. This does not prove consistent semantic improvement; see [the output-level review](docs/evaluation/BREADTH_QUESTION_PIPELINE_REVIEW.md).

## Scenario investigation and reported concern coverage (2026-12-21)

- Extended the existing bounded supplemental investigation with scenario transitions, actor handovers, material exception outcomes and concise positive/negative examples. Reused existing requirements, capability patterns and breadth exploration.
- Added validated, review-required concern assessments in existing analysis/cache metadata. Empty or rejected assessments stay unassessed and do not increase readiness. No tables or migrations added.
- Ambiguous multi-decision questions are rejected unless an explicit assessment maps them to one linked decision. Word overlap does not establish that mapping.
- Ran eleven fixed-extraction live comparison pairs plus a separate bakery pair. Results are mixed, with specific discoveries for rehearsal booking, editorial work and costume alterations, unchanged bakery questions, and repeated or incomplete questions in other cases. See [the evaluation review](docs/evaluation/SCENARIO_INVESTIGATION_REVIEW.md) for inputs, outputs, usage and limitations.
- Verified backend 211 passed, 1 skipped, Ruff, frontend lint/types/build and six mocked-API Playwright tests. Live Gemini evaluation separately exercised persisted API workflows. PostgreSQL verification and independent human semantic scoring remain pending for this slice.

## Requirement-driven bakery regression and architecture reconciliation (2026-12-20)

- Targeted investigation now attaches a source-backed requirement review and goal check to the bounded second pass. It receives existing goals and uncertainties, examines each confirmed activity, and asks for a goal only when the source supports it.
- Supplemental reconciliation can repair missing exact evidence for an existing requirement or goal and can improve an existing decision question while preserving its decision links. Registry title canonicalization now updates capability links as well as question links.
- Registry capability recognition checks that source-backed requirement evidence supports the registered meaning. A date-selection activity can remain a project-specific capability when it does not establish appointment booking. Project-specific AI capabilities now generate reviewable proposed architecture components linked to their supporting requirements.
- Compound product labels such as `bakery website` now retain a recognized product format while the business context remains project-specific. The bakery evaluation records goal, question, requirement, component, and forbidden-assumption checks.
- Saved 11-case candidate replay completed with no case failures after deterministic question contextualization. The bakery replay retained three evidence-backed goals, proposed a website interface, cake-photo management, and pickup-date components, and rewrote the generic design question using source-backed activities. Its term-level proxies show goal coverage **1.0**, requirement coverage **0.4**, and question coverage **0.375**. The uncovered requirements include the client's initial photo supply. The uncovered questions include custom-order information, pickup availability rules, confirmation timing relative to pickup dates, and logo/mascot use. This replay does not validate current live model behavior or supplemental Gemini reasoning.
- Supplemental investigation now receives exact source excerpts where material supply or maintenance is described. It is asked to distinguish who supplies the initial material from who maintains it; a targeted test covers this feedback when extraction has missed the related requirements.
- Backend suite: **163 passed, 1 skipped**, Ruff passes, frontend production build passes, and `git diff --check` passes. A live bakery run was attempted but the provider is not configured in this checkout, so no Gemini calls were made and current supplemental question depth remains unverified.

## Progressive clarification and targeted answer interpretation (2026-12-20)

- Expanded contextual discovery instructions across business process, behavior and exceptions, design/assets/content, data/integrations, and delivery constraints. The bounded supplemental investigation now asks the model to explain project relevance, unknown information, consequences, and whether the answer is already present or excluded; it also receives the current stable decision ledger.
- Client questionnaires can publish up to 12 ranked questions at a time, while the full unresolved queue is retained in the existing analysis result for later batches. Question rows now keep their identity when wording changes for the same linked decision. Invalid finite-choice candidates with fewer than two meaningful options become written questions.
- Written client answers about unresolved client/joint decisions use one targeted, batched Gemini investigation with the relevant question and project context. Candidate interpretations must map back to the target decision and cite text in the answer. Unsupported open-ended answers stay unclear. The request releases its project lock during provider work and revalidates the share before applying results.
- Regression verification: backend `155 passed, 1 skipped`; Ruff and `git diff --check` passed; PostgreSQL concurrency/rollback integration passed separately (`1 passed`) on a disposable PostgreSQL 17 container.
- Live Lite evaluation ran five varied projects through the persisted workflow and an exact five-case comparison against the pre-change run. Both completed 5/5 cases with 10 initial/supplemental provider calls. Same-case mean latency changed from 8.4s to 13.1s; input tokens from 29,370 to 44,673; output tokens from 18,746 to 19,098. The live runner includes registry-only and Gemini-only persisted approaches, but its coverage scores are lexical proxies, not semantic accuracy.
- A separate live public-questionnaire check submitted a written answer about where a bakery's mascot and logo should appear. The targeted Lite pass confirmed the linked placement decision from the answer and ended the question path without an unnecessary follow-up. This is one successful example, not a quality estimate.
- The live sticker case exposed a title mismatch (`Usability Standard` versus the existing `ease of use` decision template), which produced a generic fallback question. The backend now resolves that small set of equivalent ease-of-use phrasings to the reviewed template. Replaying the exact saved Gemini candidate changed the persisted question from “What should be included in usability standard?” to “What should feel especially simple for people to do in the app?” with zero provider calls. It remains broad; project-specific task wording is still an evaluation target.
- Output review is mixed: restaurant booking gained explicit capacity, confirmation, and cancellation decisions; bakery wording and detail varied; the hardware case surfaced the probe-threshold and technician-reset decisions but omitted some prior detail. The five briefs do not establish a general semantic improvement. Bakery/assets, large-hardware detail, semantically equivalent decisions with different IDs, and live written-answer interpretation remain open for further review.
- Reports: [varied five-project run](docs/evaluation/results/run-20261220T135728Z.json), [same-brief pre-change comparison](docs/evaluation/results/run-20261220T130425Z.json), [same-brief updated comparison](docs/evaluation/results/run-20261220T135925Z.json), [live usability candidate](docs/evaluation/results/run-20261220T140715Z.json), and [saved-candidate replay after the usability question fix](docs/evaluation/results/run-20261220T140919Z.json).

## Contextual discovery and progressive clarification (2026-12-20)

- Completed a five-brief output baseline before integration, two prompt-only trials, additional contrasting controls, and repeat live comparisons using the configured Lite model. Actual final requirement/question outputs and failures are recorded in [the contextual review](docs/evaluation/CONTEXTUAL_DISCOVERY_REVIEW.md). These are qualitative development comparisons; independent human semantic review remains pending.
- Harness `0.13.1` examines relevant context and behavior, distinguishes existing processes from requested integrations, and asks missing business decisions rather than implementation mechanisms. The structured provider contract requires core discovery arrays and bounds goal references after sparse live responses put explanation text in identifiers.
- Supplemental investigation now includes unfamiliar capabilities and unresolved records already present, with a sparse-context fallback. It remains at most one logical supplemental operation. Merge validation failures preserve first-pass candidates and record usage/incompleteness. Missing evidence may be repaired by a supplementary quote, still subject to normal source verification.
- Draft refresh replaces its selected five-question batch rather than concatenating old and new selections. Contextual written questions survive generic deterministic refreshes; finite canonical options and manual edits are preserved. Ranking considers conflicts, priority, blockers and articulated uncertainty. Commercial constraints remain eligible.
- Two reviewed design rules distinguish existing-material usage from new-identity deliverables using the existing conditional engine. Structured answers activate only the selected branch; uncertainty keeps both conditional. Stable answers survive ordinary reanalysis.
- Fixed category-driven domain identity collisions and unknown-policy wording misclassified as exclusion. Cache keys now share the actual prompt harness version. No new database table, migration, endpoint, framework or external service.
- Verification: backend **151 passed, 1 skipped**; dedicated PostgreSQL concurrency/rollback **1 passed**; fresh PostgreSQL migration/schema checks; Ruff; frontend lint/types/build; Playwright **6 passed** (mocked APIs). Live model outputs are separately exercised through persisted API workflows.
- Remaining: synonymous questions with different decision IDs, respondent ownership, and consistent contextual discovery. A repeated subscription case still asks overlapping billing questions; bakery output varies. V4 is not declared semantically complete.

## Requirement Intelligence V4 — deep discovery slice (2026-12-20)

- Added versioned analysis-dimension metadata to capability definitions. Coverage is assessed from current canonical decisions, linked requirements, and workflow details; inferred or missing information is not counted as understood. Stable gap identities include explicit rationale, impact, owner, and a suggested next action. Decision-level exclusions and conditional parent decisions no longer create current-scope gaps, and ownership follows the canonical decision instead of being guessed from its dimension. Rejected/inactive capabilities are shown as not applicable and do not create open questions.
- Removed title/category keyword matching as a basis for claiming analytical coverage; a matching phrase alone cannot mark an unfamiliar dimension understood or partially understood.
- Added a bounded, backend-guided semantic gap investigation. It is considered when source-backed registered or project-scoped capabilities have a high-impact unresolved decision target or uncovered high-impact analysis dimensions. Workflow detail suppresses already-covered exception, state-transition, business-rule, acceptance, and recovery dimensions. Unexplored dimensions remain diagnostic prompts to investigate, not requirements or client questions by themselves; the model may return no additions. One supplemental provider operation may add candidates, and actual provider attempts are recorded; it cannot replace or revise first-pass identities. Provider failure or concurrent project-state changes preserve the validated first pass and flag the analysis as incomplete. Project context is minimized and project scoped.
- Closed a V4 targeting hole where a clear confirmed requirement could match a reviewed registry capability but the supplemental investigation would not inspect that capability unless Gemini also emitted a capability candidate. The same capability resolver now derives bounded investigation targets from exact source-backed candidate quotes; unsupported quotes and excluded requirements do not qualify. Regression tests cover both cases. This improves coverage opportunity, but does not establish model quality.
- Added coverage-driven second-pass targets for high-impact capability dimensions that have neither mapped decisions nor supporting workflow detail. Already described workflow dimensions are omitted, and unsupported capability candidates cannot seed this path. These targets ask the model to judge relevance and may yield no additions; they do not auto-create questions or requirements.
- Applied the canonical source disposition resolver before capability investigation targeting, so exact source quotations under explicit negation or conflict cannot trigger either registry-derived or Gemini-proposed capability gaps. Regression tests cover both paths.
- Isolated the evaluation baselines from V4's supplemental investigation: Gemini-only and registry-only cannot invoke the hybrid second pass, and replay mode disables all supplemental provider calls. Hybrid live runs retain the single bounded pass. The evaluation runner now records provider retry attempts and persists supplemental request/token/latency details for reports instead of counting only initial candidate calls.
- Replayed the saved 12-case V3 candidate set through all three persisted approaches using the corrected runner: 12 cases completed, 36 approach runs, zero provider calls. This verifies replay and isolation behavior only; it is not the V4 held-out semantic evaluation. [Replay report](docs/evaluation/results/run-20261220T113206Z.json).
- Prevented cached supplemental provider failures and state-race skips from being automatically retried solely because applying the first-pass analysis changed the project context fingerprint. The failure remains visible and repeat cache hits preserve the recorded cache result; a changed source/cache identity is needed to retry. This fixes a regression found by the full backend suite.
- Client questionnaire generation now excludes developer-owned and external-stakeholder decisions, including stale questions already present in a draft; client and joint decisions remain eligible for client clarification.
- Persisted project-specific capability decision proposals in a new JSON field. Unknown capability proposals remain review-required; developers can approve or reject them from the architecture inspector. Approval materializes stable, project-scoped missing decision records and recalculates the graph and client question draft. Reanalysis, requirement edits, workflow edits, and client answers reconcile active capability decisions without deleting their history. Removed proposal decisions become inactive, and a rejected capability cannot reactivate or retain active graph edges after reanalysis. Project-specific proposal wording is kept as the generated client question instead of being wrapped in a generic “what should be included” prompt.
- Expanded workflow analysis and persistence with required information, business rules, state transitions, recovery paths, and acceptance criteria. These fields remain developer-reviewable and preserve manual edits through reanalysis. Workflow edits continue to recalculate linked decisions, architecture, and questions.
- Exposed discovery coverage in the brief API and workspace with progressive disclosure. Older or partial brief payloads remain renderable without the optional coverage data.
- Added additive migration `8b6d2f4c1a90` for project-specific decision proposals. A fresh PostgreSQL 17 database upgraded, downgraded the new migration, re-upgraded, and `alembic check` reported no drift.
- Verification for this worktree: backend suite `128 passed, 1 skipped`; PostgreSQL concurrency/rollback integration `1 passed`; Ruff (`app`, `tests`, `scripts`, and the new migration), frontend lint, TypeScript check, production build, and Playwright (`6 passed`) passed. The default backend skip is the opt-in PostgreSQL integration test, which passed separately against PostgreSQL 17.
- Added a broader, four-project non-bakery development repeatability corpus covering restaurant reservations, inventory approvals, collaborative research, and a hardware incubator. This corpus is separate from the bakery regression and intentionally includes a project with no predefined domain registry entry.
- Three live Gemini runs exercised those same four projects. Requirement coverage proxies stayed at 1.0 for every successfully evaluated case. Question coverage remained uneven (restaurant 0.0 in all three runs; stock 0.0–0.333; research 0.667, 0.667, then unavailable after a provider failure; hardware 0.667 in both complete cases). Client question wording and proposed component coverage varied between runs. Reports: [repeat 1](docs/evaluation/results/run-20261220T184252Z.json), [repeat 2](docs/evaluation/results/run-20261220T184400Z.json), and [repeat 3](docs/evaluation/results/run-20261220T184501Z.json).
- The live repeat exposed duplicate questions when the deterministic missing-decision fallback and Gemini asked the same thing with different words. The fallback now checks equivalent decision language before adding a question, retains exact evidence links to a confirmed parent, and leaves the decision itself evidence-free and unresolved. Unit tests cover source-answer suppression, equivalent-question deduplication, idempotence, and four project contexts.
- Provider availability affected the third run: Gemini returned 429 responses and the final hardware case failed initial analysis validation. The first two runs evaluated all four cases. These reports are development cases, not held-out evidence, and their coverage values are term-level proxies pending human review.
- After the deduplication change, a fresh live restaurant check produced one question for each of cancellation, availability, and party size without duplicate variants. The supplemental Gemini call itself hit 429 twice and fell back to first-pass plus deterministic analysis; the case completed with no evaluator failure. [Focused live report](docs/evaluation/results/run-20261220T184732Z.json).
- Final verification after fallback deduplication: focused discovery suite `58 passed`; full backend suite `187 passed, 1 skipped`; Ruff and `git diff --check` pass; frontend production build passes.
- Not complete: question and architecture consistency across runs, provider reliability, human-reviewed held-out evaluation, and proof of improved quality on unseen projects. The live results confirm requirement extraction stability on this small corpus, but not consistent deep questioning for every project.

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
- Added a replaceable translation provider contract, identity provider, explicitly unavailable provider, and lazy CPU-first IndicTrans2 adapter. Both official distilled checkpoints were provisioned at pinned revisions and real CPU inference succeeded in both directions for Hindi, Marathi, Bengali, Tamil, and Telugu. Runtime model download and Gemini fallback are disabled. The translation layer does not control project state.
- Added project-scoped PostgreSQL translation cache entries with model/preprocessing/terminology-aware keys, retention and size pruning, inference-latency recording, and persistent hit counters. Protected brand terms, URLs, email addresses, phone numbers, money and dates are restored only when the model preserves their placeholders.
- Structured option IDs are reconciled without translation. Localized option labels are saved as the client’s original displayed answer for provenance; written answers retain original text/language and an English translation. A failed translation stores the answer as pending and does not resolve its linked decision. Developers can correct a translation; corrections are separately attributed and send affected requirements back for review.
- Added developer response review and initial client-language selection, localized questionnaire interface files, partial translation fallback, translation cache/API regression coverage, and a CPU benchmark script. Transformers `4.51.3` is pinned after actual `4.57.6` inference failed on the checkpoint's decoder cache; the compatible version succeeded with the official cached-generation path. Provisioning now avoids duplicate PyTorch pickle weight files.
- Real benchmark on 2026-12-27 measured 2.03 GB active checkpoint storage and 1.93 GB peak RSS. Warm single-text inference was about 2.6–3.5 seconds English→Indic and 1.6–2.1 seconds Indic→English; a 14-item uncached questionnaire took 23.7–92.0 seconds. The persistent cache hit took 8.8 ms. A live Hindi questionnaire API test passed with real model inference, retained the original written response, kept canonical option values, and provided an English answer for reconciliation. Partial translation is intentionally surfaced where generated output fails validation.
- Real samples exposed Marathi malformed Unicode and repeated-punctuation outputs. The provider now rejects those outputs rather than displaying corrupted text or using it as answer evidence; common canonical option labels use small deterministic locale mappings. Translation quality has not been independently human-rated, and some first-time CPU questionnaire waits remain long.
- Resource measurements show an 8 GB-class CPU instance can hold the models, but do not establish a zero-cost cloud deployment. Current free hosting terms and the remaining inference latency are documented in [IndicTrans2 setup, benchmark, and hosting notes](docs/translation/INDICTRANS2.md).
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

- The analysis loading panel includes a locally animated 3D fire mascot, rotating messages, and a 2D fallback for reduced motion or unavailable WebGL.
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
# Client answer reconciliation

Written responses now use decision-specific interpretation and verified answer
quotes. Draft reconciliation preserves historical questions and creates
follow-ups for unresolved decisions. Submission summaries derive counts from
persisted decisions and the active draft. Historical responses are not
automatically reinterpreted on load. Live Gemini behavior and manual client
questionnaire verification remain to be checked.

# Client answer validation

Adaptive previews and reconciliation share input validation. Submitted answers
record validation outcomes, and the workspace reports duplicate deactivations
and deferred decisions separately. Linked accepted workflows are flagged for
review after their decisions are confirmed. The new answer-validation column
requires the Alembic migration.

# Interface design clarification

Digital products without stated visual guidance now receive the existing
reviewable `Brand direction` decision during analysis and questionnaire sharing.
Specific visual guidance suppresses that generic question; websites retain the
existing per-preference questions when those individual choices remain open.
An explicit no-preference answer suppresses generic design questions. Focused
verification: 13 related API/unit tests passed and changed-file Ruff passed.
The live model comparison could not complete: Gemini returned HTTP 503 on the
bounded retry, and the local persisted-run harness lacks its PostgreSQL service.
No improvement to general Gemini question depth is claimed from this change.

