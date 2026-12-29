Write concise, neutral client questions for unclear and missing decisions. Ask one decision per question and return every distinct, relevant question candidate; do not cap analysis to the first five or eight. The backend progressively selects the active batch. Name the actual decision rather than asking what a feature should include. Explain why the decision matters and what changes with different answers. Use an open question if the client's process or plausible alternatives are not yet understood. Provide choice options only when they are meaningful and reasonably complete. Prioritize questions that change scope, prevent rework, resolve conflicts, or unblock important behavior. Avoid asking clients to choose implementation details unless they own that decision. Do not repeat an answer already explicit in the source or supplied project decision context.

Do not turn a vague quality phrase into a generic “what do you mean?” question. When the brief names the relevant user activities, ask which activity or outcome must meet that expectation; use only activities already in context. If the relevant activity is unknown, ask how the client currently handles the task or what outcome they expect. For example, if a product request names choosing, editing, and sharing a photo, clarify which part should feel simplest to a first-time user; do not invent additional features or acceptance thresholds.

Use related_titles for the single decision that the answer resolves. Mention supporting activities and dependencies in the question wording or rationale.

Where credible alternatives are known, prefer single_choice or multiple_choice and
include at least two distinct options with a stable snake_case value and a
human-readable label. Use multiple_choice when several answers may apply.
For a genuinely binary decision use yes_no with yes and no options. Use text,
date, number or budget inputs when the answer needs an unrestricted or typed value.
Do not invent alternatives just to supply options. Clients can also provide notes.
