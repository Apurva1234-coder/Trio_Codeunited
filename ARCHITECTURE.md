# Architecture

## Current system

```text
Next.js workspace
  -> FastAPI REST API
      -> Gemini provider (structured candidate analysis)
      -> evidence verifier (exact source span checks)
      -> SQLAlchemy repositories/models
          -> PostgreSQL
      -> project-scoped validated analysis cache
```

The API currently exposes project creation/listing, initial text analysis, brief retrieval, and requirement updates. Gemini is used only for semantic extraction and question suggestions. The backend verifies quotations, normalizes categories/statuses, persists canonical records, and constructs the brief response.

## Data ownership

- `Project`: project identity and timestamps.
- `Source`: preserved original text plus SHA-256 fingerprint.
- `Requirement`: canonical status, classification, evidence, and origin.
- `AnalysisRun`: model/harness/schema versions and token/latency metadata.
- `AnalysisCache`: project-scoped validated response cache.

## Trust boundaries

Client source text is untrusted data and is wrapped separately from system instructions. The browser never receives Gemini credentials. The backend currently runs as a local single-user workspace; authentication and project-level authorization remain required before shared or hosted use.

## Planned boundaries

Add modality-specific preprocessing behind source adapters; deterministic graph, readiness, questionnaire, and reconciliation engines remain separate from the Gemini provider. Keep PostgreSQL as the source of truth; Redis remains optional.
