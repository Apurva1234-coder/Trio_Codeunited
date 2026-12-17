# End-to-End Text Workflow Plan

Status: planning only; no application implementation is authorized until the official build window opens and the team is eligible.

## Goal

Make one text-first path work all the way through: developer intake, evidence-backed requirements, domain and capability interpretation, proposed architecture and dependencies, client-friendly clarification, secure client answers, transactional reconciliation, readiness, scope approval, and an editable evidence-backed brief.

Do not build independent screens or registries that are not connected to this path. Defer PDF, image, audio, video, automatic pricing, and dynamic translation until the text loop is complete and verified.

## Repository baseline

Audited at commit `28d480f` on 17 December 2026. The repository is private, the worktree was clean, and `main`, `develop`, and the reliability feature branch referenced this commit.

Existing working layers include the Next.js workspace, FastAPI application, PostgreSQL persistence, Gemini candidate extraction, exact quote checks, stable requirement reconciliation, source evidence, conflicts, immutable extraction cache records, analysis snapshots, and saved brief drafts.

The current persistence model does not yet contain first-class decisions, capabilities, architecture component instances, project relationships, questionnaires, client answers, project memberships, readiness snapshots, or approvals. The current API is not authenticated. Those omissions are the foundation work for the requested loop, not completed features.

## State and trust contracts

1. **Canonical project state:** project decisions and their provenance are authoritative. Analysis output is a candidate; a cached extraction is not project state.
2. **Stable identity:** requirements, decisions, capabilities, components, relationships, questions, questionnaires, and approvals retain stable IDs across reanalysis and reconciliation.
3. **Provenance:** source statements, client answers, developer edits, registry rules, and AI proposals have distinct origins. Preserve raw source evidence and link every derived decision to its evidence or mark it proposed.
4. **Separate certainty, lifecycle, blockers, and approval:** a confirmed requirement can still be blocked; an unclear decision is not the same as an unapproved scope; a proposed component is not a client-confirmed fact.
5. **No silent overwrite:** manual or approved decisions survive analysis. Contradictions create review events and preserve both sides.
6. **One revision boundary:** every accepted state mutation advances a project revision within its transaction. Derived graph, blocker, readiness, brief, questionnaire, and approval records identify the revision they reflect.
7. **Deterministic first:** known registry mappings and structured answers are processed without Gemini. Use Gemini only for semantic interpretation and unfamiliar cases.
8. **Client language:** client questions use ordinary business language; technical intent remains internal and is never required of the client.

## Proposed domain contracts

These are design targets to validate before the first schema migration, not a mandate to create one table per concept. Keep a modular monolith and use relational records for identity and relationships.

See [CANONICAL_DOMAIN_CONTRACTS.md](CANONICAL_DOMAIN_CONTRACTS.md) for the proposed graph-node identity, typed relationship, lifecycle, revision, evidence, questionnaire, approval, readiness, and non-destructive migration contracts.

| Concept | Required durable identity and links | Important lifecycle |
| --- | --- | --- |
| Requirement | project, category, certainty, priority, provenance, revision | confirmed, unclear, missing, conflicting, not applicable |
| Decision | requirement or capability, answer value, owner, evidence, origin | unresolved, answered, uncertain, conflicting, not applicable |
| Capability | canonical registry key or reviewed custom key; linked requirements/decisions | proposed, applicable, excluded, reviewed |
| Architecture component | logical component key, source capabilities, required decisions, provenance | proposed, accepted, overridden, not applicable |
| Relationship | typed from/to IDs, origin, review state, optional blocker semantics | proposed, reviewed, active, rejected |
| Question | stable intent key, technical intent, client text, type, options, mappings, conditions | draft, published, answered, superseded |
| Questionnaire | project revision, selected questions, hashed share token, expiry/revocation | draft, published, submitted, expired, revoked |
| Client answer | questionnaire revision, question ID, canonical value, raw answer, provenance | submitted, reconciled, needs review |
| Scope approval | project revision, actor, timestamp, approved brief snapshot | current, stale, revoked |

