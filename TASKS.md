# Tasks

## Milestone A — Canonical contracts and registries

- [x] Review and finalize `docs/CANONICAL_DOMAIN_CONTRACTS.md` against the existing source and tests.
- [x] Define and implement source/requirement/brief provenance, stable requirement identities, and project revisions.
- [x] Add validated versioned generic, website, mobile, e-commerce, SaaS, and internal-tool domain registries plus a capability alias registry.
- [x] Connect applicability rules and aliases to text analysis; test that unrelated defaults are not suggested.
- [x] Add monotonic project revisions and change events for source intake, requirement reconciliation, requirement edits, and brief edits.
- [x] Preserve legacy project data and create an initial baseline event in an additive migration.
- [x] Add durable capability, architecture-component, and typed relationship records. A separate decision entity remains deferred until questionnaire answer reconciliation.

## Milestone B — Architecture and dependencies

- [x] Map evidence-backed requirements to canonical capabilities.
- [x] Resolve reviewable logical architecture components from registries.
- [x] Persist typed relationships and blocker semantics.
- [x] Validate dangling references and cycles across registered graph relationships.
- [x] Connect graph APIs and visual rendering to persisted project state.

## Milestone C — Clarification questions

- [x] Prioritize unresolved decisions by criticality and affected components.
- [x] Add client-friendly question templates, technical intent, canonical answer values, and validated choice definitions.
- [x] Add developer question review, editing, ordering, removal, and persisted draft revisioning.
- [x] Add bounded deterministic conditional follow-up branches for supported structured answers.
- [x] Implement authenticated, scoped, expiring and revocable client links.

## Milestone D — Authenticated client loop

- [x] Add authentication, memberships, project authorization, and private data isolation.
- [ ] Add distributed rate limits for public endpoints.
- [x] Add secure hashed share tokens with expiry and revocation.
- [x] Add mobile-friendly client questionnaire and progress/submission states.
- [x] Reconcile structured and open-text answers idempotently and transactionally.

## Milestone E — Readiness, approval, brief, and E2E

- [x] Recalculate graph, blockers, and readiness after answers.
- [x] Generate revision-bound editable briefs with evidence and proposed architecture clearly distinguished.
- [x] Add explicit scope approval and stale-approval handling.
- [ ] Verify the full developer/client/developer journey and reload persistence against a running backend.

## Complexity discovery

- [x] Extend the active domain registry and validate shared capability references.
- [x] Add bounded breadth-first complexity traversal with conditional branches and discovery paths.
- [x] Validate source-linked Gemini relevance assessments within the existing supplemental call.
- [x] Reevaluate affected complexity branches after client answers and link selected decisions to component blockers.
- [x] Add deterministic regression tests and an offline eight-scenario comparison.
- [ ] Run live Gemini comparisons and independent semantic review of question usefulness.

## Deferred

- [ ] PDF/image/audio/video inputs.
- [ ] Dynamic translation and advanced localization.
- [ ] Automatic pricing or estimates.
