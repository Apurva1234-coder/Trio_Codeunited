# Canonical Domain Contracts (Planning Draft)

Status: proposed contract; validate against the live code and organizer gate before implementation. This file defines behavior and relationships, not production schemas.

## Design target

BriefReady needs one authoritative project state that can support requirements, decisions, capabilities, proposed components, dependencies, questionnaire answers, readiness, and approval without turning each feature into an unrelated JSON blob. Keep PostgreSQL relational for identity, ownership, and relationships; use JSONB only for genuinely flexible values such as typed answers and registry metadata.

## Identity and graph nodes

Use a common `ProjectNode` identity for entities that participate in the project graph. Keep typed detail records for each node kind so database constraints and API schemas remain explicit.

| Record | Key fields | Identity rule |
| --- | --- | --- |
| `Project` | `id`, `state_revision`, timestamps | Existing project UUID is retained; every accepted project mutation advances `state_revision` once |
| `ProjectNode` | `id`, `project_id`, `node_type`, optional `registry_key`, `instance_key`, `origin`, `review_state`, `created_revision`, `updated_revision` | UUID never changes; registry-backed identities have unique `(project_id, node_type, registry_key, instance_key)` when an instance key is required |
| `Requirement` detail | `node_id`, title, description, category, certainty, importance, owner, disposition, manual fields | Preserve existing requirement IDs; title edits do not change ID or registry identity |
| `Decision` detail | `node_id`, `decision_key`, `answer_value`, `answer_status`, owner | Stable key comes from an applicable domain slot; a client answer updates the same decision node |
| `Capability` detail | `node_id`, `capability_key`, display label, state | Known synonyms normalize to one registry key; custom capabilities remain explicitly proposed |
| `ArchitectureComponent` detail | `node_id`, `component_key` or custom proposal key, rationale, state | One stable node per logical project component instance; technology choices are separate optional recommendations |

Questions and approvals are workflow records rather than graph nodes. They reference node IDs and project revisions. A free-form polymorphic `entity_type/entity_id` evidence reference is prohibited because it cannot enforce foreign keys. Graph relationships and evidence point to `ProjectNode` IDs.

## Separate certainty, decision, blocker, and approval state

Keep these independent; do not overload a single `status` column.

| Concern | Canonical values / source |
| --- | --- |
| Requirement certainty | `confirmed`, `unclear`, `missing`, `conflicting`, `not_applicable` |
| Scope disposition | `included`, `excluded`, `undecided`; conflicting statements remain in conflict records |
| Decision lifecycle | `unresolved`, `answered`, `uncertain`, `conflicting`, `not_applicable` |
| Capability state | `proposed`, `applicable`, `excluded`, `needs_review`, `not_applicable` |
| Component state | `proposed`, `accepted`, `overridden`, `rejected`, `not_applicable` |
| Relationship review | `proposed`, `reviewed`, `rejected` |
| Blocker state | Derived from an active relationship's explicit blocker policy and unresolved prerequisite; never inferred from certainty alone |
| Approval state | Derived from a scope approval tied to a particular revision: current, stale, or revoked |

An architecture proposal can be blocked while a requirement is confirmed. An unclear client decision does not imply the requirement is missing. `not_applicable` must include its actor/rule and reason. A registry slot creates a missing decision only after applicability is established; merely loading a domain template must not manufacture requirements.

## Relationships and evidence

### `ProjectRelationship`

Required fields: `id`, `project_id`, `from_node_id`, `to_node_id`, `edge_type`, `origin`, `review_state`, `blocker_policy`, `created_revision`, optional `reviewed_by` and timestamps.

- `edge_type`: `requires`, `depends_on`, `enables`, `blocks`, or `conflicts_with`.
- Direction is defined by edge type in one shared registry and documented in API output.
- `blocker_policy` is explicit (`hard`, `conditional`, `informational`, `none`); edge existence alone does not imply blocking.
- Both endpoints are foreign keys to nodes in the same project. Validate same-project ownership in service logic and with a composite database constraint where practical.
- Prevent duplicate active edges with a uniqueness rule over project, endpoints, type, and active identity. Rejected proposals remain in history.
- Detect cycles only among hard prerequisite edges. Other relationship types may legitimately form cycles.
- Manual overrides are durable relationship records with `origin=developer`; registry recomputation must not delete them.

### `EvidenceRecord` and `NodeEvidence`

`EvidenceRecord` stores provenance with an explicit `evidence_kind` such as `source_quote`, `client_answer`, `developer_decision`, or `registry_rule`. Source quotes reference immutable `Source` rows and retain exact quote/offset/page/timestamp plus verification method/result. Client-answer evidence references the immutable `ClientAnswer` record. Registry evidence references the versioned registry rule key. Do not label every provenance type as a client-source quotation.

`NodeEvidence` is a junction from `ProjectNode` to `EvidenceRecord`, with relation purpose (supports, contradicts, or context) and creation revision. The evidence record can support multiple nodes without duplicating its original payload.

