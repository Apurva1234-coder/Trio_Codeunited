# Decision review and change impact

Continuous analysis keeps the existing extraction and verification pipeline. On updates,
the decision review adapter compares verified statements, decision IDs, categories,
canonical values, polarity, explicit exclusivity, numeric units and access targets.
Exact or conservatively normalized matches add evidence to the existing requirement.
Explicit additions can extend a matching decision. Different values and requested
changes remain open for review. Similar titles alone never authorize a merge.

The project workspace shows open conflicts and their source excerpts. Client-owned
decisions can be resolved through an active, authorized questionnaire. Developers
can resolve developer-owned decisions or request client clarification. The session
uses temporary choices to evaluate dependent questions. Final reconciliation records
the choice and retains prior evidence. Existing links still expire or become stale
under the normal revision policies.

The impact report uses the persisted project graph and the existing hard-dependency
adjacency to identify component paths. Optional and conditional edges are reported
as context and do not automatically propagate impact. Linked workflows, questions,
capabilities and blockers are included where available. Existing architecture and
readiness services remain responsible for recalculation.

## Limits

Natural-language equivalence and contradiction detection is deliberately conservative.
Unrecognized scope, complex negation, ranges, stakeholder permissions and implicit
changes can require human review. Existing legacy conflict records without structured
details remain visible for review. Multiple open conflicts on one decision require
review before client resolution. A revised free-text answer may need final interpretation.
The impact report identifies potentially affected elements; it does not delete components.

## Manual verification

1. Add the same client statement twice and inspect evidence on the original requirement.
2. Add an explicit contradictory value or quantity for the same decision and inspect
   the workspace conflict card and affected component paths.
3. Request client clarification, create a current questionnaire link, and choose a
   resolution. Check dependent questions before submitting once.
4. Reopen the project and inspect the response, evidence, revision history and readiness.
5. Add an explicitly compatible detail and a distinct similarly worded requirement.
   Confirm they are not merged solely on title similarity.
6. Change questionnaire language and verify the decision and conflict IDs stay stable.

Apply the additive Alembic migration before starting the updated API.
