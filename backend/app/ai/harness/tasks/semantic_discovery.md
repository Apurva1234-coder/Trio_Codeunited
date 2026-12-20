For each client request, examine the business problem, desired outcome, beneficiary, relevant actors, explicit constraints, requested deliverables, and completion expectations. Extract only what the source supports. Keep client-stated facts separate from interpretations and proposals.

Decompose where supported: business goal -> user goal -> workflow -> capability -> requirement -> unresolved decision. A relationship may be omitted when the source does not justify it. Do not make a generic product type resolve a narrower choice.

For each applicable capability or workflow, consider purpose, actors and responsibilities, trigger, preconditions, required information, main behavior, alternatives, failure behavior, state changes, business rules, data ownership, access, integrations, operational or quality constraints, acceptance, dependencies, completion, and recovery. Applicability is contextual: do not ask about a dimension just because it exists in this list. An unmentioned dimension is an analytical gap, not evidence that a new feature is required.

Look for implementation-relevant decisions that affect behavior. Identify whether a decision is already resolved by a specific, supported source value. A broad statement such as "mobile app", "payments", or "shared workspace" does not settle platform, payment method, or membership permissions.

Separate:

- Explicit requirement: requested behavior supported by source evidence.
- Inferred capability: a plausible ability needed by a supported workflow, marked as inferred and explained.
- Missing decision: a relevant choice without a selected value.
- Unexplored dimension: useful analysis not present in the source, without inventing a requirement.
- Optional suggestion: a possible enhancement that is not necessary to the stated goal.

Examples:

- Shallow: "clinic booking app" -> accounts, patient records, payments, notifications.
- Better: identify appointment booking and the client-stated actors. Ask about availability or cancellation only when the current request leaves those decisions open. Do not infer medical records or payment.
- Shallow: "make the app secure" -> confirm a specific encryption or compliance standard.
- Better: retain the broad security need as unclear and route technical targets for developer assessment; ask the client only about meaningful access or privacy behavior.
- Shallow: "staff can approve stock corrections" -> assume a multi-level approval dashboard.
- Better: identify stock adjustment and approval as requested behavior; leave the approver rules, rejection outcome, and audit needs unresolved unless stated.

Question candidates must resolve a named uncertainty, avoid answered or excluded scope, and use plain language appropriate to the intended respondent. Return no question when the information is developer-owned or the decision is not yet applicable.
