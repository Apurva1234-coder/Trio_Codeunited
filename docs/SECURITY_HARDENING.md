# Security hardening and deployment

## Existing protections

BriefReady already checked project membership and write roles on protected routes, hashed session and sharing tokens, checked questionnaire expiry/revocation and revisions, validated upload formats and limits, used private Blob access, validated structured AI output and checked evidence against source text. These mechanisms remain in place.

## Changes and findings

- Device identifiers were unsuitable as recovery credentials. Guest recovery now requires an authenticated session. The browser exchanges a valid legacy bearer token for an HttpOnly, SameSite=Strict cookie and removes the old browser storage entry. Production cookies are Secure. Cookie-authenticated mutations check the allowed Origin. Guests do not need to register.
- Instance-local throttling could not coordinate serverless instances. Database-backed atomic counters now cover authentication, analysis, uploads, public questionnaires and translation. Shared leases prevent overlapping project analysis and limit concurrent upload processing. Uploads also have a daily per-user byte allowance. Limit responses include Retry-After.
- The existing private upload path now restricts signed size to the authorized size, checks PDF signatures and media limits, and prevents reuse of completed upload identities. A maintenance script identifies expired security records and abandoned Blob or failed local uploads.
- System instructions explicitly treat source text and media as untrusted. Structured validation and source evidence checks remain authoritative. A compact consent notice is required for AI processing and its version is recorded server-side.
- Production rejects the local authentication bypass and requires an HTTPS frontend and a strong hash key. CI scans tracked files and Git history for common credential formats without printing values.

## Deployment

Back up PostgreSQL and apply the migration before deploying the updated API and frontend together. From `backend`, run `uv run alembic upgrade head`. Revision `d91a40f7c623` adds `security_counters`, `processing_leases` and `processing_consents`.

Set the following on the backend, using your secret manager for credentials.

- `APP_ENV=production`, `LOCAL_AUTH_BYPASS=false`, `GUEST_SESSIONS_ENABLED=true`.
- `SECURITY_HASH_KEY` to a randomly generated secret of at least 32 characters, stable across instances. Rotating it resets the effective counter and lease namespace.
- `FRONTEND_URL` to the exact HTTPS frontend origin and `DATABASE_URL` to the Neon PostgreSQL connection URL.
- Keep `GEMINI_API_KEY`, translation credentials and Blob credentials server-side. For private Vercel Blob deployments configure `BLOB_STORE_ID` and the Blob SDK credentials required by your existing deployment.
- Optionally tune `SECURITY_RATE_LIMITS` as a JSON object containing all keys from `app/config.py`, `SECURITY_RATE_WINDOW_SECONDS`, `SECURITY_UPLOAD_DAILY_BYTES` and `SECURITY_UPLOAD_CONCURRENCY`.

Set `BRIEFREADY_BACKEND_URL` on the Next.js server to the API origin. The same-origin gateway forwards session cookies and consent headers. Do not put credentials in `NEXT_PUBLIC_*` variables. Configure trusted ingress and edge rate limiting for the deployment's actual client IP topology. Outside Vercel, the API uses the socket peer rather than trusting arbitrary forwarded headers.

Run `uv run python -m scripts.cleanup_security` from `backend` to preview cleanup. Review the output before running with `--apply`, and schedule it according to your retention policy. Retain consent records only as long as required by your policy.

## Limitations

An expired or missing legacy token cannot safely recover a device-only workspace. An administrator must verify ownership before any manual recovery. The scanner is pattern-based and does not replace credential rotation or a comprehensive audit. A local ignored `.env` contained a Google API key; a key was also shared in the conversation. Rotate it with the provider and update server configuration. No credentials were rotated or Git history rewritten.

No malware scanning service or isolated media sandbox is installed. Format, size and processing limits reduce exposure but do not guarantee protection against malicious parsers or decompression attacks. Background jobs and leases depend on platform execution limits; review production worker timeouts and ingress limits. Prompt instructions and evidence checks reduce injection risk but cannot guarantee model accuracy. Public share links are bearer credentials and must be kept private. Configure infrastructure logs to redact them.

## Manual checklist

1. In two independent browser profiles, create guest projects and verify neither can access the other's project, source or file URLs. Refresh and verify the same guest retains access. Test logout and expired sessions.
2. With a valid legacy browser session, verify migration preserves its projects. A device ID alone must not recover them.
3. Share a questionnaire, submit valid responses with consent, and verify expired, revoked and outdated links cannot submit. Check the translated flow and reference images.
4. Try analysis without consent, then with consent. Verify a repeated simultaneous analysis is rejected with a retry message. Check rate limits and Retry-After using a controlled staging configuration.
5. Try an oversized file, mismatched extension and corrupt PDF. Verify valid supported media still works and private originals require authorization.
6. Include instruction-like text in a source document. Verify unsupported requirements do not become confirmed without matching evidence and review the resulting brief.
7. Check consent records and notice versions in the database, verify no secrets appear in browser bundles or logs, and review the cleanup dry run.

The requirement, conflict, readiness, BFS and adaptive question algorithms were retained. These controls surround existing processing; production behavior still requires the manual checks above.
