# Architecture decisions

## 2026-12-17 — Modular monolith for the MVP

Use a Next.js frontend and FastAPI backend in one repository. The mandatory workflow needs a real API boundary and persistent backend, but separate services would add deployment and coordination work without current value.

## 2026-12-17 — Gemini returns candidates, backend owns truth

Gemini structured output is untrusted candidate data. The backend validates quotes against preserved source text and stores canonical requirement status only after verification. This directly reduces unsupported confirmed claims.

## 2026-12-17 — PostgreSQL first, Redis optional

Use PostgreSQL for authoritative records and validated cache entries. The core cache does not depend on Redis.

## 2026-12-17 — Local MVP is explicitly single-user

Authentication and project authorization are not yet implemented. The initial app is limited to a local developer workspace and must not be exposed as a shared service until authorization is added.

## 2026-12-17 — Canonical requirements are reconciled, not regenerated

Keep requirement rows stable across new client communications. Prefer exact normalized identity and use conservative fuzzy matching only when there is one clear match; uncertain matches require human review. Protect user-edited fields and accumulate source-linked evidence. Destructive full replacement would lose approvals, IDs, and provenance.

## 2026-12-17 — AI cache, project state, and brief draft are separate

Cache only validated candidate extraction envelopes. Store each analysis presentation snapshot separately and store user-edited brief text as an independent revisioned draft. This prevents cache reuse from reverting edits or mixing old generated artifacts with current project requirements.

## 2026-12-17 — Unsupported claims are review items

An unsupported AI quotation indicates an analysis problem, not a client omission. Reject the candidate from canonical requirements and report it for review rather than labeling it Missing. Basic rule-based negation and contradiction checks can flag simple cases; nuanced semantics remain for human review.

## 2026-12-17 — Domain and capability rules are versioned JSON

Keep initial domain and capability registries as checked-in JSON validated by Pydantic at application import and in tests. Resolve known aliases deterministically and fall back to the generic domain for unknown project types. Registry templates may add Missing decisions only when applicable; they must not assert client facts or introduce unrelated account, payment, or cloud features. Keep the provider extraction cache independent from registry-derived output so registry updates can be recomputed without another Gemini call.

## 2026-12-17 — Project revisions are append-only

Advance one project revision for each transaction that changes accepted source, requirement, or brief state, and record its origin, operation, affected IDs, and summary in `ProjectChange`. A cache replay with no canonical state change does not advance the revision. Existing projects receive a baseline event instead of pretending their prior history is known.

## 2026-12-17 — Logical architecture is registry-resolved and reviewable

Persist normalized capabilities with evidence requirement IDs, then resolve logical component proposals and typed relationships from versioned registries. Keep provider/framework choices out of this layer. Recalculate deterministic relationships and blockers from current canonical requirements, while preserving manually reviewed component choices. Store polymorphic edge endpoints as typed IDs with project scoping and database checks; add full graph reference/cycle validation before client answer reconciliation.

## 2026-12-17 — Client questions are separately versioned project drafts

Keep questions in stable project-scoped records rather than only inside immutable AI analysis snapshots. Resolve common questions from validated human-reviewed templates, map canonical answer values separately from labels, and preserve developer edits/order/removal during analysis refresh. A question closes when its linked requirement is confirmed. Do not publish client access until authentication and token controls exist.

## 2026-12-17 — Capability-derived decisions have explicit applicability and provenance

Store applicability independently from certainty, approval, and scope disposition. Capability rules evaluate to true, false, or unknown; unknown requirements remain conditional and are not shown as active client questions or counted in readiness. Persist generated requirements with stable IDs, parent decisions, capability keys, and a human-readable activation reason. When a parent decision changes, mark a previously generated slot not applicable instead of deleting it. This keeps evidence and references stable while preventing unrelated projects from inheriting every possible capability question.

## 2026-12-17 — Goals are persistent evidence-backed project entities

Persist extracted business and user goals with stable project-scoped identities rather than leaving them only in an analysis response. Require source-verifiable quotations for extracted goal candidates and link requirements to goals using a nullable foreign key. Reconcile evidence and preserve manually owned goal fields across reanalysis. Exact quotation checks establish provenance, not semantic entailment, so uncertain goal interpretations remain reviewable. This supports goal-to-requirement traceability without making AI output authoritative by itself.

## 2026-12-17 — Validate AI relationships independently from evidence-backed facts

If a structured model response contains an unknown parent-goal reference, preserve unrelated candidate requirements that independently pass source evidence validation. Omit the dangling relation and create a review item. Rejecting the whole response would turn one malformed link into loss of otherwise supported project facts.

## 2026-12-17 — Interpreted workflows remain reviewable canonical records

Persist source-verified workflow candidates separately from requirements so actor, trigger, ordered steps, outcomes, alternatives, and failure scenarios remain structured and traceable. Link candidate requirement titles to canonical requirement IDs during reconciliation and accumulate evidence under stable actor/goal identities. Mark AI-interpreted workflows as requiring developer review: matching an exact source quote proves provenance but cannot validate every inferred step. Workflow-based expansion into new requirements and readiness remains a separate deterministic milestone.

Workflow candidates can refer to extracted goal keys, but project state stores only canonical goal IDs. Resolve these links during the same reconciliation transaction as requirements, and retain unlinked workflows with a review item if a referenced key is unknown. This keeps semantic identifiers from the model out of authoritative project relationships.

