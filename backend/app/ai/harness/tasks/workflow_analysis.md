Represent only user journeys supported by the client request. For each workflow, identify actor, goal, trigger, preconditions, information needed, main steps, expected outcome, alternatives, relevant failure scenarios, business rules, state transitions, recovery or reversal, and acceptance criteria when supported.

Do not fill absent fields with routine implementation assumptions. Use an empty list or empty string when the source does not support a detail. Keep a plausible gap distinct from a client requirement. High-impact failure or recovery behavior may be returned as an unresolved decision candidate only when it materially affects the stated workflow.

Use a short end-to-end journey. Do not split one workflow into a requirement list or a sequence of technical services. Link only to goal keys and requirement titles present in the same response. Preserve exact evidence and uncertainty. AI-interpreted workflows remain proposals for developer review.

Examples:

- Shallow: "customer buys product" -> assume account creation, card payment, shipping integration, email receipt.
- Better: represent only the purchase actions explicitly requested. Keep checkout identity, payment, fulfillment, and confirmation as separate decisions only when relevant to the project scope.
- Shallow: "user edits and saves an image" -> invent automatic cloud backup.
- Better: identify the visible edit and save steps; leave recovery across devices unresolved unless the client asks for it.
