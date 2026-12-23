# Requirement Discovery V4 — deep discovery slice

Date: 2026-12-20

## Implemented behavior

Capability registry entries can declare applicable discovery dimensions and connect dimensions to canonical decision identities. A deterministic coverage read model assesses those dimensions against persisted decisions, source-linked requirements, and reviewed workflow details. It distinguishes understood, partially understood, unclear, unexplored, awaiting review, and not applicable. Open coverage areas include an explanation and recommended owner/action; they are not automatically turned into new features.

The initial extraction can request one supplemental semantic investigation when deterministic registry mapping identifies a relevant unresolved decision, uncovered high-impact dimension, sparse-context gap or missing-evidence recovery target. Registry patterns can be derived from a confirmed requirement the model extracted even when the model omitted the capability candidate; this derivation requires a candidate evidence quote that occurs verbatim in the original source and excludes inapplicable, uncertain, conflicting, and excluded requirements. An uncovered dimension is only an investigation target: existing workflow details suppress covered dimensions, the model can return no additions, and no feature or question is created merely because a dimension is listed. The backend provides specific gap targets and a small current-project context packet. Candidate merging is additive: an existing requirement, goal, workflow, capability, component, or question is not overwritten by the second response. Provider errors and project-state races preserve the first-pass analysis and are recorded as incomplete discovery.

Unfamiliar capability candidates now preserve their proposed unresolved decisions in project-scoped data. A proposal stays review-required until a developer approves it. Approval creates stable `missing` joint decisions and refreshes architecture and questions; rejection, loss of active support, or removal of a proposal during reanalysis marks derived decisions not applicable without deleting their history. Rejected proposals do not reactivate on reanalysis. The frontend capability inspector exposes proposal evidence, proposed decisions, and approve/reject actions. Decision question text is retained directly when it is already phrased as a question. This is state-lifecycle support, not evidence that the model proposes high-quality decisions in general.

Workflow analysis and persisted workflow records now include required information, business rules, state transitions, recovery paths, and acceptance criteria. Developer edits are protected during later analysis. The workspace exposes discovery coverage and progressive disclosure of open areas.

## Verification performed

- Final backend suite for the current worktree: **151 passed, 1 skipped** (the skipped test is opt-in PostgreSQL integration in the default SQLite run).
- PostgreSQL 17 concurrency/rollback integration: **1 passed** using a temporary dedicated `*_test` database.
- Fresh PostgreSQL 17 migration upgrade, downgrade of the new migration, re-upgrade, and schema check: passed; `alembic check`: **no new operations detected**.
- Ruff, frontend lint, TypeScript check, and production build: passed.
- Playwright: **6 passed**, including capability proposal review and decision wording in the architecture traceability view.

Provider success and failure for the targeted second pass are tested with mocked results. Those tests establish state handling and merge semantics, not model accuracy. A recorded failed or state-raced supplemental pass is not automatically retried on ordinary cache hits; this avoids repeated provider failures caused only by the first-pass state change. A changed source/cache identity is required to retry.

Regression coverage includes omitted registered capability candidates, as well as rejection of unverified evidence and excluded requirements as gap-investigation support.

The investigation can also target high-impact dimensions that have no canonical decision mapping when the active capability is source-backed. Matching reviewed workflow fields suppress those targets. Regression tests verify that supported open dimensions are passed as diagnostic prompts, existing workflow details remove covered dimensions, and unsupported capability evidence is skipped.

Before a candidate can seed investigation, the canonical disposition resolver also checks source text for explicit negation or conflicting inclusion/exclusion. An exact quote alone is not sufficient to activate a capability target.

The comparative runner disables the supplemental gap pass for Gemini-only and registry-only baselines. Hybrid live evaluation can run one bounded supplemental pass; replay explicitly disables it. The runner includes the supplemental operation's recorded request count, tokens, and latency alongside the initial model operation. These controls are covered by evaluation-runner regression tests; they do not replace a live V4 run.

## Semantic evaluation status

Added a separate 15-case V4 corpus covering event management, reservations, education, inventory approvals, fitness scheduling, subscriptions, portfolio content, collaboration, media editing, aquarium monitoring, agricultural cold-chain tracking, conditional delivery evidence, explicit exclusions, contradictory policy, and a hardware-integrated controller. The annotations were authored as a held-out review set before running V4; they are not independently human-reviewed ground truth yet. They include expected behavior terms, forbidden assumptions, and selected component/question expectations. The persisted-state evaluation runner now includes capability proposals as a separate lexical coverage proxy, alongside requirement, component, question, dependency, and answer-adaptation outputs. The corpus was subsequently run live; see INTELLIGENCE_EVALUATION.md and CONTEXTUAL_DISCOVERY_REVIEW.md. Those reports retain failures and distinguish lexical proxies from semantic review.

V4 live Gemini evaluation has now run with a runtime-provided credential, without writing a key into this checkout. See [the contextual output review](CONTEXTUAL_DISCOVERY_REVIEW.md) for the five-brief baseline, prompt trials, ten varied requests, token usage, latency, failures and final questions. Independent human semantic review and cache-effectiveness measurements remain outstanding.

The previous [V3 held-out review](./V3_HELD_OUT_REVIEW.md) remains a useful historical baseline, but its term-overlap numbers are lexical proxies. They do not establish semantic correctness, and they cannot be compared to the V4 path without a controlled corpus/model/protocol comparison. A human-reviewed V4 evaluation is still required before claiming that deep discovery improved requirement recall, gap relevance, or question usefulness.

## Remaining limitations

- Coverage dimensions currently come from reviewed capability patterns and persisted workflow fields. They do not yet cover every project-level concern or unfamiliar capability dimension.
- The targeted pass is gated by verified source-backed requirements or capability evidence and does not recurse. It can inspect unexplored high-impact dimensions, but it cannot prove the relevance or quality of its own proposals without semantic evaluation.
- Coverage gaps are diagnostic read-model entries, not separately persisted requirement records. They can seed one bounded investigation operation but do not independently create questionnaire items; accepted additions still require canonical validation and reconciliation.
- Exact quotation validation is provenance checking, not proof that a semantic interpretation follows from the quotation.
- The provider still requires runtime credentials. Live evaluation is recorded, but independent human scoring remains outstanding.