Use versioned JSON/YAML registries for domain slots, capability aliases, component rules, and reviewed question templates. Validate registry files at startup and in tests. Unknown domains use the generic registry. Applicability rules must prevent unrelated capabilities such as accounts, payments, cloud hosting, or administration from appearing by default.

Represent graph edges explicitly (`requires`, `depends_on`, `enables`, `blocks`, `conflicts_with`). Define direction and blocker semantics per edge. Do not treat all architecture dependencies as blockers. Persist manual overrides separately from recalculated proposals.

## Integration and API boundary

Keep the current REST API and modular monolith. Existing routes remain supported while responses gain explicit `project_revision` values. Put new behavior in domain services; HTTP handlers validate access and payloads, call one transactional service operation, then return the revision-consistent state.

Candidate route shape, subject to the repository audit at implementation time:

| Route | Purpose | Revision / access rule |
| --- | --- | --- |
| `GET /api/v1/projects/{id}/state` | Read current requirements, decisions, capabilities, graph, blockers, readiness, and approval summary | Authenticated project member; one consistent project revision |
| `GET /api/v1/projects/{id}/architecture` | Read persisted proposed and reviewed logical components and edges | Authenticated project member; include provenance and revision |
| `PUT /api/v1/projects/{id}/questionnaires/draft` | Replace or edit the developer's question selection/order/text | Authenticated editor; optimistic expected revision |
| `POST /api/v1/projects/{id}/questionnaires` | Publish a reviewed questionnaire revision and issue a client link | Authenticated editor; hash token, scope to one immutable question set, expiry and revocation |
| `GET /api/v1/public/questionnaires/{token}` | Read only the public project context and questions authorized by that token | Token hash lookup, active/not-expired check, rate limited; never return private source text or notes |
| `POST /api/v1/public/questionnaires/{token}/responses` | Save or submit client answers | Token scope, questionnaire revision, idempotency key, payload limits, transactional provenance |
| `POST /api/v1/projects/{id}/approvals` | Approve a particular reviewed scope/brief revision | Authenticated authorized actor; approval must reference current revision |
| `GET /api/v1/projects/{id}/brief?revision=current` | Assemble canonical brief and approval history | Authenticated project member; generated from a single revision |

Avoid adding separate routes whose responses duplicate canonical state. Mutations should return stable entity IDs, changed entity IDs, new project revision, review items, and recalculated projections needed by the UI. The client portal must never call internal analysis or source-inspection routes.

## Transaction boundary for client answers

For each submission, use one application service with this ordering:

1. Authenticate the freelancer for private routes, or validate the scoped client token for the public route.
2. Lock or compare-and-swap the project revision and validate the questionnaire's immutable revision.
3. Check the idempotency key. Return the prior result for a replay; do not create duplicate answer evidence.
4. Persist the raw answer and provenance before interpreting open text.
5. Map structured canonical values deterministically. Invoke Gemini only for open text that requires semantic interpretation; validate its structured candidate and preserve uncertainty/conflict.
6. Reconcile only linked requirements/decisions, preserving prior evidence and manual decisions.
7. Recalculate affected capability/component/relationship/readiness projections. For the first version, a deterministic full-project recompute is acceptable if all projections are revision-bound and the transaction remains bounded; optimize only after measured need.
8. Mark existing approval stale if the reviewed scope materially changed; never create approval as a side effect of client submission.
9. Append a change event, advance project revision, persist consistent derived state, and commit.

If interpretation or persistence fails, the previous canonical state remains unchanged. A raw answer must not become a confirmed decision just because a model returned a valid JSON shape. Explicit `not sure` remains unresolved. An answer that conflicts with an earlier confirmed/approved decision is retained as new evidence and surfaced for developer review.

## Frontend workflow wiring

The developer workspace should retain the existing project/source/requirement review and add a single project flow with these transitions:

