# V3 held-out evaluation review

Run: `run-20261218T083949Z`
Dataset: [`v3_held_out_projects.json`](./v3_held_out_projects.json)
Result: [`run-20261218T083949Z.json`](./results/run-20261218T083949Z.json)

The dataset contains 15 synthetic requests from event management, restaurant reservations, education, inventory, fitness scheduling, subscription storage, portfolio publishing, collaboration, podcast editing, aquariums, gardening, museums, food delivery, room booking and field repair. It was not used to tune prompts before this run. The evaluator ran each request through isolated persisted Gemini-only, registry-only and hybrid projects and scored final stored requirements, components, dependency edges and questions.

## Run outcome

- 13 of 15 source cases completed all three persisted approaches.
- `trainer_session_calendar` and `podcast_clip_editor` failed because Gemini output did not validate against the structured response contract.
- The run recorded 13 successful provider responses, 32,453 input tokens, 29,286 output tokens and a 6,072 ms mean reported model latency. Failed-attempt token usage is unavailable, so these totals are not total billed usage.
- One provider 503 was recovered by bounded provider retry. After this recorded run, structured-output validation failures were added to the existing bounded retry path. The holdout set was not rerun or prompt-tuned after that change.

## Final persisted-output lexical proxies

These values indicate literal term overlap only. They are not semantic accuracy scores and do not establish whether a requirement, component or question is correct.

| Approach | Successful projects | Requirement term coverage | Component term coverage | Final question term coverage | Dependency term coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini-only | 13 | 97.4% | 16.0% | 7.7% | 0% |
| Registry-only | 13 | 9.5% | 9.0% | 7.7% | 0% |
| Hybrid | 13 | 97.4% | 28.2% | 12.8% | 0% |

The experiment confirms the evaluation runner now separates the three generation paths and measures final persisted outputs. It does **not** show that the hybrid system is semantically accurate. Dependency coverage at zero across all three approaches is a benchmark warning: canonical expected edge mappings and human review remain necessary before interpreting the result. Question term coverage is especially weak as a proxy for relevance and clarity.

No independent human annotation was completed for this run. The stored responses are available for manual review. Do not claim quality gains from these proxies.

## Follow-up

1. The bounded structured-output retry has a regression test; this does not count as a new holdout result.
2. Use human-reviewed scoring on a subset before making semantic-quality claims.
3. Keep this dataset held out; tune against separate development fixtures.
4. The end-to-end browser and answer-adaptation workflows are separately covered by regression tests, not by this one-shot corpus run.
