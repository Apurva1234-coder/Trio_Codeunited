# Architecture

## Current system

```text
Next.js workspace
  -> FastAPI REST API
      -> immutable project-scoped candidate cache
      -> Gemini structured candidate analysis
      -> exact quotation and basic source-semantics verification
          -> validated versioned domain and capability registries
          -> semantically proposed capability candidates with source-backed validation
          -> finite decision values kept separate from broad product categories
          -> canonical domain aliases and conditional missing-decision slots
          -> bounded three-valued capability expansion with stable derived decisions
          -> client-language clarification templates
      -> transactional canonical reconciliation under project row lock
          -> requirements with stable identities and manual field ownership
          -> normalized source evidence and conflict records
          -> monotonic project revisions and append-only change events
          -> source-specific analysis snapshots
          -> independent versioned brief drafts
          -> evidence-backed canonical capability records
          -> logical component proposals and typed project relationships
          -> deterministic unresolved-decision blockers
          -> versioned developer-reviewed question draft
          -> hashed, expiring questionnaire shares
          -> provenance-bearing client responses and deterministic reconciliation
          -> recalculated graph, blockers, and explainable readiness
          -> revision-bound client approval links and approval history
          -> interactive architecture graph API and React Flow view
          -> authenticated project ownership and membership checks
          -> PostgreSQL
```

The API supports authenticated project creation/listing, text analysis, brief retrieval and editing, requirement updates, source inspection, architecture review, readiness, questionnaire publishing, public client answers, and revision-bound scope approvals. The backend owns authoritative project state; Gemini output never directly replaces canonical requirements. Public client endpoints expose only token-scoped questions or an explicitly assembled client review, never internal question intent or unrelated source content.

## Data ownership

- `Project`: project identity and timestamps.
- `ProjectChange`: append-only revision event with origin, operation, affected IDs, and summary. Legacy projects receive a baseline event during migration.
- `Source`: preserved original text plus SHA-256 fingerprint.
- `Requirement`: canonical status, applicability, canonical structured answer, stable identity, manual field ownership, scope disposition, derivation rationale/parents, review state and legacy-compatible evidence JSON.
- `ProjectGoal`: stable project-scoped business/user goal identity, verified source evidence, uncertainty, provenance, review state, and manual-field ownership. Requirements may link to a validated goal through a nullable foreign key; goal records are reconciled and accumulated rather than regenerated on each analysis.
- `ProjectWorkflow`: stable project-scoped actor/goal workflow with user-visible steps, optional trigger/preconditions/outcomes/alternatives/failure scenarios, explicit goal and requirement links, verified source evidence, and review state. AI-interpreted workflows remain marked for developer review and are reconciled without destructive replacement.
- `RequirementEvidence`: normalized requirement/source provenance with verified quote spans.
- `RequirementConflict`: conflicting inclusion/exclusion decisions retained for human review.
- `ProjectCapability`: normalized abilities with stable IDs and supporting requirement IDs.
- `ArchitectureComponent`: registry-resolved or Gemini-proposed logical component with a stable ID, category, evidence, provenance, and independent developer review state. Gemini proposals are accepted only when linked to canonical project requirements and exact source evidence; proposals remain unapproved until developer review.
- `ProjectRelationship`: project-scoped typed, directional relationship between requirement, capability, and component IDs, with explicit blocker semantics.

## Hybrid architecture proposals

Registered components continue to resolve deterministically from current project domains and capabilities. The initial Gemini analysis may additionally propose a small set of custom logical components. The backend rejects proposals without validated requirement references or exact source quotations, omits invalid dependency edges, flags unresolved links and hard-dependency cycles for review, and persists accepted components with `provenance=ai` and `status=proposed`. Relationship types distinguish hard dependencies, optional dependencies, conditional relationships, and integrations. Only hard dependency paths propagate blockers. Recalculation retains reviewed relationship choices and evidence, deactivates custom components whose supporting requirements are no longer in scope, and requires renewed review if an approved proposal later becomes active again.

Component readiness is derived independently from proposal approval. A component can be blocked by unresolved prerequisite decisions, awaiting clarification, awaiting developer review, ready to develop, rejected, or unassessed. Unknown support does not count as ready. The graph API links blocker traces to active clarification question text.

### Semantic capabilities and specific decisions

The analysis schema distinguishes requirements from decisions and includes project-scoped semantic capability candidates. Gemini proposals are candidates only: the backend checks that their source references belong to the analyzed project, quotations occur in preserved source text, and they link to reconciled requirements. Known registry matches reuse a canonical capability identity; validated unfamiliar candidates remain project scoped and review required. They do not mutate the shared registry.

