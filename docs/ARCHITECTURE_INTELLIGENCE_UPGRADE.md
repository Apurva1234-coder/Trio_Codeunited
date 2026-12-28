# Architecture intelligence upgrade

## Findings

The previous component registry contained a generic application service and a small
set of domain-wide triggers. Domain labels could create components without supporting
functional requirements. Prerequisite expansion also introduced generic services.
Capabilities could be promoted directly into components, and capability trace links
used broad substring matching. The graph exposed most filters and actions together.
Readiness could propagate developer review status through hard dependencies.

## Workflow

1. Preserve the source and reconcile validated canonical requirements as before.
2. Classify requirement records for architecture discovery. Goals, responsibilities,
   constraints, external dependencies and unresolved decisions remain traceable.
3. Match eligible functional requirements to capability definitions. Resolve component
   rules from capabilities, supported domains and source context. Conditional
   proposals remain subject to developer review.
4. Validate novel model proposals against source quotes and canonical references.
   Reuse registered components and reject generic or duplicate labels.
5. Build typed relationships for applicable components. Hard prerequisite edges
   are stored from prerequisite to dependent. Data-flow edges describe the source
   component's action toward the target. Only hard prerequisites propagate blockers.
6. Recalculate after client answers and developer review. Retain stable component IDs,
   review decisions and project history. Use **Refresh architecture proposals** in
   an existing project to apply the updated registry to its current requirements.

Component applicability, review status and readiness are independent. Approval of a
conditional component requires an applicability decision before it can be ready.
Registry inference is deterministic and does not make additional model calls.

## Interface

Architecture, Dependencies, Blockers and Traceability remain available. Search,
groups and status are accessible above the canvas. Advanced filters contain review,
entity and relationship filters. Blocker filters appear in Blockers. Selection reveals
directional exploration and related questions. Click the canvas background or press
Escape to clear selection. The toolbar includes list, fullscreen and automatic layout
icons. Reset is in the Layout menu.

## Verification

Run backend tests with `python -m pytest`, lint with `python -m ruff check app tests`,
and frontend checks with `npm run lint`, `npm run build` and Playwright.
The new deterministic scenarios cover minimal and detailed commerce, mobile,
informational websites, AI SaaS, multiple domains, internal tools, explicit uncertainty,
scope changes, repeated resolution and communication links.

The full backend suite passed 345 tests with one PostgreSQL-only test skipped.
The final focused architecture run passed 33 tests. Ruff, frontend lint and the
production build passed. All 32 Playwright tests passed using Microsoft Edge.

The isolated live check runs with `python -m scripts.verify_architecture_live --live`
from `backend`. The ceramics request produced seven software proposals, including
conditional media, checkout and order management. The first attempt encountered a
Gemini 503. The retry completed the initial analysis, while the supplemental
investigation reached its token limit. No project records were added to the local
development database by this check.

### Changed areas

- Backend architecture, semantic classification, capability validation, readiness,
  registry rules and schemas, API refresh and component review, and the model prompt
- Database model and migration `b61d83c4e920`
- Frontend graph, relationship display, traversal, controls, styles and API integration
- Backend scenario tests, browser tests and the opt-in live verification script

For manual verification, open a project or create one with the ceramics request.
Analyze it, inspect Architecture and Traceability, and confirm that photo provision
and launch timing remain source claims. Inspect the conditional catalogue, checkout,
payment and order proposals and their relationships. Review the page-count question,
submit a client answer and refresh the graph. Check that existing component reviews
and project history remain available. Exercise the four tabs, filters, keyboard
selection, zoom, fit, layout reset and component review controls.

## Limitations

Registry rules cover known capabilities. Novel workflows still depend on validated
model proposals and developer review. Source classification uses conservative
text rules and may need correction for unusual phrasing. Conditional architecture
is a planning proposal. Live Gemini extraction quality and PostgreSQL concurrency
require separate integration verification.

The supplied project folder had no Git metadata. A new local repository records the
supplied snapshot as its baseline and the upgrade as a subsequent commit. No remote
was configured or pushed.

## Files modified

- `backend/app/ai/harness/tasks/architecture_components.md`
- `backend/app/main.py`
- `backend/app/models.py`
- `backend/app/registries/data/components.json`
- `backend/app/registries/schemas.py`
- `backend/app/registries/service.py`
- `backend/app/schemas.py`
- `backend/app/services/architecture.py`
- `backend/app/services/capabilities.py`
- `backend/app/services/readiness.py`
- `backend/app/services/readiness_scores.py`
- `backend/app/services/semantic_entities.py`
- `backend/migrations/versions/b61d83c4e920_architecture_intelligence.py`
- `backend/scripts/verify_architecture_live.py`
- `backend/tests/test_api.py`
- `backend/tests/test_architecture.py`
- `backend/tests/test_architecture_intelligence.py`
- `docs/ARCHITECTURE_INTELLIGENCE_UPGRADE.md`
- `frontend/e2e/architecture.spec.ts`
- `frontend/src/app/page.tsx`
- `frontend/src/components/ArchitectureGraph.tsx`
- `frontend/src/components/architecture/Relationship.tsx`
- `frontend/src/components/architecture/explorer.css`
- `frontend/src/components/architecture/graph.ts`
- `frontend/src/lib/api.ts`
# Conditional proposals from explicit capabilities

An explicitly source-linked capability can produce a conditional logical
component proposal while capability review is pending. The proposal remains
unapproved, and its capability decisions still require developer review.
Unverified, inferred, rejected, and unsupported capabilities do not use this
fallback.
