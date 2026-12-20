# Requirement Discovery V4 — deep discovery slice

Date: 2026-12-20

## Implemented behavior

Capability registry entries can declare applicable discovery dimensions and connect dimensions to canonical decision identities. A deterministic coverage read model assesses those dimensions against persisted decisions, source-linked requirements, and reviewed workflow details. It distinguishes understood, partially understood, unclear, unexplored, awaiting review, and not applicable. Open coverage areas include an explanation and recommended owner/action; they are not automatically turned into new features.

The initial extraction can request one supplemental semantic investigation when deterministic registry mapping identifies at least two unresolved high-impact decisions for an active registered capability. The backend provides specific gap targets and a small current-project context packet. Candidate merging is additive: an existing requirement, goal, workflow, capability, component, or question is not overwritten by the second response. Provider errors and project-state races preserve the first-pass analysis and are recorded as incomplete discovery.

Workflow analysis and persisted workflow records now include required information, business rules, state transitions, recovery paths, and acceptance criteria. Developer edits are protected during later analysis. The workspace exposes discovery coverage and progressive disclosure of open areas.

## Verification performed

- SQLite backend suite: **110 passed, 1 skipped** (the existing opt-in PostgreSQL test was skipped in this run).
- Focused coverage, workflow, discovery, API, and registry suite: **73 passed**.
- PostgreSQL 17 concurrency/rollback integration: **1 passed** using a temporary dedicated `*_test` database.
- Fresh PostgreSQL 17 migration upgrade and downgrade/upgrade: passed; `alembic check`: **no new operations detected**.
- Ruff, frontend lint, TypeScript check, and production build: passed.
- Playwright: **6 passed** after fixing absent-coverage and legacy workflow-detail compatibility errors exposed by the initial run.

Provider success and failure for the targeted second pass are tested with mocked results. Those tests establish state handling and merge semantics, not model accuracy.

## Semantic evaluation status

No V4 live Gemini evaluation was run. This checkout has no configured Gemini credential. No V4 input/output token counts, provider latency, cache-hit measurements, or semantic quality scores are claimed.

The previous [V3 held-out review](./V3_HELD_OUT_REVIEW.md) remains a useful historical baseline, but its term-overlap numbers are lexical proxies. They do not establish semantic correctness, and they cannot be compared to the V4 path because the new V4 path has not been run on that corpus. A human-reviewed V4 evaluation is still required before claiming that deep discovery improved requirement recall, gap relevance, or question usefulness.

## Remaining limitations

- Coverage dimensions currently come from reviewed capability patterns and persisted workflow fields. They do not yet cover every project-level concern or unfamiliar capability dimension.
- The targeted pass is gated by registered capability decision mappings; it is not a general second interview and does not recurse.
- Coverage gaps are diagnostic read-model entries. A dimension is not yet a first-class persisted gap record and does not independently create a questionnaire item unless an existing canonical decision/template provides that link.
- Exact quotation validation is provenance checking, not proof that a semantic interpretation follows from the quotation.
- The provider is unavailable in this checkout without user-managed environment configuration. Live evaluation remains outstanding.