Requirements have an explicit `kind` (`requirement` or `decision`). A broad product category does not resolve a narrower finite choice: identifying a mobile application does not choose Android or iOS. For registry decisions with finite canonical values, the backend maps reviewed source aliases to those values, checks local negation and uncertainty, and treats unsupported model values as unresolved. These evidence checks are conservative text rules, not general semantic entailment; ambiguous language still needs human review.

The extraction cache includes model, harness, schema, and registry versions. Registry-derived decisions and architecture are reconciled after cache retrieval so a registry change can update derived state without treating old cached candidates as authoritative project state.

### Deep discovery coverage and targeted investigation

Capability definitions may declare analysis dimensions and map dimensions to canonical decisions. `assess_project_coverage` derives coverage from persisted decisions and linked workflow detail; it does not use title/category keyword matches to claim analytical coverage. Stable gap records are read models with rationale and recommended ownership/action, not new requirements or facts. Explicitly excluded and conditional decisions do not become active client questions. Gap ownership follows mapped canonical decision owners; unmapped analysis areas default to developer review. Inactive and rejected capabilities are excluded from current-scope gaps; unreviewed proposals require developer review.

The client question generator accepts only unresolved decisions owned by the client or jointly by client and developer. Developer-owned and external-stakeholder decisions remain visible to internal review but are filtered from the public questionnaire, including when stale draft questions still reference them.

Initial semantic extraction can trigger one bounded supplemental Gemini operation when the backend identifies at least two high-impact missing decisions from an active registered capability or a project-scoped semantic capability. An unfamiliar capability qualifies only when it links to a source-supported requirement, and excluded scope is skipped. The prompt contains the original source as untrusted data, the validated candidate, minimized project context, and specific backend gaps. The supplemental response is candidate data only: merging adds novel identities and does not rewrite first-pass records. Provider failures and project revision races preserve the first pass and mark discovery incomplete. Deterministic expansion, evidence validation, and reconciliation remain authoritative.

Workflow records now preserve required information, business rules, state transitions, recovery paths, and acceptance criteria in addition to the main journey. These details are reviewable and manually owned fields survive reanalysis. Coverage and gap reads are computed from canonical state and included in the brief API; the workspace treats gaps as review prompts rather than automatically required features. The additive migration is `7a3c9f1d2b60`.

Unfamiliar capability proposals also retain their unresolved decision proposals in project-scoped state. A developer review changes the proposal to approved or rejected; only an approved active capability can materialize those proposals as stable, joint missing decisions. Reconciliation is idempotent, deactivates decisions removed by later analysis, keeps historical rows when a capability becomes inactive, and prevents rejected proposals from reactivating or retaining active graph edges. It runs after analysis, capability review, client answer processing, requirement edits, and workflow edits. The architecture inspector exposes proposal evidence and review actions, and the question generator uses proposal question wording directly. The additive migration is `8b6d2f4c1a90`.

For team products, the reviewed registry can derive separate recurring-billing and storage-entitlement decisions from monthly paid storage language. A payment integration is not inferred solely from recurring billing; a specific online payment choice is needed before the payment integration component is proposed.

The frontend uses ELK layered layout to display the persisted model through Architecture, Dependencies, Blockers, and Traceability views. Category icons are bundled from Lucide; unknown categories use a local fallback. The graph does not select implementation technologies. Custom proposals with dependencies on registered components that are inactive in the current project still require a clearer review path; this remains tracked work.

## Multilingual questionnaire translation

The questionnaire and canonical project state remain English-centric. A replaceable translation adapter translates client-facing question snapshots and written client responses. Language-independent question IDs and option values remain unchanged, so structured selections do not pass through translation. Original written answers are preserved with a language code and optional English translation; translation failure leaves the response saved as pending and does not resolve decisions. Developer corrections are separately attributed and return affected requirements to review.

Dynamic translations use a project-scoped PostgreSQL cache keyed by source text, language direction, model/checkpoint version, preprocessing version, and terminology configuration. Cache records retain hit counts and inference latency. The optional IndicTrans2 adapter loads local checkpoint paths lazily, uses CPU inference, and has no runtime download or Gemini fallback. Partial failures leave only affected question text in English. The service is disabled by default until gated model files and the optional CPU runtime are provisioned. See [IndicTrans2 setup and benchmark notes](docs/translation/INDICTRANS2.md).
- `QuestionnaireDraft` and `ClarificationQuestion`: stable question IDs, canonical answer options, requirement links, review edits, ordering, and a project revision reference.
- `User`, `AuthSession`, and `ProjectMembership`: Argon2-backed accounts, hashed opaque bearer-session tokens, expiry/revocation, and server-checked project roles.
- `QuestionnaireShare`, `QuestionnaireResponse`, and `QuestionnaireAnswer`: revocable token hashes, immutable questionnaire snapshots, idempotency keys, submitted canonical values, and new source evidence.
- `ProjectApprovalLink` and `ProjectApproval`: one-version public review links and explicit client decisions. Approval is stale when scope or the saved brief revision changes.
- `Project.scope_revision`: increments for material scope and brief changes independently of general audit revisions.
- `AnalysisRun`: source-specific response snapshot and model/harness/schema/token/latency metadata.
- `AnalysisCache`: immutable validated candidate extraction keyed by project, source hash, model and harness/schema versions.
- `BriefDraft`: separately revisioned user-authored brief text; it is never written into an AI cache.

