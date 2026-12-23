# BriefReady V4 architecture quality

## Scope and audit

The active API uses `app.services.architecture` and its persisted project records. Older implementations remain in `app/main_engine` and `app/services/exploration_graph.py`. The graph endpoint previously exposed the older exploration projection to Architecture and Dependencies while other tabs used the canonical graph. This made different views disagree about the same revision.

The domain matcher accepted device-related aliases as evidence for a mobile application. Capability matching also combined whole descriptions and quotations, allowing one claim to inherit unrelated capabilities from another. Registry coverage depended on existing component mappings, leaving supported capabilities without a visible architecture responsibility. The provider response schema rejected more than four component proposals, and section merging discarded proposals beyond four and capabilities beyond 24. A live extraction encountered this validation failure.

The existing dependency and blocker services already implement typed relationships, directed traversal, conditional applicability, historical reconciliation and readiness. The changes reuse those services. The trace projection now exposes blocker impact paths from the same traversal, and the browser uses canonical edges rather than constructing its own blocker edges.

## Implementation

- Domain evidence requires an affirmative product-format signal. Responsive web design alone does not activate native mobile scope. Capability matching favors atomic titles and uses limited contextual matching for commerce browsing.
- Registry additions cover reusable customization, session booking, administration and order notifications. Unmapped, supported registry capabilities receive conditional project-local proposals. Rejected capabilities remain inactive. AI proposals still require evidence and review.
- Provider extraction retains component and capability proposals across sections. Existing structured validation, evidence checks and developer review remain in place.
- Blocker impact edges follow the existing directed hard-prerequisite traversal. Runtime and data relationships do not independently propagate hard blockers.
- All four tabs use the canonical graph. Traceability starts with a focused neighborhood and supports expansion and an explicit full view. Existing styling and graph controls are retained.
- No database migration or bulk project rewrite is performed. Refresh revalidates stored domain assumptions against preserved sources and retires unanswered, unreviewed decisions belonging only to unsupported domains. Answered and manually modified decisions are protected. Historical records remain available.

## Bakery regression

The saved local project was inspected read-only. Its six active component keys were `checkout`, `database`, `inventory`, `mobile_application`, `notification_service` and `web_frontend`. Its three component links were web to checkout, mobile to checkout and inventory to data. The active root blocker was Supported mobile platforms.

An isolated replay used the exact saved source with manually supplied, source-quoted extraction candidates. It generated `web_frontend`, `product_catalogue`, `product_configuration`, `checkout`, `order_management`, `session_management`, `store_administration`, `notification_service`, `inventory` and `database`. It produced 13 typed component links, including web to catalogue, customization and sessions, order management to notifications, and module data access. There was no mobile application or active blocker. Refresh preserved graph identities and the readiness projection.

The replay did not create a payment integration. Secure payment options alone do not specify the payment channel. The handcrafted extraction did not include a payment-method decision, so its absence from blockers does not establish that payment clarification is complete. The original project was not modified.

A separate in-memory copy of the saved database was also refreshed. It retained the ten component keys above, retired the unsupported mobile-platform decision and reported zero active blockers. This tests legacy reconciliation with the actual persisted records without changing the local project.

## Evaluation

The corpus and expected mappings are in `docs/evaluation/architecture_quality_cases.json`. Run from `backend` with `python scripts/evaluate_architecture_quality.py --output ../docs/evaluation/architecture_quality_results.json`. The separate holdout is `docs/evaluation/architecture_quality_holdout.json`, passed with `--corpus`.

The rubric assigns 25 points to requirements and capabilities, 20 to architecture, 15 to dependencies, 15 to blockers, 10 to evidence, 10 to refresh consistency and 5 to graph integrity. Set scores use the harmonic mean of precision and recall. Explicitly allowed mappings and edges can earn precision credit. Results contain actual and expected claims, component differences, edges and blocker identities.

The 15-case deterministic score is **95.07/100**. Inventory scores **78.50**, with a missing expected data component and an unlisted data edge. Subscription scores **81.00**, including an unlisted billing decision blocker. Salon and multi-domain cases also produce unlisted decision blockers. These differences require independent review of the expected decisions and mappings.

The separate three-case synthetic holdout scores **87.78/100**. Museum scores **65.83**, missing the expected catalogue mapping and its web relationship. Studio scores **100** and warehouse **97.50**. The holdout was authored separately and was not used to tune the engine.

The corpus labels were authored during this work and have not been independently human-reviewed. The extraction is mocked, so these scores do not measure Gemini's semantic accuracy. The usability score checks graph integrity, and the reevaluation score checks refresh stability and projection consistency. Existing API regression tests exercise answer changes and blocker propagation separately. These proxies cannot establish an independently reviewed 80/100 product-quality score.

The first live synthetic bakery attempt received one HTTP 200 response rejected for the former four-component limit, followed by two HTTP 503 responses. After the schema fix, the retry succeeded with one 503 and one 200. The live rubric score was **83.00/100**, with an additional custom design proposal and data component flagged against the authored mappings. The accepted response reported 5,918 input tokens and 2,427 output tokens. The successful extraction operation made two requests and took 26,950 ms. Token totals for the earlier rejected response and failed requests were unavailable. The live result is in `docs/evaluation/architecture_quality_live_bakery.json`.

## Manual verification

1. Open [BriefReady](http://localhost:3000/) and select the bakery project.
2. Use Refresh architecture proposals to reevaluate the saved project. Review changes before approving any proposals.
3. Check Architecture for catalogue, customization, booking, administration and notifications. Confirm a responsive website does not imply a native app.
4. Inspect Dependencies for relationship direction and evidence. Check Blockers for genuine unresolved prerequisites and their scoped paths.
5. In Traceability select an entity under Trace from, expand connections and use Show full trace when needed.
6. Submit a relevant client answer through the questionnaire and inspect the refreshed readiness, questions and graph.

## Modified areas

- Backend API and extraction: `app/main.py`, `app/ai/provider.py`, `app/schemas.py`.
- Registry and matching: `app/registries/service.py` and the domain, capability and component JSON registries.
- Graph services: `app/services/architecture.py`, `domain_reconciliation.py` and `trace_projection.py`.
- Evaluation and tests: `scripts/evaluate_intelligence.py`, `scripts/evaluate_architecture_quality.py`, backend API, provider and architecture quality tests, and the evaluation files in `docs/evaluation`.
- Frontend: `ArchitectureGraph.tsx`, `architecture/graph.ts`, `architecture/explorer.css` and the architecture and client-workflow Playwright tests.

## Validation results

- Backend suite — 416 passed, 1 skipped. The final focused architecture quality suite passed 9 tests, including the legacy refresh endpoint test added during the full run.
- Backend Ruff, frontend ESLint and TypeScript checks passed.
- Frontend production build passed.
- Playwright architecture, analysis retry and client workflow suites — 34 passed using Edge.
- Local API and website returned HTTP 200 at their existing routes.

## Remaining limitations

The registry cannot infer every unfamiliar responsibility from deterministic matching. Novel proposals depend on validated model extraction and developer review. Some domain-specific decision policies generate blockers that need human adjudication. The full live model evaluation and independent held-out review remain outstanding. The legacy engine modules are retained for compatibility and should be retired only after checking their remaining callers.
