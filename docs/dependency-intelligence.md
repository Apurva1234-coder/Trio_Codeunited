# Dependency intelligence

## Root causes

- The resolver used component-specific connection lists and inferred hard prerequisites from co-occurrence.
- Workflow evidence and verified requirement scope did not participate in relationship matching.
- The Dependencies tab hid data, runtime and external relationships.
- Readiness treated all linked decisions as prerequisites, including decisions with no blocking relationship.

## Design

The previous resolver relied on a small set of component-to-component connections. It also treated some optional scope combinations as hard prerequisites. The dependency view hid data, runtime and integration edges, which made the graph appear more disconnected than the stored architecture.

Components can now declare independent responsibility contracts in the component registry. Each contract names a subject and an operation. The resolver matches complementary operations for active components with confirmed, included requirements and verified source evidence. Capability restrictions can narrow a contract to relevant requirements. An absent provider produces no edge. Accepted workflows can contribute explicit source-backed relationships when they reference requirements for both endpoints.

The graph also recognizes narrowly worded source statements about development prerequisites and explicit interactions between components. Ambiguous development prerequisites remain conditional. Semantic proposals from the existing Gemini analysis are checked against current evidence before they become relationships. Graph matching and recalculation make no additional model calls.

## Direction and readiness

| Relationship | Arrow | Readiness impact |
| --- | --- | --- |
| Hard prerequisite | prerequisite → dependent | Propagates blockers |
| Conditional prerequisite | possible prerequisite → dependent | No automatic propagation |
| Runtime communication | caller → service | No automatic propagation |
| Data access | reader or writer → data provider | No automatic propagation |
| External integration | consumer → integration | No automatic propagation |

The shared project graph supplies architecture, dependency groups, traceability, blockers and readiness. Only hard edges participate in blocker traversal. Hard cycles are omitted and surfaced for review. Independent components remain visible in the Dependencies view.

## Storage and operation

Migration `c82e94d5f031` adds relationship evidence, an active flag and relationship revision history. Reconciliation retires obsolete edges and restores their IDs when they return. Existing project changes, component approvals and source evidence remain in place.

From the backend directory, run `python -m alembic upgrade head`, then `python -m scripts.reconcile_dependency_graph` for a dry run. Add `--apply` to commit the recalculation. Use `--project ID` to restrict the operation. Back up the database before upgrading.

## Limitations

Registry contracts cover known responsibilities. Novel interactions without explicit source wording or a supported semantic proposal remain unconnected until reviewed. Text matching deliberately recognizes a small set of explicit phrases. Conditional links do not automatically become hard prerequisites when a decision is resolved unless the current evidence establishes the prerequisite. Workflow evidence quality depends on the existing source verification process.

## Changed files

- Backend graph and storage use `app/services/dependency_intelligence.py`, `app/services/architecture.py`, `app/models.py` and `app/schemas.py`.
- Registry changes are in `app/registries/schemas.py` and `app/registries/data/components.json`.
- Migration and operations use `migrations/versions/c82e94d5f031_dependency_evidence.py`, `scripts/reconcile_dependency_graph.py` and `scripts/evaluate_intelligence.py`.
- Backend tests cover `tests/test_dependency_intelligence.py`, `tests/test_architecture.py`, `tests/test_api.py` and `tests/test_evaluation_runner.py`.
- Frontend changes are in `src/lib/api.ts`, `src/components/ArchitectureGraph.tsx`, `src/components/architecture/Relationship.tsx` and `e2e/architecture.spec.ts`.
- Repository changes include `.gitignore` and this document.

## Validation

The tests exercise contract matching across eight types of subjects, source evidence checks, conditional applicability, explicit hard prerequisites, cycle handling, duplicate prevention, blocker isolation, and retirement and restoration after scope changes. Integration fixtures cover commerce, informational sites, mobile, SaaS, AI, booking, internal tools and multi-domain briefs.

Frontend lint and production build passed. All 24 architecture browser tests passed using Microsoft Edge. Local database migration and reconciliation completed successfully, with zero changes on a second reconciliation.

The final backend suite passed 399 tests with one skipped. External Gemini access was disabled during testing. The local seven-component example produced seven relationships.