Each analysis preserves existing requirement rows. Matching prefers exact normalized identity. Conservative fuzzy matching is only used when one candidate is clearly stronger; ambiguous matches are reported for review. User-edited fields are not overwritten. New evidence is associated with its source. Failed reconciliation rolls back the analysis snapshot, candidate cache insert, requirement changes, and evidence together. Source intake commits separately, so a source remains available for retry.

Project revisions advance for accepted source, requirement, and brief edits. Replaying an unchanged extraction cache does not create a project revision. Analysis snapshots carry the project revision they observed; the current brief API reports the current project revision separately.

Question snapshots carry stable requirement IDs and identity keys, so title edits do not break their links. `GET brief` combines the latest analysis snapshot with current canonical requirements and the saved draft.

The domain registry currently supports generic software, websites, mobile applications, e-commerce, SaaS, and internal tools. Analysis can include secondary domain candidates with exact source quotes; the backend activates a secondary domain only when the quote also contains a reviewed alias for it. Applicable slot keys are deduplicated with the primary domain's wording taking precedence, and the combined domain set drives architecture resolution. The capability registry is version 2.2 and carries typed three-valued activation conditions and generated decision slots. Conditional modules cover account recovery, cross-device recovery/synchronization, online payment follow-ups, manual image-editing decisions, and explicit image generation. Manual editing questions activate only after the client selects manual editing; generated-image questions require evidence for generation from a written description. These cases resolve to distinct logical architecture proposals. A bounded deterministic expansion persists stable derived requirement IDs, marks unresolved prerequisites Conditional, changes inactive history to Not applicable without deleting it, and records the activation rationale. Only applicable unresolved decisions become questions or enter the readiness denominator. The expansion runs after initial reconciliation and after client answers, before architecture and questionnaire recalculation. Evidence-backed and rule-derived capabilities can resolve logical components; the registry does not select implementation technologies. Registry dependency cycles and dangling project graph references are rejected.

Capability expansion is deliberately not a general semantic engine yet. It does not infer arbitrary capabilities or claim completeness. Reviewed modules combine evidence-backed capability signals with deterministic expansion, canonical question templates, and registered logical components. Requirement-to-domain slot matching uses titles and categories rather than arbitrary descriptions, so incidental words do not relabel requirements. Conditional and not-applicable parents cannot activate children from stale canonical values. Shared slots combine active supporters without depending on registry order; historical and current capability provenance are stored separately. Gemini remains a candidate source for unfamiliar semantics; it does not activate a capability by itself. The appointment-booking module is the first end-to-end example of discovering follow-up decisions and updating architecture from a capability outside the original domain slots.

Hard component dependencies propagate blockers downstream along directed `depends_on` paths. Each blocker identifies its original missing decision, affected component, and dependency path; visited-node tracking bounds traversal if persisted graph data contains a cycle. Registry blockers refer to stable requirement identities, so editing a display title does not sever the relationship. Question ranking uses the propagated blocker set for initial analysis and follow-up batches. Follow-up generation builds the larger ranked candidate queue before excluding questions already covered by the current batch.

Graph capability nodes are proposals derived from linked requirements; they are never labeled as confirmed client requirements. Component developer review (`proposed`, `approved`, `rejected`) is separate from derived readiness (`unassessed`, `awaiting_clarification`, `blocked`, `awaiting_developer_review`, `ready_to_develop`, or `rejected`). A component is ready to develop only when it has applicable confirmed support, no unresolved blocker, and developer approval. Architecture readiness divides ready components by assessable components; unassessed and rejected components are reported separately and do not inflate the score. If no component is assessable, the score is unassessed.

For known free-text decision types such as payment method, a conservative relevance check keeps nonresponsive answers unresolved (for example, “make it easy for everyone” does not answer how customers pay). This is a safeguard rather than semantic entailment; other written answers can still require human review.

