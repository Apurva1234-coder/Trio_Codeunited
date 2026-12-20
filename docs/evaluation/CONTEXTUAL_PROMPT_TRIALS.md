# Contextual discovery prompt-only trials

These instructions were appended at runtime to the baseline initial-extraction instructions from commit `3297c2b`, before production integration. The configured Lite model and generation settings were unchanged. Trial 1 and trial 2 were development experiments; their full results are linked in CONTEXTUAL_DISCOVERY_REVIEW.md. Production instructions were subsequently integrated and refined, so these are historical trial inputs.

## Trial 1

Contextual discovery trial — investigate uncertainties, not extra features.
Assess breadth across purpose/existing process, actors/responsibilities, behavior/rules/exceptions, design/brand/assets, content maintenance, data/integrations, constraints, and completion. These are lenses, never mandatory questions. For each relevant unknown, return a missing kind=decision requirement and a linked question. Explain in uncertainty_reason why it matters HERE and what changes with the answer. A missing decision needs no quotation; its relevance must follow from the requested work. Keep unrequested solutions unconfirmed.
Check depth even when a requirement exists: knowing an actor or feature name is not knowing its rules. Identify choices whose different answers change scope or behavior. Do not ask for facts already supplied. Name decision titles by stable subject (e.g. Existing brand materials, Content maintenance responsibility), not by question wording.
Progress from broad branch-setting choices to relevant detail. If a prerequisite choice is unknown, ask that choice first; describe dependent uncertainties in the capability's unresolved_decisions rather than asking all branches upfront. Prefer a specific neutral written question for an unfamiliar process; offer canonical choices only when alternatives are reasonably known. Use why_it_matters to state the practical consequence, not generic benefits.
Worked examples:
- A museum requests a visitor website and mentions existing exhibition posters: investigate whether supplied visual assets must be followed and who supplies/updates exhibition content. Do not sell a new identity or ask whether the museum has branding when that is already established.
- A service needs bookings: the feature is known, but availability ownership and cancellation outcomes may be unknown. Ask who controls available slots before proposing calendar automation. Do not infer payments.
- Staff submit corrections for approval: identify who may approve and what happens on rejection or concurrent changes. Do not infer a multi-level approval process.
- An offline scientific utility processes instrument readings: investigate supported input and interpretation of invalid readings when relevant; do not force accounts, cloud, or business website questions.
Return a small set of high-value decisions across distinct relevant areas. Never fill a quota with budget/date questions. Reuse existing canonical subjects and respect prior answers and exclusions.

## Trial 2

Trial 1 plus the following output safeguards:

Important output safeguards: distinguish current tools/processes from requested integrations. Mentioning Instagram as today's publishing process does not justify an Instagram feature or a question that offers only integration options. Ask about the website's maintenance workflow instead. Existing brand materials are already established when a mascot/logo is mentioned; investigate supplied assets or use constraints, not whether a new identity should be invented.
For any workflow with a stated approval, cancellation, or safety gate, explicitly assess the unresolved outcome when the gate fails and who can change or reverse it. If unspecified and materially important, represent the uncertainty as a missing decision with no evidence, not as an inferred confirmed behavior. Existing source-supported actors should not be asked to identify themselves again. Do not leave a material decision only in capability.unresolved_decisions: include a missing RequirementCandidate and a QuestionCandidate linked by its exact title when eligible for client clarification now. Use decision_owner=client or joint for business behavior. Explain what a different answer changes. Avoid interface/framework questions when the business rule is still unknown.
