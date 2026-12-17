# Implementation status

Last updated: 2026-12-17

## End-to-end workflow implementation

### Milestone A — Domain and capability registry slice
- Added versioned JSON definitions and Pydantic validation for generic, website, mobile application, e-commerce, SaaS, and internal-tool domains plus normalized capability aliases.
- Connected domain resolution and conditional capability rules to the real text-analysis workflow. Applicable unresolved template slots become persisted Missing requirements and client-readable questions; explicit exclusions do not activate dependent questions.
- Existing candidate extraction cache remains immutable. Registry-derived requirements, questions, and registry-version metadata are recomputed after cache lookup and saved in the analysis snapshot.
- Unsupported extracted objectives are omitted from the displayed objective and surfaced for review. Exact source-matched objectives retain quote evidence.
- Added monotonic project state revisions and append-only change events for project creation, source intake, requirement reconciliation and editing, and brief editing. Unchanged cache replays do not increment the revision.
- Added a non-destructive migration that preserves existing projects and records their current entities as a baseline revision.
- Added registry, alias, applicability, exclusion, generic-fallback, evidence, endpoint persistence, project revision, legacy-identity, and cache-stable-ID tests.
- Verified locally: Ruff passes; 29 SQLite backend tests pass, including API coverage; 30 PostgreSQL-configured tests pass including concurrency/rollback coverage; Alembic upgrade/check pass on the existing PostgreSQL database with project data; frontend lint and production build pass. No live Gemini evaluation was run.
- A separate first-class decision entity remains for the questionnaire reconciliation milestone.

### Milestone B — Persisted architecture and dependency slice
- Added a validated, versioned logical component registry. Components are proposed from evidence-backed capabilities or the resolved domain; the registry does not choose frameworks, payment providers, cloud hosting, or AI services by default.
- Persist normalized capability rows with their supporting requirement IDs, stable architecture component IDs, and typed, direction-aware project relationships.
- Resolve requirement-to-capability-to-component links, registered component dependencies, and blockers from applicable unresolved decisions. Recalculation preserves manually reviewed component labels and decisions.
- Added project architecture GET and component review PATCH APIs, with revision history for review changes.
- Connected the workspace to an interactive React Flow architecture view with source requirement links, proposed/approved/rejected states, blocker explanations, and developer review controls.
- Added API coverage for real graph output, unrelated auth/payment components remaining absent, platform-answer blocker removal, cache stability, and preservation of developer component approval.
- Added migration `dfd191a38780`; it is additive and refuses downgrade when graph records exist. Fresh and existing PostgreSQL schema checks pass.
- Verified locally: 28 SQLite tests pass; 28 PostgreSQL-configured tests pass including concurrency/rollback integration; Ruff, Alembic upgrade/check, frontend lint, and production build pass. No live Gemini evaluation was run.
- Remaining: build the reviewed adaptive client-questionnaire and secure answer loop.

### Milestone C — Persisted developer-reviewed question drafts
- Added a validated, versioned question template registry with plain-language prompts, internal intent, canonical answer values, helper text, and input types for common decisions.
- Generate and persist a short prioritized question batch from unresolved requirements. Priority increases for critical requirements and questions that block architecture components.
- Added stable question IDs, related requirement IDs, question draft revisions, and append-only project change events. Manual wording, priority, order, and removal survive cached reanalysis.
- Added API support to retrieve and edit question drafts. The workspace displays canonical choices and internal intent, and supports edit, reorder, remove, copy, and priority review.
- Reanalysis and requirement title edits preserve question-to-requirement links. Confirming a requirement closes its active linked question.
- No client publishing endpoint exists yet; public questionnaire access remains unavailable pending authentication and access controls.
- Verified locally: 30 SQLite backend tests pass; 31 PostgreSQL-configured tests pass including concurrency/rollback coverage; Ruff, Alembic upgrade/check, frontend lint, and production build pass. No live Gemini evaluation was run.
- Remaining: deterministic conditional follow-ups, authentication, secure client link and response reconciliation.

## Reliability and state integrity milestone
- Replaced destructive project-wide requirement replacement with stable transactional reconciliation.
- Manual edits survive later analyses; new verified evidence attaches to matched requirements.
- Contradictory inclusion/exclusion decisions create persistent conflict records and require review. Open conflicts remain until a person resolves them.
- Unsupported model quotations are rejected into analysis review items instead of becoming false Missing decisions.
- Added basic deterministic rules for negation, explicit exclusion, uncertainty, and contradictory clauses. These rules are limited and do not claim full semantic entailment.
- Added normalized source-linked evidence while preserving legacy evidence JSON compatibility.
- Separated immutable candidate cache entries, source-specific analysis snapshots, and user-authored brief drafts with revision numbers.
- Fixed draft retrieval in the API and removed frontend state resets that discarded saved edits.
- PostgreSQL project row locking serializes concurrent source deduplication and analysis reconciliation.
- Added SQLite regression coverage and opt-in PostgreSQL concurrency/rollback integration coverage, enabled in CI.
- Added migration `dd0ce2fad7b1`; the local PostgreSQL database upgraded and `alembic check` found no schema drift.
- Verified: Ruff passes; 14 SQLite tests and 1 PostgreSQL integration test pass locally; frontend lint and production build pass.
- A fresh PostgreSQL migration test with seeded legacy records confirmed requirements and evidence survive, brief text moves into `BriefDraft`, and cached draft text is removed.

## Working
- Next.js App Router workspace with responsive project creation, review, and source views.
- FastAPI REST API backed by PostgreSQL and an Alembic initial migration.
- Gemini provider adapter using the configured, account-discovered `gemini-3.8-flash` model, structured JSON output, versioned prompts, bounded retries, and request timeout.
- Live Gemini call verified with a synthetic client request. A provider 504 was retried; the successful response was saved in PostgreSQL. The first measured full analysis took about 209 seconds, so long-running analysis feedback and model latency remain active work.
- Original source text is preserved and displayed exactly as submitted.
- Confirmed/unclear requirements require exact verified quotations; unsupported candidates are omitted from canonical requirements and surfaced for review.
- Deliverables are included only when the model supplies a matching source quote.
- Immutable project-scoped extraction cache key includes project, source hash, model, harness version, schema version, and operation.
- Questions map to stable requirement IDs and remain linked after title edits.
- Users can edit requirement titles/status, save versioned brief drafts, and copy the brief, checklist, and questions.
- Automated tests cover verification, cache isolation/reuse, persistence, state-preserving reanalysis, evidence accumulation, unsupported claims, negation and provider failure preservation.
- Root `.env` is ignored by Git and mode 600. The actual key is local only.

## Not yet complete
- Authentication, project memberships, and project-level authorization.
- Rate limiting, API request deduplication, source deletion, and production security controls.
- PDF/image/audio/video ingestion, authenticated client portal, answer reconciliation, readiness scoring, formal scope approval, and localization.
- Deployment and full end-to-end browser automation.

## Known limitations
- This remains a local single-user MVP. Do not expose it to untrusted users or use sensitive client data until authentication and authorization exist.
- Live Gemini generation can be slow or return transient 5xx/504 errors; retries are bounded and failed analyses are not cached.
- Identity matching is deterministic and conservative; substantially different synonymous requirement titles may need manual reconciliation.
- Source semantic validation is rule-based and limited. Human review remains necessary for nuanced language.
- The configured default and advanced model are editable through environment settings; model availability can vary by account and provider.
