# Contextual discovery: output-level comparison

2026-12-20. Baseline commit: `3297c2b`. Same five development inputs and configured `gemini-3.5-flash-lite` model; temperature remains 0.1. The five briefs were reused during two prompt trials and integration, so they are **development cases, not held-out accuracy evidence**. Five additional controls were initially unseen, then informed deterministic bug fixes. No independent human review has been performed. The interpretations below are the coding assistant’s qualitative review, not human ground truth or measured semantic accuracy.

## Runs and methodology

- Baseline: [run-20261220T124850Z.json](results/run-20261220T124850Z.json).
- Prompt-only trials, before production integration: [trial 1](results/run-20261220T125002Z.json), [trial 2](results/run-20261220T125110Z.json). Trial 1 was mixed; trial 2 discovered stock rejection and collaboration notification decisions. No model or temperature change.
- Intermediate integrated runs: [run 1](results/run-20261220T125522Z.json), [run 2](results/run-20261220T125719Z.json). The first included an evidence-free bakery response that yielded no final facts. These failures are retained.
- Additional controls before fixes: [run-20261220T125837Z.json](results/run-20261220T125837Z.json). Revealed category-driven identity collisions, unknown-policy misclassification, hosting questions and synonymous billing decisions.
- Ten-case repeat: [run-20261220T130153Z.json](results/run-20261220T130153Z.json). All original and control inputs; includes another sparse bakery failure and the remaining billing duplication.
- Latest five-case run after bounding goal references and requiring core response arrays: [run-20261220T130425Z.json](results/run-20261220T130425Z.json). Facts survived evidence validation in all five cases. This single run does not prove the sparse-response problem has been eliminated.

Each run uses isolated SQLite projects, real analysis/persistence/architecture/questionnaire endpoints and live initial Gemini results. Gemini-only and registry-only disable supplemental investigation. Hybrid may use one supplemental logical operation; retries remain bounded. These are isolated TestClient application runs, not a deployed multi-user environment. Lexical scores in JSON are retained for historical tooling but are not used to claim semantic improvement. Repeated independent generations vary, so this is not a causal statistical experiment.

## Actual before and after outputs

### context_bakery_website

> I need a website for our bakery so people can see our cakes and contact us for custom orders. We already use a fox mascot on our packaging. My sister updates our Instagram page today.

| Baseline requirement | Certainty |
|---|---|
| Contact for custom orders | confirmed |
| Design preferences | confirmed |
| Pages and content | confirmed |
| Website for bakery | confirmed |
| Content responsibility | missing |
| Instagram integration | unclear |

Baseline questions:

- Will you provide the website text and photos, or would you like help preparing them?
- Would you like to embed your Instagram feed directly onto the new website, or simply include a link to your Instagram page?

| Updated requirement or decision | Certainty | Applicability |
|---|---|---|
| Bakery Website Showcase | confirmed | applicable |
| Custom Order Contact | confirmed | applicable |
| Brand Direction | unclear | applicable |
| Content responsibility | missing | applicable |
| Design preferences | missing | applicable |
| Pages and content | missing | applicable |
| Brand asset usage | missing | conditional |
| Identity design deliverable | missing | conditional |

Updated questions:

- Should the design follow existing brand materials, include a new visual identity, or keep things simple?
- Are there any styles, colors, or example websites you would like us to follow?
- Who will be responsible for updating and maintaining the website content going forward?
- Will you provide the website text and photos, or would you like help preparing them?

### v4_restaurant_reservations

> Guests should book a table at our restaurant for a chosen date and time. Staff need to see reservations and mark when guests arrive. We do not take deposits online.

| Baseline requirement | Certainty |
|---|---|
| Guest table booking | confirmed |
| Online deposit exclusion | confirmed |
| Staff reservation viewing and arrival tracking | confirmed |
| Reservation interface selection | missing |

Baseline questions:

- No client question.

| Updated requirement or decision | Certainty | Applicability |
|---|---|---|
| Guest arrival tracking | confirmed | applicable |
| Guest table booking | confirmed | applicable |
| Online deposit exclusion | confirmed | applicable |
| Staff reservation viewing | confirmed | applicable |
| Reservation confirmation mechanism | missing | applicable |
| Staff user authentication | missing | applicable |