AI-interpreted workflows remain review-required until an authorized developer explicitly approves or excludes them. Developer edits to steps or failure scenarios are marked manual and survive reanalysis. Any workflow review change advances the material scope revision so an earlier client approval cannot remain current against changed content.

## 2026-12-17 — Capability slot matching must use the candidate's semantic label

Do not classify a requirement by matching aliases against its free-form description. Incidental words can collapse a distinct feature into a broad slot (for example, appointment booking was relabeled as target users because its description mentioned customers). Match reviewed slot titles, keys, and aliases against the candidate title/category, then retain unmatched evidence-backed requirements for capability expansion. New registry modules must be covered through the full analysis, question, architecture, and client-answer path.

## 2026-12-18 — Track active capability support separately from historical derivation

Keep existing parent-capability provenance as historical support and add an explicit active-support field. Shared requirement slots can be supported by multiple modules; their current applicability is the union of active and conditional supporters, independent of registry order. Architecture consumes only current supporters. Conditional or inactive parent decisions must not reuse stale canonical values to activate descendants.

## 2026-12-18 — Propagate blockers only along typed hard dependencies

Treat a direct unresolved requirement blocker as affecting its component and downstream components reachable through directed `depends_on` edges. Preserve the root decision and dependency path in each explanation. Do not propagate across informational or `enables` relationships. Use the same propagated blocker set for readiness and question ranking.

## 2026-12-18 — Key registry blockers by canonical decision identity

Component blocker rules reference canonical requirement identities rather than display titles. This keeps graph behavior stable when developers edit human-readable titles. Free-text answer relevance checks remain conservative and decision-specific; they prevent known nonresponsive answers from resolving a decision without claiming general semantic validation.

## 2026-12-18 — Separate component review from readiness

Keep component approval state independent from derived readiness. A proposal becomes ready to develop only when it is approved, has applicable confirmed requirement support, and has no unresolved blocker. Capabilities inferred from requirements remain proposals in the graph and are not presented as confirmed client scope. Readiness percentages exclude unassessed and rejected nodes and expose their counts separately.

## 2026-12-18 — Validate Gemini architecture proposals before persistence

Keep the registered component catalog as the deterministic baseline, while allowing Gemini to suggest project-specific logical components. Accept a custom component only when it references canonical requirements and exact evidence in the analyzed source. Persist it as an AI-originated proposal awaiting developer review. Store dependency type and explanation as project relationships; only hard prerequisites participate in blocker propagation. Additive migration `c9a6b1704e21` stores proposal categories/evidence and permits typed optional, conditional, and integration edges. Use ELK.js for client-side layout of the persisted graph, with category icons from locally bundled Lucide assets.

## 2026-12-18 — Preserve current architecture support and review issues separately

Keep historical component requirement links, active support, and unresolved architecture review issues in distinct fields. Validate the full active hard-dependency graph on recalculation, persist missing or cyclic prerequisites for review, and propagate non-ready hard prerequisites downstream. Include every active component in the architecture readiness denominator so unassessed/rejected states cannot inflate the score. Store an immutable public question snapshot on each published share; later draft changes make that link stale without rewriting the published content.

## 2026-12-18 — Evaluate persisted outcomes with isolated baselines

Compare Gemini-only, deterministic registry-only, and hybrid processing as separate projects through the same API and persistence workflow. Gemini-only must disable registry augmentation and registry architecture; registry-only must make no provider call. Score persisted requirements, components, relationships, and final questions rather than intermediate model candidates. Save the complete validated Pydantic candidate for provider-free replay. Keep lexical coverage explicitly labeled as a proxy and pair it with human review; exact quotation presence does not establish semantic support. Use isolated test data for PostgreSQL integration and never direct destructive integration tests at the configured application database.

## 2026-12-18 — Keep broad requirements separate from finite decisions

Persist an explicit requirement-versus-decision kind. A broad product category (for example, “mobile app”) cannot resolve a narrower implementation decision (for example, supported phone platforms). For finite registry decisions, require a source-supported canonical value before resolving the decision; use reviewed aliases conservatively and preserve unknown, negated, conflicting, or ambiguous values for clarification. This is a bounded evidence rule, not semantic entailment.

## 2026-12-18 — Treat semantic capability extraction as a validated proposal

Allow Gemini to propose project-scoped capabilities, but only accept candidates linked to canonical requirements and verified source excerpts from the same project. Normalize known meanings to registry identities; keep novel candidates review-required and do not mutate the global registry. The deterministic registry can add domain-specific missing decisions even when model capability recall is incomplete, while cache identity includes registry versions so derived state can be recalculated safely.

## 2026-12-18 — Translation is a separate optional questionnaire adapter

Use English as the canonical processing language and IndicTrans2 as an optional local CPU translation provider for English, Hindi, Marathi, Bengali, Tamil, and Telugu. Keep translation out of canonical decision logic: structured options retain language-independent values, written answers retain their original text and language, and only a validated English translation is passed to the existing reconciliation path. A translation failure saves the source answer as pending. Use project-scoped persistent caching, local checkpoint paths, explicit model revisions, and no runtime downloads or Gemini fallback. The distilled checkpoints are gated, so real inference and hosting requirements must be benchmarked after authorized checkpoint access is provisioned.
