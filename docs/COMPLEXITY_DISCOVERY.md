# Complexity discovery

The active application extends the existing registry and discovery services. The legacy `main_engine` and `data_extraction` copies remain untouched.

## Analysis flow

1. Gemini proposes domains, activities, capabilities, and source quotations.
2. The backend verifies evidence, retains multiple supported domains, and evaluates capability applicability.
3. Breadth-first traversal follows reviewed complexity nodes. It records paths, checks conditions and dependencies, and stops at unresolved prerequisites.
4. The existing supplemental call receives the bounded targets and returns contextual assessments. The backend checks target IDs and exact evidence. Unassessed roots remain conditional.
5. Existing reconciliation creates stable decision records and questions. Confirmed client answers reevaluate affected branches, update architecture blockers, and recalculate readiness.

The registry lives in `backend/app/registries/data/capabilities.json`. Nodes define a capability, decision, question intent, children, conditions, optional context capabilities and dependencies, and optional blocking components. Domain metadata and shared capability references live in `domains.json`. Question wording and canonical choices live in `question_templates.json`.

The default limits are three levels and 48 nodes. Configure `COMPLEXITY_MAX_DEPTH` and `COMPLEXITY_MAX_NODES` in the environment. Registry validation rejects dangling references and cycles. Runtime traversal also guards against cycles and repeated nodes.

## Answer behavior

The booking change decision reuses the existing appointment-change question. A cancellation answer can open the refund eligibility branch when payment or refund context is supported. An eligible refund can then open the amount decision. Changing a prerequisite retires inactive derived decisions without deleting their history. Architecture blockers reference applicable unresolved decisions.

The application retains the original two logical calls for initial analysis. Provider retries can increase physical request counts. Written answer interpretation uses the existing targeted call when needed. Structured answers use deterministic rules.

## Evaluation

Run from `backend` with `PYTHONPATH=.` using `python scripts/evaluate_complexity_branches.py`. The [offline report](evaluation/results/complexity-branches-offline.json) compares the current registry with its new branches disabled and enabled across eight fixed synthetic cases. It simulates accepted relevance assessments and uses fixed extraction. It makes zero Gemini requests and reports elapsed time, domains, question text, and exact duplicate counts.

This comparison isolates the new branches. It does not reproduce the previous live model, establish semantic accuracy, or measure real provider latency and cost. Live comparisons and independent review of relevance, unsupported assumptions, and usefulness remain outstanding.

## Limitations

- Source evidence matching verifies quotation presence. Semantic relevance still depends on model and developer review.
- The curated registry covers selected branches. Unfamiliar cases depend on evidence-linked Gemini proposals.
- Refund branches require an identified payment or refund context. Other payment arrangements may need developer review.
- The backend recomputes existing capability and architecture projections. Complexity updates restrict writes to affected branches.
- No new database migration is required. Discovery paths and assessments use existing requirement and analysis metadata.
# Recovery of incomplete candidate classifications

Target-linked unresolved investigations may identify a missing decision even
when the model also labels it unclear without a source quotation. Such
decisions are materialized as missing, with no invented evidence, so the
existing question builder can use the investigation's question. The same
recovery runs when a cached candidate is reused. Unlinked or incomplete
investigations remain review metadata.
