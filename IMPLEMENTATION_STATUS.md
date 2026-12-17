# Implementation status

Last updated: 2026-12-17

## Working
- Next.js App Router workspace with responsive project creation, review, and source views.
- FastAPI REST API backed by PostgreSQL and an Alembic initial migration.
- Gemini provider adapter using the configured, account-discovered `gemini-3.8-flash` model, structured JSON output, versioned prompts, bounded retries, and request timeout.
- Live Gemini call verified with a synthetic client request. A provider 504 was retried; the successful response was saved in PostgreSQL. The first measured full analysis took about 209 seconds, so long-running analysis feedback and model latency remain active work.
- Original source text is preserved and displayed exactly as submitted.
- Confirmed/unclear requirements require exact verified quotations; unsupported candidates are demoted to Missing.
- Deliverables are included only when the model supplies a matching source quote.
- Project-scoped cache key includes project, source hash, model, harness version, schema version, and operation.
- Questions map to stable requirement IDs and remain linked after title edits.
- Users can edit requirement titles/status, save brief edits, and copy the brief, checklist, and questions.
- Automated tests cover verification, cache isolation/reuse, persistence, and missing-key behavior.
- Root `.env` is ignored by Git and mode 600. The actual key is local only.

## Not yet complete
- Authentication, project memberships, and project-level authorization.
- Rate limiting, API request deduplication, source deletion, and production security controls.
- PDF/image/audio/video ingestion, graph and blocker intelligence, client portal, versioning, and localization.
- Deployment and full end-to-end browser automation.

## Known limitations
- This remains a local single-user MVP. Do not expose it to untrusted users or use sensitive client data until authentication and authorization exist.
- Live Gemini generation can be slow or return transient 5xx/504 errors; retries are bounded and failed analyses are not cached.
- The configured default and advanced model are editable through environment settings; model availability can vary by account and provider.
