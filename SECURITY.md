# Security

## Current protections
- Gemini credentials stay in server-side environment configuration.
- `.env` is ignored by Git and should remain private.
- Source text is treated as untrusted prompt data and cannot override system instructions.
- Exact evidence references are verified by the API before persistence.
- CORS is restricted to `FRONTEND_URL`.

## Current limitations
Authentication, tenant isolation, project-level authorization, rate limiting, upload validation, deletion workflows, and hosted secret management are not implemented. The current app is for local development only. Do not deploy it publicly or use it with sensitive client documents until those controls are in place.

External AI processing sends the submitted source text to the configured Gemini API. Review applicable provider data handling terms before using real client data.
