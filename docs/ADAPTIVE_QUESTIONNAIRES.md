# Adaptive client questionnaires

## Existing analysis baseline

The active initial analysis route is `POST /api/v1/projects/{id}/analyses` in
`backend/app/main.py`. It verifies source evidence, expands capability decisions,
resolves architecture, and calls `build_questions` with a limit of 128 before
selecting a client batch of 20 project questions. Budget and timeline can be
included outside that batch. Developer-reviewed questions are retained. The
initial question count is data dependent.

The original public questionnaire endpoints remain available. The client page
uses the additive adaptive endpoints. Opening a session returns the shared
question snapshot in its original order. Incremental answers are stored in
`adaptive_questionnaire_sessions` and do not update canonical requirements.

## Session behavior

The token remains the bearer credential. Project and questionnaire revisions,
expiry and revocation are checked on each request. Saves include the session
revision and a unique mutation ID. Reusing an ID with different content is
rejected. A stale session requires a reload or a newly shared link if the
project changed. Answer history is retained separately from the active projection.

The projection evaluates the existing capability conditions and bounded
complexity exploration against an in-memory overlay of canonical option values.
Newly activated client or joint decisions use existing templates. Additional
payment branches live in `rules.json`. Unknown and written answers do not
activate branches automatically. Verified source evidence can suppress
already-specified payment details. Only reachable answers are materialized at
submission. The session limit is 128 visible questions or the original snapshot
size if larger, with bounded traversal and a review notice when a limit is hit.

The final endpoint stages derived decisions and question records in the
submission transaction, calls the existing answer application service, then
uses existing capability expansion, architecture resolution and question
selection. The existing readiness endpoints calculate scores from persisted
state. Written-answer interpretation and translation may run at final
submission as in the legacy flow. Incremental rule evaluation makes no Gemini
calls. Translation uses the existing translation provider and cache.

The legacy final submission path does not regenerate all workflows. Adaptive
submission preserves that behavior. Ambiguous free text and unsupported
conditional values may require developer review. Adaptive rules do not infer
arbitrary free-text meaning.

## Manual verification

1. Apply the additive migration in a backed-up development database using the
   project's normal Alembic procedure. Restart the API and frontend.
2. Analyze a request with several unresolved decisions. Compare the initial
   question list and ordering with the existing developer questionnaire.
3. Create a client link. Select online payment, then UPI and gateway integration
   where those decisions are applicable. Check the follow-up questions.
4. Change the payment answer to delivery or collection. Check that online
   follow-ups disappear and are absent from the final response.
5. Repeat with an already specified UPI/Razorpay request and with account,
   delivery and booking decisions. Check for duplicate targets and unnecessary
   questions.
6. Reload the client link to resume. Switch languages and check that option IDs
   and question identities remain stable.
7. Open the link in two tabs and edit in one. Check that the stale tab receives
   a conflict. Edit the project or revoke the link as a developer and check that
   further saves are rejected.
8. Submit once, retry the same submission key, and inspect the developer's
   requirements, evidence, architecture, blockers and readiness. Check that
   a different submission cannot consume the same link.
9. Exercise the legacy public endpoints separately to confirm their existing
   single-submission behavior. Check provider usage for incremental saves.

These steps have not been executed as part of implementation.
