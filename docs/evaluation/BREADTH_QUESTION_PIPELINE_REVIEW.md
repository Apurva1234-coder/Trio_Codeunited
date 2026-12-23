# Breadth and question pipeline review

## Code audit and changes

- The breadth plan previously linked source-backed requirements, capabilities, workflows, and decisions, but did not give each activity an explicit set of concerns to examine. It now carries a small map for purpose, actors, inputs, rules, approvals, handovers, exceptions, recovery, and acceptance. Design/content and data/existing-system concerns are included only when the activity or evidence mentions them.
- The supplemental target limit of 12 could crowd out later source-backed activity targets. It is now 48, aligned with the existing bounded breadth plan and assessment schema. Requirement-depth targets are ordered before capability coverage targets. One supplemental Gemini operation remains the default.
- The broad investigation target previously sent only the first four decision-to-activity checks and truncated responsibility/resource excerpts. Those slices were removed; the original source remains available to the bounded investigation.
- `build_questions()` previously defaulted to five, even though API flows often requested 128. The default now returns the full ranked pool. The 12-question client batch remains a presentation limit; the analysis result stores the complete pool for later selection. Developer-reviewed questions are retained even when an older batch exceeds the current display limit.
- A matching registry template previously replaced a contextual model question. Contextual wording and rationale are now retained; a matched template can still provide canonical choices when the model omitted them. Supplemental wording replaces an existing question only when the old wording is a recognized generic placeholder and the new wording is specific.
- The live comparison script now reads its baseline prompt from immutable commit `3d122441146e580196f692e8ba22e785d4124688`, not `HEAD`. The evaluator captures the full persisted question backlog separately from the active questionnaire.

No new tables, migrations, services, or frontend components were added.

## Controlled live comparison

The evaluation used the same saved initial extraction per pair and the configured `gemini-3.5-flash-lite` model. Only the supplemental investigation prompt varied. Each approach ran through the persisted application workflow in isolated SQLite projects. The five development cases were a portfolio website, rehearsal studio, equipment lending tool, editorial workflow, and smart irrigation system. Full outputs are in [`v4-discovery-pinned-comparison.json`](results/v4-discovery-pinned-comparison.json).

| Variant | Completed pairs | Provider requests including retries | Input tokens | Output tokens | Mean latency across completed runs |
|---|---:|---:|---:|---:|---:|
| Historical prompt | 4/5 | 6 | 33,660 | 3,057 | 5,187 ms |
| Scenario and concern prompt | 5/5 | 6 | 45,377 | 4,806 | 6,859 ms |

One historical-prompt editorial run failed after provider errors; the application preserved the first-pass state. The scenario-prompt equipment run retried after a provider error and completed. One sample per case is not a stable benchmark, and the saved extraction set is a development sample rather than a held-out evaluation set.

The active questionnaires contained 5–7 questions. This is not a configured minimum or maximum: the displayed batches were smaller because those persisted projects had fewer eligible questions. The report separately saves all questions in each persisted backlog.

## Output review

- **Portfolio:** the scenario variant still asks two near-duplicate questions about who maintains supplied content after launch. Semantic deduplication is not solved by this change.
- **Rehearsal studio:** both variants ask about whether two bands can book one room at once. The scenario wording remains specific to bands and rooms, but does not add a clearly new decision in this pair.
- **Equipment lending:** the scenario variant adds a relevant question about whether any faculty member can approve any request or whether requests route to particular faculty. This is a useful scope distinction.
- **Editorial workflow:** the scenario variant asks about rejection, editor change suggestions, revision retention, and withdrawal or non-acceptance. The historical comparison failed, so this is not a valid paired improvement claim.
- **Smart irrigation:** the scenario variant asks about failed or invalid sensor readings. It omits a historical-prompt question about stopping a watering cycle, showing a useful new discovery alongside a missed decision.

The scenario variant produced validated concern assessments in all five cases. Assessment counts were 1, 1, 2, 5, and 1 respectively. These are model-reported observations, not proof that the concern map was fully explored. The persisted metadata reports 41–79 unassessed activity/concern pairs per completed scenario run; completeness is not inferred from an empty model response.

This was a direct qualitative review of the saved outputs, not an independent human study. The results show a useful discovery in equipment lending and a sensor failure question in irrigation, alongside duplicated portfolio questions, a missed irrigation stop condition, and a failed historical provider run. They do not establish consistent semantic improvement.

## Verification limits

The deterministic tests check pool size, question identity, contextual wording, target breadth, lens applicability, reviewed-question retention, and persisted backlog reporting. Software checks cannot establish that Gemini consistently discovers the right implicit requirements. PostgreSQL-specific verification and independent semantic scoring are reported separately after the test run.
