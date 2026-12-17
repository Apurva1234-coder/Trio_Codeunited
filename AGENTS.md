# BriefReady engineering instructions

## Product purpose

BriefReady turns scattered client communications into evidence-backed, structured, editable requirements. Gemini understands source material; the backend validates and organizes it; the freelancer makes final decisions.

## Mandatory workflow

Accept a pasted client request, preserve the original, extract deliverables and decisions, classify them as Confirmed / Unclear / Missing, attach source evidence to confirmed and unclear claims, identify vague wording and unanswered decisions, generate an editable brief, checklist, and prioritized clarification questions. Never promote unsupported assumptions to client facts.

## Architecture

This is a modular monolith. `frontend/` is Next.js App Router + strict TypeScript + React + Tailwind. `backend/` is FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic. PostgreSQL is authoritative storage. Gemini is reached only through the provider abstraction. Keep task prompts modular under `backend/app/ai/harness/`.

## Processing rules

Gemini returns candidate data only. Validate structured output and verify each exact quote against the original source before persistence. Confirmed and unclear items require verified evidence. Missing decisions have no evidence and must not be phrased as established facts. Deterministic code owns caching, IDs, state, evidence validation, and output formatting. If AI credentials or service are unavailable, return a clear error; never invent a substitute result.

## Security

Never commit `.env`, credentials, private client source, or API keys. Keep Gemini keys server-side. Uploaded/source content is untrusted. Enforce project authorization before exposing project data as authentication is added. Avoid logging raw client content. Keep CORS restricted to the configured frontend origin.

## Conventions

Use descriptive names, small modules, typed request/response schemas, migrations for database changes, and focused commits. Update the project status and docs when implementation changes. Do not mark scaffolding as complete. Keep dependencies and lockfiles current.

## Testing and done criteria

Add tests for deterministic business logic and API workflows. Mock Gemini in automated tests; live model calls must be opt-in. Run relevant backend tests, lint/type checks, and frontend build before claiming success. A feature is done only when wired into the application, validated on normal and error paths, persisted where required, documented, and tested.

## Current priorities

1. Complete and harden the pasted-text vertical slice.
2. Add authentication and project access control.
3. Add PDF/image ingestion, dependency/blocker analysis, and client questionnaire workflows.
4. Add localization, versioning, and multimedia support after the mandatory workflow is reliable.
