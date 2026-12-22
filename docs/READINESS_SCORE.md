# Readiness score

The existing readiness endpoint returns an additive `scores` breakdown alongside
the existing requirement, architecture, workflow and approval fields. Scores
describe planning readiness for the current scope. They do not measure code
completion or deployment progress.

## Method

Each active, non-rejected component uses its distinct active linked requirements.
Importance weights are low 1, medium 2, high 3 and critical 4. Unknown importance
uses 2. A requirement contributes its weight when confirmed, applicable,
included, clear of review and non-inferred. Missing references contribute
unresolved weight.

The module score is 100 × resolved weight / total weight × review factor.
The review factor is 1 for an approved component and 0.5 while approval is
pending. A backend-blocked component scores 0, including dependency and
blocking review issues. An unassessed component or one without any available
linked requirements has no score. Rejected components are excluded.

Overall readiness is the arithmetic mean of scored modules, rounded to one
decimal. Unassessed modules are excluded and the UI displays assessment
coverage alongside the mean. With no scored modules the result is unassessed.
The score is separate from the existing development-ready decision, which
also requires current client approval and other existing gates.

The graph supplies dependency and blocker resolution. Optional relationships
do not independently block a module. Scores are calculated on each readiness
request and refreshed by the existing project update and window-focus flows.
No score is persisted.

## Manual checks

1. Open an existing analyzed project and expand Score details. Expect the
   overall score, assessed count and module reasons.
2. Compare linked requirements and component review status with the module
   breakdown. Pending approval reduces the score.
3. Inspect a blocked component in Architecture. Expect zero and its blocking
   reason in the score details.
4. Inspect an unassessed component. Expect Unassessed and exclusion from the
   overall mean.
5. On a disposable project, resolve a requirement or review a component.
   Expect the refreshed score and reasons to reflect the new state.
6. Switch projects and return. Expect each project's own values.
7. Open an empty project. Expect Unassessed when no module can be scored.