Updated questions:

- How should staff members sign in to access and manage reservations?
- How should guests receive confirmation after booking a table?

### v4_stock_adjustment_approval

> Warehouse staff record stock counts. If a count differs from the system, a manager must approve the adjustment before the available quantity changes. Staff should be able to explain the discrepancy.

| Baseline requirement | Certainty |
|---|---|
| Explain stock discrepancies | confirmed |
| Manager approval for stock adjustments | confirmed |
| Record physical stock counts | confirmed |
| Stock adjustment approval interface mechanism | missing |

Baseline questions:

- What should be included in stock adjustment approval interface mechanism?

| Updated requirement or decision | Certainty | Applicability |
|---|---|---|
| Discrepancy explanation | confirmed | applicable |
| Manager approval for discrepancies | confirmed | applicable |
| Record stock counts | confirmed | applicable |
| Manager rejection outcome | missing | applicable |

Updated questions:

- What should happen to the stock count record if a manager rejects the adjustment?

### v4_shared_research_workspace

> Researchers should collect notes together in a shared study space, mention a colleague on a note, and see who changed it. A workspace owner can remove someone from the study.

| Baseline requirement | Certainty |
|---|---|
| Change Tracking | confirmed |
| Colleague Mentions | confirmed |
| Member Removal | confirmed |
| Shared Study Space | confirmed |
| Workspace Access Control and Invitation Method | missing |

Baseline questions:

- How should researchers be invited or added to the shared study space?

| Updated requirement or decision | Certainty | Applicability |
|---|---|---|
| Mention a colleague on a note | confirmed | applicable |
| Shared study space for notes | confirmed | applicable |
| Track note change history | confirmed | applicable |
| Workspace owner can remove a member | confirmed | applicable |
| Member invitation method | missing | applicable |
| Mention notification behavior | missing | applicable |

Updated questions:

- How should colleagues be notified when they are mentioned on a note?
- How should new members be invited or added to the shared study space?

### v4_hardware_lab_incubator

> A lab incubator controller should log temperature from two probes and let technicians set a target range. If both probes disagree, the device should keep heating disabled until a technician checks it.

| Baseline requirement | Certainty |
|---|---|
| Disable heating on probe disagreement | confirmed |
| Log temperature from two probes | confirmed |
| Set target range | confirmed |
| Probe disagreement threshold | missing |
| Technician check reset mechanism | missing |

Baseline questions:

- How should a technician signal that they have checked the device to re-enable heating after a disagreement lockout?
- What temperature variance between the two probes constitutes a 'disagreement'?

| Updated requirement or decision | Certainty | Applicability |
|---|---|---|
| Dual Probe Temperature Logging | confirmed | applicable |
| Probe Disagreement Safety Rule | confirmed | applicable |
| Target Range Configuration | confirmed | applicable |
| Probe Disagreement Threshold | missing | applicable |
| Target Range Limit Boundaries | missing | applicable |
| Technician Check Interaction Mechanism | missing | applicable |
| Temperature Log Retention Policy | missing | applicable |

Updated questions:

- What temperature variance or difference between the two probes constitutes a 'disagreement' that triggers the heating lockout?
- How long should historical temperature logs be retained on the device, and should older entries be overwritten or require export?
- How should a technician check the device to clear a probe disagreement lockout and re-enable heating?
- What are the absolute minimum and maximum allowable boundaries for the technician-configurable target temperature range?

## Qualitative findings and failures