`Analyze -> Review findings and proposed architecture -> Draft/review questions -> (after authenticated publishing is ready) Share client link -> Review response -> Inspect graph/readiness changes -> Edit brief -> Approve revision`

The client route is a separate public surface with only project context explicitly selected by the developer, language-ready question strings, answer progress, save/resume where safe, submit confirmation, and accessible mobile behavior. Every stage displays whether it is a client fact, developer decision, unresolved item, or system proposal. A visual architecture node opens its persisted explanation and relevant evidence; it is not generated from a frontend-only mock.

## End-to-end acceptance matrix

| Scenario | Evidence required to pass |
| --- | --- |
| Sticker app initial request | Stored source and evidence-backed requirement IDs; “easy to use” unresolved; no assumed login, cloud, AI generation, or platform |
| Review and publish | Developer edits question set; only unresolved relevant decisions are published; public token cannot reveal private notes or source files |
| Structured client answers | Android/manual editing/local storage/no account persist as canonical decisions; only relevant logical components appear; stable prior IDs/evidence remain |
| Uncertain answer | Decision remains unresolved and the next focused question remains available |
| Prompt-based generation added later | Existing manual editing remains; AI-generation proposal and new dependencies/questions appear as reviewable scope change |
| Approval and later change | Approval references a specific revision; a material subsequent change marks it stale without erasing history |
| Reload/restart and duplicate submission | State survives process restart; replay returns the prior submission result and creates no duplicate answer/evidence |
| Other project domains | Generic, website, e-commerce, SaaS, mobile, and internal-tool fixtures show applicable behavior without hardcoding the sticker request |

Each row needs both service/database tests and at least one browser-level path where it describes a user interaction. Test against isolated PostgreSQL for migrations, locking, foreign keys, uniqueness, and transaction behavior; SQLite tests alone do not prove production database semantics.

## Milestones and completion gates

### A — Canonical contracts and registries

- Inventory existing schemas, route behavior, UI flows, migrations, and test fixtures again when implementation is permitted.
- Finalize requirement/decision/capability/component/question identity and revision contracts.
- Add generic, website, mobile, e-commerce, SaaS, and internal-tool registry fixtures with conditional applicability and reviewed questions.
- Keep existing text analysis and saved data backward compatible through non-destructive migrations.

**Gate:** registry validation, applicability, aliases, and stable-ID tests pass on SQLite and PostgreSQL; an unrelated generic utility request does not acquire account/payment/cloud requirements by default.

### B — Text analysis through architecture and blockers

- Extend the existing analysis vertical slice to produce requirement candidates, mapped capabilities, unresolved decisions, and clearly marked component proposals.
- Resolve known components and typed relationships deterministically from registries.
- Use Gemini only for unclear semantics and custom proposals; validate every proposal and retain evidence/provenance.
- Expose persisted architecture, relationship, and blocker APIs; render the same persisted model in the frontend.

**Gate:** the sticker request and representative website, e-commerce, SaaS, and internal-tool requests produce tested, inspectable graph state. The sticker example is a fixture, never production branching logic. Missing account/platform/storage answers affect only relevant components.

### C — Developer-reviewed client questions

- Select a short prioritized batch from unresolved decisions and affected components.
- Use reviewed client-language templates for common decisions and validated Gemini suggestions only for genuinely novel questions.
- Keep technical intent separate from client-visible language; include “not sure” and “help me decide” when appropriate.
- Allow developers to edit, reorder, remove, and save a draft question set tied to a specific project revision.
- Stop at a client-previewable draft in this milestone. Do not issue public links until Milestone D has authenticated project authorization, token scoping, expiry/revocation, and rate limits.

**Gate:** tests prove stable mappings, no duplicates, correct conditional visibility, no questions for already answered decisions, and understandable copy for a non-technical client. The draft persists and can be edited/reordered, but there is no reachable unauthenticated publish action.

### D — Secure client response and reconciliation

