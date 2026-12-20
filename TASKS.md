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
- [ ] Add deterministic conditional follow-up branches for structured answers.
- [ ] Keep public link issuance disabled until Milestone D authentication, authorization, and token controls pass.

## Milestone D — Authenticated client loop

- [ ] Add authentication, memberships, project authorization, rate limits, and private data isolation.
- [ ] Add secure hashed share tokens with expiry and revocation.
- [ ] Add mobile-friendly client questionnaire and progress/submission states.
- [ ] Reconcile structured and open-text answers idempotently and transactionally.

## Milestone E — Readiness, approval, brief, and E2E

- [ ] Recalculate affected graph, blockers, and explainable readiness after answers.
- [ ] Generate revision-bound editable briefs with evidence and proposed architecture clearly distinguished.
- [ ] Add explicit scope approval and stale-approval handling.
- [ ] Add Playwright coverage for the full developer/client/developer journey and reload persistence.

## Deferred

- [ ] PDF/image/audio/video inputs.
- [ ] Dynamic translation and advanced localization.
- [ ] Automatic pricing or estimates.
