# Blocker intelligence

## Model and root cause

The previous graph calculated blockers from explicit requirement edges and exact
component references. Capability-generated decisions were linked to capabilities
but did not have those explicit edges. Component review state could therefore
hide open decisions. Readiness also counted unrelated decisions as component
support, and graph and readiness requests could observe different revisions.

The existing reconciliation and registry remain authoritative. Capability slots
can declare a blocking activity and category. A slot applies only to a decision
linked to that active capability and to components identified by its registry
contracts. Explicit reconciled constraints and conflicts are also considered.
For older records missing both capability parent fields, an exact decision
identity can recover a link when only one active capability declares that slot.
Ambiguous matches and explicitly inactive parent links are left unresolved.
The projection groups impacts by canonical decision ID and derives stable UUIDs
from the project and decision. Technical review issues use component and issue
keys. Evidence and questions retain their source identities.

## Evaluation

- Roots are active, conditional or resolved. A client decision requires a
  confirmed, clear, applicable record with verified evidence or a canonical
  value. An incomplete response leaves the decision open.
- Hard edges run from prerequisite to dependent. Breadth-first traversal
  records a shortest path, visits each component once per root and terminates
  on cycles. Runtime, data, external and optional edges do not transfer
  constraints. Conditional edges transfer them only when explicitly marked
  hard and applicable. An unassessed explicit hard prerequisite requires
  review before its dependent can proceed.
- A genuine blocked prerequisite takes precedence over clarification, which
  takes precedence over pending developer review. Approval and applicability
  remain separate dimensions. An open decision can affect a specific activity
  while independent work on the component remains possible.
- The authenticated intelligence endpoint returns the graph and readiness
  together, retrying when the project revision changes. Existing mutation
  pipelines reconcile decisions and questions. The frontend refreshes the
  snapshot after changes and rejects stale refresh responses.
- Traceability projects source evidence, questions and blockers alongside
  requirements, capabilities and components. Projections do not create
  additional persisted records or call Gemini.

## Regression example

In the ceramics regression scenario, payment decisions previously had no active
blockers because their capability links were not evaluated. The new projection
scopes unresolved payment decisions to payment integration and keeps independent
components available for their own review. Only an applicable hard prerequisite
can propagate that constraint. Runtime links alone do not block order management.
The local Northstar storefront snapshot previously showed seven components,
seven relationships and zero blockers. The updated snapshot shows seven
components, two active roots and one affected component. Payment processing
awaits clarification, and six components await developer review. Its graph
and readiness revisions match.

## Manual verification

1. Open [BriefReady](http://localhost:3000/) and select the ceramics project.
2. Open Architecture, then Blockers. Inspect the root, activity, affected
   components, evidence and linked clarification question.
3. Open Dependencies to inspect typed arrows and independent components.
   Open Traceability to follow the decision, question and source evidence.
4. Answer a linked question through the existing client workflow. Refresh and
   check that the decision, blocker and readiness agree. An incomplete answer
   should leave the relevant blocker active.
5. Approve or reject a component and check the updated views and readiness.

## Storage and limitations

No migration is required. Existing project records, answers, evidence,
approvals and revision history are retained. Blockers are derived on read.
There is no separate historical blocker ledger. Registry activity policies
cover known decision types. Novel decisions require a supported explicit
constraint or a future registry policy. The projection cannot infer a genuine
development prerequisite from a runtime relationship alone.

## Files

- `backend/app/services/blocker_intelligence.py` and
  `trace_projection.py` implement the projections.
- `architecture.py`, `dependency_intelligence.py`, `readiness.py`,
  `readiness_scores.py` and `semantic_entities.py` share the reconciled state.
- `backend/app/main.py`, `schemas.py` and the registry schema and
  `capabilities.json` expose snapshots and activity policies.
- `frontend/src/app/page.tsx`, `components/ArchitectureGraph.tsx` and
  `lib/api.ts` synchronize and display the snapshot.
- Backend blocker and API tests and frontend architecture, client workflow,
  analysis retry and snapshot fixtures cover the integration.

The existing payment API test now expects clarification for the payment
component and checks the originating active root. This reflects the corrected
status precedence. Independent components retain their review status.

## Validation

The backend passed 406 tests with one PostgreSQL integration test skipped.
The affected browser suites passed 32 tests using Edge. Backend lint, frontend lint,
TypeScript and the production build passed. Backend tests cover the ceramics
brief, multiple domains, scope changes, conditional edges, cycles, incomplete
answers and stable trace identifiers. The PostgreSQL integration test is opt-in
and was skipped in the local run. Automated tests used mocked Gemini responses.