- Implement user authentication, project memberships, server-side authorization, rate limits, and private project isolation before publishing public links.
- Enable questionnaire publication only after the preceding security controls are active and tested.
- Generate high-entropy share tokens; persist token hashes, scope, expiry, and revocation state.
- Expose only the approved client-facing project context and selected questions.
- Process canonical choices deterministically; send open text to Gemini only when semantic interpretation is required.
- Validate questionnaire revision, duplicate submissions, and stale answers. Record each answer as new evidence and reconcile transactionally without deleting unrelated state.

**Gate:** authorization and token abuse tests pass; client A cannot access client B's project or private notes; repeated submissions are idempotent; uncertain answers remain unresolved; contradictory answers retain both prior and new evidence for developer review.

### E — Recalculation, approval, and final brief

- Recalculate only affected capabilities, components, relationships, blockers, category readiness, and completeness after an accepted answer.
- Explain every score and blocker; keep information completeness separate from feasibility and approval.
- Generate the brief from canonical state at a particular revision. Keep editable drafts separate from generated state.
- Require an explicit authorized actor for approval. A later material scope revision marks the previous approval stale.
- Provide reliable copy/download output and source links.

**Gate:** browser tests complete the developer-to-client-to-developer flow, including scope expansion, evidence inspection, architecture updates, readiness explanation, approval, reload/restart persistence, and stale-approval behavior.

## Primary acceptance journey

Input: “I want a mobile app where people can create stickers and share them on WhatsApp. It should be easy to use.”

- Extract mobile app, sticker creation, and WhatsApp sharing with source references.
- Mark “easy to use” as vague and ask for measurable expectations.
- Do not assume AI generation, login, cloud storage, or a specific mobile platform.
- Propose logical components only when supported by mapped capabilities; mark architecture as proposed.
- Ask about platform and sticker creation in ordinary language; preserve an uncertain answer as unresolved.
- With answers Android-only, manual image editing, local-only storage, and no account, update the graph without adding AI generation, cloud sync, or authentication.
- On the later request for prompt-based sticker generation, preserve manual editing, add a proposed AI generation capability/component, ask only the new relevant questions, and record a scope change.

## Verification plan

- **Unit:** registry schemas and versions, applicability, capability aliasing, component rules, typed graph validation, blocker propagation, question ranking/branching, deterministic answer mapping, readiness explanation, stale approval rules.
- **API/database integration:** existing project and requirement preservation, transaction rollback, revisions, source/answer provenance, authorization boundaries, token hashing/expiry/revocation, stale questionnaire submissions, idempotency, concurrent answer submissions, migrations on PostgreSQL.
- **AI evaluation:** synthetic human-labeled cases kept separate from prompt-tuning examples; report evidence accuracy, unsupported confirmations, missing-decision coverage, conflict detection, and question quality separately. Mocked tests are not live AI accuracy results.
- **Browser E2E:** developer creates/analyzes/reviews/publishes; client opens scoped link and answers; developer reconciles, inspects changed graph/readiness, updates brief, and approves; reload and restart preserve expected state.
- Run Ruff, pytest, PostgreSQL integration/migration checks, frontend lint/typecheck/build, and Playwright. Run opt-in live Gemini evaluations only with synthetic data and report actual calls/results.

## Hackathon and repository integrity

The official organizer page currently describes Round 1 as planning and Round 2 as the build window beginning 19 December 2026 at 10:00 IST, with Round 2 limited to Round 1 qualifiers. The three current product commits (`0e4903b`, `8549d63`, `28d480f`) were recorded on 17 December 2026 at 16:07, 16:31, and 17:05 IST, during the published Round 1 planning period and before Round 2. Preserve that real history; do not backdate or represent this work as Round 2 implementation. Before submission, obtain one written clarification from the organizer about whether and how this existing Round 1 code baseline may be used, and disclose the prior work, significant AI assistance, libraries, and assets.

Source: [CodeUnited India 2026 official organizer page](https://wecodecoders.in/events/codeunited-india).
