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

## Hackathon integrity

Before application implementation, verify the current organizer-published round, build window, and team eligibility. While the official build window is closed, limit work to planning and documentation. Preserve the real Git history and disclose existing work, significant AI assistance, libraries, and assets. Never backdate commits or present Round 1 code as Round 2 work. The repository contains product commits made during Round 1 before the Round 2 build window; obtain one written organizer clarification on the baseline's permitted use before treating it as eligible submission work.

## Conventions

Use descriptive names, small modules, typed request/response schemas, migrations for database changes, and focused commits. Update the project status and docs when implementation changes. Do not mark scaffolding as complete. Keep dependencies and lockfiles current.

## Testing and done criteria

Add tests for deterministic business logic and API workflows. Mock Gemini in automated tests; live model calls must be opt-in. Run relevant backend tests, lint/type checks, and frontend build before claiming success. A feature is done only when wired into the application, validated on normal and error paths, persisted where required, documented, and tested.

## Current priorities

1. During the allowed planning period, define canonical contracts and verify the end-to-end milestone plan.
2. Once implementation is permitted, complete the connected text workflow milestone by milestone: registries, capabilities, architecture/dependencies, reviewed client questions, authenticated response reconciliation, readiness, approvals, and final brief.
3. Keep multimodal inputs, automatic pricing, and dynamic translation deferred until the text workflow is verified end to end.
