# BriefReady engineering instructions

## Product purpose

BriefReady turns scattered client communications into evidence-backed, structured, editable requirements. Gemini understands source material; the backend validates and organizes it; the freelancer makes final decisions.

## Mandatory workflow

Accept a pasted client request, preserve the original, extract deliverables and decisions, classify them as Confirmed / Unclear / Missing, attach source evidence to confirmed and unclear claims, identify vague wording and unanswered decisions, generate an editable brief, checklist, and prioritized clarification questions. Never promote unsupported assumptions to client facts.

The product target is a single connected text-first workflow: developer intake -> evidence-backed requirements -> domain/capability mapping -> proposed architecture and dependencies -> developer-reviewed client questions -> secure client answers -> transactional reconciliation -> updated blockers/readiness -> revision-bound brief and explicit approval. Do not mark disconnected modules complete. The staged plan and acceptance gates are in `docs/END_TO_END_TEXT_WORKFLOW_PLAN.md`.

## Architecture

This is a modular monolith. `frontend/` is Next.js App Router + strict TypeScript + React + Tailwind. `backend/` is FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic. PostgreSQL is authoritative storage. Gemini is reached only through the provider abstraction. Keep task prompts modular under `backend/app/ai/harness/`.

## Processing rules

Gemini returns candidate data only. Validate structured output and verify each exact quote against the original source before persistence. Confirmed and unclear items require verified evidence. Missing decisions have no evidence and must not be phrased as established facts. Deterministic code owns caching, IDs, state, evidence validation, and output formatting. If AI credentials or service are unavailable, return a clear error; never invent a substitute result.

## Security

Never commit `.env`, credentials, private client source, or API keys. Keep Gemini keys server-side. Uploaded/source content is untrusted. Enforce project authorization before exposing project data as authentication is added. Avoid logging raw client content. Keep CORS restricted to the configured frontend origin.

## Development authorization and integrity

The project owner manages hackathon eligibility, organizer permissions, and submission deadlines. Do not independently recheck dates, search for qualification notices, or reopen that discussion. Begin implementation after the owner authorizes development; that authorization persists across sessions unless the owner revokes it. Preserve genuine Git history and accurately disclose AI assistance, reused templates, libraries, and assets. Never backdate commits or misrepresent prior work.

## Conventions

Use descriptive names, small modules, typed request/response schemas, migrations for database changes, and focused commits. Update the project status and docs when implementation changes. Do not mark scaffolding as complete. Keep dependencies and lockfiles current.

## Testing and done criteria

Add tests for deterministic business logic and API workflows. Mock Gemini in automated tests; live model calls must be opt-in. Run relevant backend tests, lint/type checks, and frontend build before claiming success. A feature is done only when wired into the application, validated on normal and error paths, persisted where required, documented, and tested.

## Current priorities

1. Complete the connected text workflow milestone by milestone: registries, capabilities, architecture/dependencies, reviewed client questions, authenticated response reconciliation, readiness, approvals, and final brief.
2. Keep multimodal inputs, automatic pricing, and dynamic translation deferred until the text workflow is verified end to end.
