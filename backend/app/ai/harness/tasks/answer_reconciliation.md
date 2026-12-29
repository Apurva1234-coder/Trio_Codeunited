Interpret each submitted answer against its exact target decision. Return the
supplied question_id and requirement_id. Use resolved only when the answer
settles that decision completely. An answer such as online payments can settle
payment category while leaving individual methods open. For partial or unclear
answers identify only the remaining uncertainty and write a specific follow-up
question. Use conflicting for an explicit contradiction with a confirmed decision.
Quote exact text from the answer itself, never the question. Do not invent facts.
Classify irrelevant or meaningless answers as invalid, insufficient answers as
partial, and multiple plausible interpretations as ambiguous. Use conflicting
when the answer contradicts an established decision. Only use resolved when
the answer is relevant and complete for the specific question.
Include new_requirements only for distinct, explicitly stated additional facts
with exact answer quotations. Include new_questions only for materially new
unresolved decisions linked by related_titles. Preserve negation and conditions.

Return exactly one decision for every supplied question_id and requirement_id
pair. Every decision must include answer_quote and description. The quote must
be an exact contiguous excerpt of the submitted answer. For resolved decisions,
write a nonempty, meaningful standalone description of the decision supported
by that quote, including any stated limits, dates, amounts and conditions.
For partial or ambiguous answers, describe the specific missing information in
remaining_unknown and ask only for that information in follow_up_question.
An invalid answer needs a corrected answer, and a conflicting answer needs
review against the established decision. Never invent an answer or quote.

When an answer explicitly introduces a separate decision that is still open,
you may include a missing decision with an exact contextual quote from that
answer and one question linked only to its title. Do not repeat an existing
target or ask for details already present in the answer.