- **Stock approvals:** concrete improvement from asking about the interface mechanism to asking what rejection does to the recorded stock count. The accepted rejection behavior remains a missing decision, not a confirmed feature.
- **Restaurant:** baseline had no final question because the only missing decision was developer-owned. Later outputs ask about staff access and guest confirmation; other repeats discovered capacity. Capacity is not consistently discovered across generations.
- **Collaboration:** membership invitation was already found in baseline. The latest output additionally asks whether/how mentions notify colleagues. This is a proposed behavioral choice, not an automatically activated notification service.
- **Hardware:** baseline was already useful. Latest output adds log-retention and allowable-range questions, whose importance should be reviewed by a domain expert; more questions alone is not proof of improvement.
- **Bakery:** contact and maintenance were discovered in earlier integrated runs, but two repeats produced sparse evidence-free model responses. The latest contract fixes yielded factual extraction and maintenance questions, but generic page/design questions still compete with more contextual wording. Existing mascot use on packaging does not by itself prove it must be used on the website.
- **Static page control:** still asked the client about hosting. This is generally better handled by the developer unless the client has an existing hosting constraint. Question ownership remains imperfect.
- **Subscription control:** still produced two billing questions with different target identities but overlapping meaning. Deterministic deduplication catches identical decision targets; it does not solve arbitrary semantic equivalence. Supplemental instructions now require reusing existing unresolved titles, but this is not a guarantee.
- **Equipment control:** source uncertainty about late returns was previously classified as exclusion. Added a regression for “no decided policy” and corrected the resolver. Domain augmentation also now matches slot titles without treating a shared category as a shared semantic identity.

## Progressive answer workflow verified through persisted APIs

`test_design_direction_answers_activate_only_the_relevant_followup` publishes a questionnaire, submits each canonical answer to the public endpoint, recalculates canonical requirements and the next draft, reloads the brief, then reanalyses the original source. The initial candidate is mocked for deterministic CI; these outcomes do not constitute live semantic answer interpretation.

| Answer | Next applicable decision | Other branch | Reanalysis |
|---|---|---|---|
| Use existing materials | Brand asset usage: supplied files and constraints | New identity stays inactive | Choice and requirement ID retained |
| Need new identity | Identity design deliverable: included or supplied separately | Existing-material branch stays inactive | Choice and requirement ID retained |
| Simple design | Neither branding branch | Both inactive | Choice retained |
| Not sure | Original direction remains unclear | Both branches conditional | No false confirmation |

The generated brief exposes these same canonical decisions and the preserved answer evidence; it is not a separate AI rewrite. Existing edited brief text is protected by the independent draft model. Another persisted test submits Android through a real public link and verifies cached plus new-source reanalysis neither reopens that decision nor republishes its question. Two paraphrased questions aimed at the same decision were already deduplicated by selection before these changes, so no fix is claimed there. A reproduced bug did grow a five-question draft to six after promoting a backlog decision; draft refresh now replaces its selected batch. Contextual wording is retained when a later deterministic refresh has only generic fallback text.

## Usage and verification

| Run | Provider requests | Input tokens | Output tokens | Mean model-operation latency per case |
|---|---:|---:|---:|
| Baseline five | 7 | 21523 | 9963 | 7682 ms |
| Latest five | 10 | 29370 | 18746 | 8423 ms |
| Ten-case repeat | 22 | 69489 | 20095 | 7736 ms |

The latest five used 5 initial and 5 supplemental requests, with no retries. The ten-case repeat used 12 initial requests (including retries) and 10 supplemental requests. Latency aggregates initial and supplemental provider operations, not browser or database overhead. Token totals reflect successful recorded responses; tokens spent on failed retry responses may be undercounted by the current provider adapter. No cost or cache-effectiveness estimate is claimed.

- Backend: **151 passed, 1 skipped** (opt-in PostgreSQL test skipped in SQLite run).
- PostgreSQL concurrency and rollback: **1 passed** in a fresh disposable PostgreSQL 17 container.
- Fresh PostgreSQL migration upgrade to `8b6d2f4c1a90` and `alembic check`: passed, no pending operations. No new migration or database entity.
- Ruff, frontend lint, TypeScript checking and production build: passed.
- Playwright: **6 passed**. Browser tests use mocked API responses; they verify rendering/interactions and graph layout, not a live Gemini browser journey. Live model behavior was exercised through the persisted TestClient pipeline separately.
- Git diff check: passed.

## Remaining work

Independent semantic review, robust cross-title decision equivalence, better respondent ownership, consistent bakery/booking discovery, and broader live answer-driven follow-up evaluation remain. The work demonstrates particular improvements, especially rejection-rule discovery and deterministic lifecycle integrity, rather than a universal quality score or complete requirements coverage. There are no new services, database entities, or infrastructure dependencies.
