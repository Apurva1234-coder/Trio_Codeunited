# Supplemental reasoning level comparison

This is a development comparison on five saved client briefs: a portfolio website, rehearsal studio, equipment lending tool, editorial platform, and smart irrigation system. Each pair reused the same saved initial Gemini extraction and ran through the persisted Hybrid workflow. Only the supplemental Gemini thinking level changed. The model was `gemini-3.5-flash-lite`; output limit was 4,000 tokens. Counts below are final active questions, including questions from the initial extraction and backend registries.

| Supplemental thinking | Final question counts | Mean | Typical supplemental latency | Supplemental failures |
|---|---:|---:|---:|---:|
| Default/minimal | 6, 9, 5, 6, 4 | 6.0 | 3.5–9.4 s when successful | 1 of 5 |
| Low | 6, 9, 5, 6, 5 | 6.2 | 2.7–3.5 s | 0 of 5 |
| Medium | 6, 8, 5, 6, 5 | 6.0 | 5.1–22.6 s | 0 of 5 |
| High | 5, 10, 6, 8, 5 | 6.8 | 24.9–28.3 s when successful | 1 of 5 |

Low thinking added a source-relevant sensor-failure decision to the irrigation project without reducing counts in the other four projects. Its mean rose by 0.2 questions. This is a small signal, not proof of broad semantic improvement. The five cases are development examples, and there was no independent human scoring panel.

A broader low-thinking run covered ten distinct briefs (the five above plus seed lending, audio archiving, kiln scheduling, costume alterations, and museum loans). Final active question counts were `6, 9, 5, 6, 7, 3, 6, 6, 2, 5` (mean 5.5, median 6). Supplemental analysis surfaced relevant decisions about sensor failure and watering behavior, access restrictions for classroom recordings, kiln intake and load compatibility, and migration of notebook measurements. One brief required a provider retry; all ten analyses completed. This run has no matched minimal-thinking baseline for the additional five briefs, so it is a breadth check, not a comparative score.

High thinking produced additional relevant decisions about room schedules, faculty rejection, article rejection, and irrigation failure. It also produced overlapping room-confirmation questions, had one provider failure, and used substantially more time and output. Raising the output cap to 8,000 did not avoid retries consistently; four of ten paired runs required recovery, with 11–36 s latency. Based on the user's stated priority for discovery depth, the application now uses high thinking for the bounded supplemental gap-investigation call only, with an 8,000-token initial response budget and existing bounded recovery. Initial extraction is unchanged. This is a deliberate quality/latency tradeoff, not a claim that high is universally more accurate.

### Post-change live check

After selecting high as the supplemental default, three fixed saved extractions were replayed through the current persisted Hybrid path with live supplementary analysis. The rehearsal-studio case completed after a truncation recovery (two provider requests, 31.9 s, 9,562 input tokens and 4,685 aggregate output tokens). It kept eight questions and replaced generic booking prompts with contextual questions about room availability, room sharing, and changing a confirmed booking. The earlier low-thinking run had eight questions in its baseline variant; this is a relevance-specific improvement in one reviewed case, not a count increase.

The editorial-platform and smart-irrigation supplemental requests both received HTTP 503 responses (including fallback attempts), so their persisted results contained no new supplemental candidates and used existing extraction/registry questions. The same 4,000-token budget also caused the user's furniture-workshop supplemental response to truncate and its recovery to receive HTTP 503, leaving the initial seven questions unchanged. The supplemental initial budget is now 8,000 tokens to reduce this known truncation; retry and provider limits remain bounded. This is a focused reliability adjustment, not evidence that an 8,000-token request prevents 503s. The small live checks show a real availability/latency cost and do not justify a broad semantic accuracy claim. Full three-case records are in [`high-thinking-postchange-v1.json`](results/high-thinking-postchange-v1.json); the actual furniture case is persisted locally.

The exact furniture-workshop brief was then run through the persisted Gemini-only, registry-only, and Hybrid evaluation paths with the 8,000-token high-thinking setting. The initial Gemini-only questionnaire had 3 questions, Registry-only had 2, and Hybrid had 9. The supplemental call completed in one request (9,895 input tokens, 2,044 output tokens, 20.8 s). Internal review found four especially useful project-specific additions: whether a preferred delivery date is held before staff confirmation, how unavailable materials affect substitutions/orders, what happens when delivery fails, and who maintains the project photos/details. It did not introduce online payments, which the client excluded. One design question and the standard budget question were also present. This is a concrete improvement for this brief, but it is one example and the latency is material. Results: [`run-20261223T064021Z.json`](results/run-20261223T064021Z.json).

The already-created local furniture project was also retried through the actual API after its 4,000-token pass had failed. The 8,000-token high-thinking follow-up completed in one request (17.5 s). The saved questionnaire moved from 7 to 8 questions: it added a date-availability decision, while the existing material and progress questions remained; a separate validated failure-path rule added a failed-delivery question. It did not add the date-reservation question seen in the fresh comparison run. The resulting 8-question set is useful but below the aspirational 10+ count. The model reported 69 concerns as unassessed, which shows it did not fully cover the supplied concern map. Do not interpret `status=completed` as complete analytical coverage. The UI now exposes failed supplemental status and offers a retry action; it does not promise that every successful pass covers every concern.

The clean standalone prompt returned only three or four decisions per brief. Replacing the supplemental instructions with a shorter stepwise prompt did not improve the aggregate question count and removed useful decisions in the editorial and irrigation cases. Both prompt variants were reverted.

The questionnaire display ceiling is 20, and the generated question pool is not forced to a fixed count. Only eligible, unanswered client decisions are selected; the remaining backlog is retained for subsequent batches. A higher ceiling or quota cannot ensure that 10 or 15–20 meaningful decisions are discovered, so the system must not pad a simple project with filler. The current measurements do not consistently meet the requested count target.

The API supports `thinking_level` for Gemini 3.5 Flash-Lite, which defaults to minimal reasoning. BriefReady sets the supplemental operation to high while leaving initial extraction unchanged. See [Gemini thinking controls](https://ai.google.dev/gemini-api/docs/thinking#thinking-levels).

Raw persisted comparisons:

- [`scenario-interaction-v2.json`](results/scenario-interaction-v2.json)
- [`low-thinking-supplement-v1.json`](results/low-thinking-supplement-v1.json)
- [`low-thinking-10-briefs-v1.json`](results/low-thinking-10-briefs-v1.json)
- [`medium-thinking-supplement-v1.json`](results/medium-thinking-supplement-v1.json)
- [`high-thinking-supplement-v1.json`](results/high-thinking-supplement-v1.json)
- [`high-thinking-8k-supplement-v1.json`](results/high-thinking-8k-supplement-v1.json)