For the existing text workflow, migrate each `RequirementEvidence` row into an `EvidenceRecord` plus `NodeEvidence` without changing requirement IDs, evidence IDs where feasible, source IDs, quotations, or offsets. Keep the old relation and compatibility reads until all API consumers use the normalized relation.

### `ConflictRecord`

Required fields: stable ID, target node ID, previous and incoming disposition/status, links to both supporting `EvidenceRecord` values where available, summary, open/resolved state, resolver, and revision. A contradiction between old source evidence and a client answer must retain both evidence links; a summary string alone is insufficient provenance.

## Revision and change records

Add a monotonic `Project.state_revision`. A `ProjectChange` record has `(project_id, revision)` unique, actor/origin, operation type, affected stable IDs, timestamp, and a compact change summary. Apply the domain mutation, append the change, increment revision once, and save derived snapshots in the same transaction. Failed operations leave the revision unchanged. Never create a revision by changing an analysis cache.

Any stored graph, blocker, readiness, questionnaire, generated brief, or approval output must record the revision it describes. A read endpoint must return a consistent revision or explicitly report stale derived data; it must not combine projections from different revisions silently.

## Questionnaire and response records

- `QuestionTemplate` lives in versioned, validated registry files. It contains a stable `question_key`, internal technical intent, client-facing wording, answer type/options, canonical answer values, helper copy, priority, applicability, target decision/capability keys, and deterministic follow-up rules.
- `Questionnaire` stores project/revision, owner, status, expiry/revocation, and a cryptographic hash of a high-entropy share token. The raw token is returned once on publish and never stored or logged.
- `QuestionnaireItem` snapshots question wording/options/condition and stable target node IDs at publication; later registry edits do not rewrite a link already sent to a client.
- `QuestionnaireSubmission` has a unique idempotency key scoped to the questionnaire and submission state. Replays return the original result.
- `ClientAnswer` stores the raw answer, canonical value if known, answer status, actor/token scope, question and target IDs, source revision, resulting revision, and review state. “I'm not sure” stays unresolved. Open text is evidence, not a decision until validated/reviewed.
- Public questionnaire reads expose only explicitly selected client context and published questions. They never return original source files, private notes, model prompts, or unrelated project records.

## Approvals and readiness

`ScopeApproval` references project revision, brief revision/hash, authorized approver, timestamp, and immutable reviewed summary. A later material scope change creates a change record that makes the previous approval stale; it does not edit or delete the historical approval. Silence, questionnaire submission, or an AI suggestion never creates approval.

`ReadinessSnapshot` is a deterministic projection for a project revision. Keep completeness, unresolved critical decisions, hard blockers, and approval progress as separate values with a machine-readable calculation explanation. Exclude only explicitly non-applicable weighted slots. Do not present a percentage as a success guarantee.

## Registry contracts

Use separate validated files for `domains`, `capabilities`, `components`, and `questions`, each with a registry version. Pydantic validation runs in CI and at app startup. Definitions are language-independent; localized strings are presentation values.

- A domain definition lists applicable slots and conditions, not a list of features to add unconditionally.
- A capability definition has one stable key, reviewed aliases, matching hints, and applicable domains. Matching a name proposes a mapping; it does not confirm the requirement.
- A component definition has trigger capabilities, required decision keys, conditional dependencies, blocker policies, review questions, and optional vendor-neutral implementation suggestions.
- A question definition maps to decision/capability keys, has everyday wording and canonical answer values, and specifies conditional follow-ups deterministically.
- Unknown project types fall back to the generic definition and may receive clearly marked AI proposals for human review.

## Non-destructive migration sequence

1. Add `Project.state_revision` and revision/change tables with defaults that preserve current projects.
2. Add `ProjectNode` and backfill each current requirement using its existing `Requirement.id` as the node ID and preserving its project ID. Add/validate the detail-table foreign key after backfill; do not generate replacement requirement IDs. Keep existing `Requirement` columns and API shape during transition.
3. Backfill node evidence from current normalized `RequirementEvidence`, preserving source IDs, quotations, offsets, and evidence IDs where feasible. Migrate open/resolved `RequirementConflict` rows to `ConflictRecord` with stable IDs and provenance links. Do not delete old tables in the first migration.
4. Add decision, capability, component, relationship, question, submission, approval, and readiness tables only as their vertical slice is implemented; do not create empty scaffolding tables for future phases.
5. Dual-read during a release only where necessary; write one authoritative representation, verify counts and joins, then remove compatibility code in a later explicit migration after tests prove data preservation.
6. Test upgrade and rollback expectations against isolated PostgreSQL with seeded current records. Rollback must not silently discard newly authoritative user data; destructive downgrades require an explicit export/backup plan.

## Current baseline gaps this contract addresses

The inspected current code has string requirement statuses limited by Pydantic to Confirmed/Unclear/Missing, evidence links only for requirements, no project revision, and no first-class graph, decision, capability, questionnaire, answer, membership, readiness, or approval records. Treat this document as a proposed target until each model, migration, service, API route, UI path, and test is actually implemented.