Goal extraction is part of the versioned structured Gemini operation. Candidate goals require source quotations that verify against stored project source text; validated goals receive stable identities and are linked from requirements where requested by the candidate. These links improve rationale and brief traceability, but exact quotation validation does not prove the semantic entailment of a goal. Invalid or uncertain goal candidates remain review items. The current slice does not yet provide a separate goal editor or goal conflict-resolution UI.

An unknown requirement `parent_goal_key` is treated as an unverified relation, not a reason to discard the entire analysis candidate. The independently evidence-verified requirement remains eligible for reconciliation; its goal link is omitted and a review item records the problem.

Workflow extraction uses the same candidate-validation boundary. A candidate must quote preserved source text; requirement titles and goal keys are resolved to canonical requirement and goal IDs. Unsupported links are omitted and reported for review. Stable workflow identity uses normalized actor and goal; source evidence accumulates across analyses. AI-interpreted steps are explicitly marked for developer review because quotation validation confirms provenance but not that every step is entailed. Developers can edit workflow steps and failure scenarios, then explicitly approve, exclude, or return a workflow to review. Accepted workflow failure scenarios create stable missing decisions and targeted question candidates; excluded scenarios remain historical but not applicable. Workflow edits advance the material scope revision and stale prior approvals. Broader workflow decomposition and a separate workflow-coverage readiness measure remain future work.

## Trust boundaries and limitations

Client source text is untrusted data and is wrapped separately from system instructions. The browser never receives Gemini credentials. Unsupported quotations are reported for review, not converted into genuine missing decisions. Basic negation, exclusion, uncertainty, and contradiction rules catch simple cases only; they do not establish full semantic entailment.

Authentication and project-level authorization are implemented for project APIs. Public links are high-entropy opaque tokens stored as hashes, expire, can be revoked, and are invalidated when their questionnaire/scope snapshot becomes stale. Login and public translation requests have bounded process-local rate limits; a distributed gateway limit and deployment hardening remain open before public hosting.

## Planned boundaries

Add modality-specific preprocessing behind source adapters; deterministic graph, readiness, ontology and questionnaire engines remain separate from the Gemini provider. Keep PostgreSQL as the source of truth; Redis remains optional. The text-based feedback and approval loop has Playwright coverage for workspace rendering and client response/approval; broader cross-browser and live-provider evaluation remains open.

See [END_TO_END_TEXT_WORKFLOW_PLAN.md](docs/END_TO_END_TEXT_WORKFLOW_PLAN.md) for the staged text-first integration plan, canonical state contracts, verification gates, and acceptance journey.
## Active and historical architecture support

`ArchitectureComponent.requirement_ids` retains historical provenance. `active_requirement_ids` identifies current included, applicable requirement support and is the only requirement association used to assess component certainty. Per-component `review_issues` persist unresolved prerequisite decisions, unavailable hard dependencies, and invalid hard-dependency cycles. A developer can explicitly acknowledge an issue as non-blocking; ordinary approve/reject actions do not implicitly clear it. Recalculation validates the complete active hard-dependency graph and removes cycle edges while preserving a review issue.

Architecture readiness uses all active components as its denominator. Unassessed, awaiting clarification, awaiting developer review, blocked, and rejected states therefore cannot disappear from the percentage. Workflow review coverage is a separate readiness metric. Questionnaire share records snapshot the published question text, options, helper text, and requirement links; draft edits produce a newer revision and make the old link stale rather than changing its content.

## Contextual discovery clarification update (2026-12-20)

The existing initial semantic operation and single supplemental investigation now assess contextual breadth as well as capability depth. Unfamiliar capabilities receive limited business-rule/acceptance investigation; a source-backed extraction with no actionable uncertainty can trigger a context check. A missing evidence payload can trigger source re-examination. These are review opportunities, not automatic feature activation. Existing unresolved records are not treated as complete merely because their title exists. Supplemental consolidation failure preserves the initial candidate.

Question drafting retains contextual written wording, canonical finite-choice templates and manual review. Recalculation replaces the selected batch; it does not append prior questions to an already complete selection. The existing capability predicate engine supplies design follow-ups for existing materials versus new identity scope. Uncertain and inactive branches stay outside the client questionnaire. Evidence verification and authoritative state reconciliation remain unchanged boundaries. No additional persistence entity, API endpoint or service was introduced.

Harness version `0.13.1` is the single version source for both prompt composition and extraction cache keys. The provider schema requires core output arrays and bounds local goal-reference strings. See [output-level evaluation](docs/evaluation/CONTEXTUAL_DISCOVERY_REVIEW.md) for observed gains, sparse provider responses and remaining duplication/ownership issues.
