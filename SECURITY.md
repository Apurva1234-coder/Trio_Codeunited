# Security

## Current protections
- Gemini credentials stay in server-side environment configuration.
- `.env` is ignored by Git and should remain private.
- Source text is treated as untrusted prompt data and cannot override system instructions.
- Exact evidence references are verified by the API before persistence.
- CORS is restricted to `FRONTEND_URL`.
- Passwords are hashed with Argon2; opaque random bearer tokens are stored only as SHA-256 hashes, expire, and can be revoked.
- Project APIs check authenticated membership and editor/owner privileges server-side.
- `LOCAL_AUTH_BYPASS` is disabled by default. When explicitly enabled in development it skips authentication for a single-user local workspace; bind both servers to loopback and never enable it for a shared or production deployment.
- Questionnaire and scope-review links use unguessable tokens, store only token hashes, have expiry/revocation, and bind to a project/questionnaire or scope revision.
- Public client APIs return only question text/options or a bounded scope review. They do not return internal question intent, unrelated project files, or raw source documents.
- Client response writes are transactional and idempotent; stale questionnaire/approval links are rejected.

## Current limitations
Login throttling is in-process and does not coordinate across multiple backend instances. Public endpoints do not yet have distributed rate limits. There has not been an independent security review, CSRF/session architecture review, deployment hardening, or source deletion workflow. Keep the current deployment local/private and avoid sensitive production data until those controls are addressed.

External AI processing sends the submitted source text to the configured Gemini API. Review applicable provider data handling terms before using real client data.
