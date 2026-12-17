# Architecture decisions

## 2026-12-17 — Modular monolith for the MVP

Use a Next.js frontend and FastAPI backend in one repository. The mandatory workflow needs a real API boundary and persistent backend, but separate services would add deployment and coordination work without current value.

## 2026-12-17 — Gemini returns candidates, backend owns truth

Gemini structured output is untrusted candidate data. The backend validates quotes against preserved source text and stores canonical requirement status only after verification. This directly reduces unsupported confirmed claims.

## 2026-12-17 — PostgreSQL first, Redis optional

Use PostgreSQL for authoritative records and validated cache entries. The core cache does not depend on Redis.

## 2026-12-17 — Local MVP is explicitly single-user

Authentication and project authorization are not yet implemented. The initial app is limited to a local developer workspace and must not be exposed as a shared service until authorization is added.

## 2026-12-17 — Canonical requirements are reconciled, not regenerated

Keep requirement rows stable across new client communications. Prefer exact normalized identity and use conservative fuzzy matching only when there is one clear match; uncertain matches require human review. Protect user-edited fields and accumulate source-linked evidence. Destructive full replacement would lose approvals, IDs, and provenance.

## 2026-12-17 — AI cache, project state, and brief draft are separate

Cache only validated candidate extraction envelopes. Store each analysis presentation snapshot separately and store user-edited brief text as an independent revisioned draft. This prevents cache reuse from reverting edits or mixing old generated artifacts with current project requirements.

## 2026-12-17 — Unsupported claims are review items

An unsupported AI quotation indicates an analysis problem, not a client omission. Reject the candidate from canonical requirements and report it for review rather than labeling it Missing. Basic rule-based negation and contradiction checks can flag simple cases; nuanced semantics remain for human review.
