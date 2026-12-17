# Implementation status

Last updated: 2026-12-17

## Working
- Next.js App Router project shell and responsive BriefReady workspace UI.
- Project creation/listing and pasted request submission UI.
- FastAPI endpoints for project creation/listing, analysis, brief retrieval, and requirement edits.
- SQLAlchemy models for projects, sources, requirements, analysis runs, and cache entries.
- Gemini provider adapter with structured JSON output and versioned prompt files.
- Exact quote verification for requirements and deliverables; unsupported requirements become Missing and unsupported checklist items are omitted.
- Project-scoped cache key includes source hash, model, harness version, schema version, and operation.
- UI displays the preserved original request, clickable evidence excerpts, status counts, editable requirement title/status and brief, plus copyable questions/checklist/brief.
- Root `.env` is ignored and mode 600; `.env.example` contains placeholders.

## Not yet complete
- Alembic migration generation and database startup verification.
- Authentication, project authorization, persisted brief edits, source deletion, rate limiting, and production security controls.
- Authentication, project authorization, rate limiting, and API throttling.
- Multimedia input, dependency engine, client portal, versioning, localization, and deployment.
- Live Gemini verification awaits a valid key in `.env`.

## Known limitations
- Single-user local prototype. Do not expose to untrusted users or process sensitive client material in a hosted environment yet.
- Analysis currently calls Gemini for each uncached request. The cache is project-scoped and validated responses only.
- Candidate claims with unsupported quotations are treated as Missing rather than displayed as confirmed/unclear.
