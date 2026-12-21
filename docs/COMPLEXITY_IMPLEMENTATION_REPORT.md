# Complexity discovery implementation report

## Original implementation

The active API used `app.engines`, `app.registries` and `app.services`. It already supported multiple domain candidates, evidence verification, capability rules, bounded supplemental investigation, questionnaire reconciliation and graph recalculation. The separate `main_engine` and `data_extraction` copies were not changed.

The main gaps were the narrow domain catalogue, implicit complexity relationships, limited discovery paths, and limited targeting of branch updates after answers.

## Changes

- Extended the active domain catalogue with booking, marketplace, education, healthcare, social networking, content management, AI, financial and logistics contexts. Domains include descriptive signals and shared capability references. Additional domains require explicit source signals.
- Added reusable capability definitions and 19 reviewed complexity nodes to the existing capability registry. Nodes carry decision identities, question intents, conditions, child references, context requirements, dependencies and optional component blockers.
- Added breadth-first traversal with depth and node budgets, duplicate and cycle guards, and discovery paths. Registry loading validates references and rejects cycles.
- Passed bounded targets to the existing supplemental Gemini request. Target IDs and exact source quotations are checked before relevance assessments are accepted. Unassessed roots stay conditional.
- Reused existing questions and stable decisions where possible. For example, booking cancellation uses the existing appointment-change decision.
- After client answers, affected complexity branches are reevaluated. Applicable unresolved decisions can block registered components. Existing graph, readiness, approval and history mechanisms remain in place.

## Example behavior

The offline fixture comparison shows the following question changes with the new branches enabled and simulated relevance approval.

| Scenario | Without branches | With branches |
| --- | --- | --- |
| Furniture | No question in the fixed fixture | Which materials should customers be able to select when customizing a product? |
| Video editing | No question in the fixed fixture | Which video formats should people be able to export? |
| Offline app | No question in the fixed fixture | When should changes made offline be synchronized after reconnecting? |
| Portfolio | No questions | No questions |

The regression test also exercises appointment changes → refund eligibility → refund amount. Refund investigation requires supported payment or refund context. Changing the cancellation choice retires the dependent branch.

## Verification and usage

- Backend tests passed with 227 passed and 1 skipped. The skipped test requires a PostgreSQL test database.
- Ruff passed for `app`, `tests` and `scripts`. The broader CI lint command reports 46 existing import and annotation warnings in historical migrations.
- Alembic reports a single head. No migration was added.
- The [offline comparison](evaluation/results/complexity-branches-offline.json) covers all eight requested scenarios. It uses fixed synthetic extraction and simulated relevance approval. Both variants make zero Gemini requests. It records question text, exact duplicates, domains and elapsed time.
- Three synthetic live extraction attempts returned a Gemini server error. A live comparison, token usage measurement and semantic scoring could not be completed. No live quality improvement is claimed.

The initial workflow retains two logical Gemini calls. Retries may increase physical requests. Structured answers use deterministic reevaluation. Written answers retain the existing targeted interpretation call.

## Files

- Registry and configuration changes in `backend/app/registries/schemas.py`, `service.py`, `data/domains.json`, `data/capabilities.json`, `data/question_templates.json`, `backend/app/config.py` and `.env.example`.
- Discovery and integration changes in `backend/app/services/discovery.py`, `backend/app/services/architecture.py` and `backend/app/main.py`.
- Schema and prompt changes in `backend/app/schemas.py`, `backend/app/engines.py`, `backend/app/ai/prompts.py`, `backend/app/ai/provider.py` and `backend/app/ai/harness/tasks/gap_investigation.md`.
- Tests in `backend/tests/test_complexity_discovery.py`, `test_registries.py` and `test_api.py`.
- Evaluation script in `backend/scripts/evaluate_complexity_branches.py`, with documentation in `docs/COMPLEXITY_DISCOVERY.md`, `TASKS.md` and `IMPLEMENTATION_STATUS.md`.

## Remaining work

Live comparison against the previous implementation, independent semantic scoring and broader review of novel domains remain open. Provider quotation checks establish exact text presence, while semantic relevance still requires review. The curated branches cover selected decisions and do not guarantee complete discovery. The frontend and PostgreSQL integration suites were not run in this session.
