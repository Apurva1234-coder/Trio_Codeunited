# Architecture decisions

## 2026-12-17 — Modular monolith for the MVP

Use a Next.js frontend and FastAPI backend in one repository. The mandatory workflow needs a real API boundary and persistent backend, but separate services would add deployment and coordination work without current value.

## 2026-12-17 — Gemini returns candidates, backend owns truth

Gemini structured output is untrusted candidate data. The backend validates quotes against preserved source text and stores canonical requirement status only after verification. This directly reduces unsupported confirmed claims.

## 2026-12-17 — PostgreSQL first, Redis optional

Use PostgreSQL for authoritative records and validated cache entries. The core cache does not depend on Redis.

## 2026-12-17 — Local MVP is explicitly single-user

Authentication and project authorization are not yet implemented. The initial app is limited to a local developer workspace and must not be exposed as a shared service until authorization is added.
