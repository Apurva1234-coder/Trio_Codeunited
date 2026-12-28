from types import SimpleNamespace as Item

from app.services.post_response_questions import answered_repeats, duplicate_questions


def test_only_repeated_decisions_with_matching_format_are_removed():
    rows = [Item(id="r1", identity_key="delivery area", title="Delivery area",
                 category="delivery", review_state="clear"),
            Item(id="r2", identity_key="delivery fee", title="Delivery fee",
                 category="delivery", review_state="clear")]
    def question(id, target, text, intent, position):
        return Item(id=id, related_requirement_ids=[target], text=text, internal_intent=intent,
                    position=position, manually_reviewed=False, question_type="short_text", options=[])
    questions = [question("a", "r1", "Where is delivery available?", "area", 0),
                 question("b", "r1", "Where is delivery available?", "area", 1),
                 question("c", "r2", "What is the delivery fee?", "fee", 2)]
    assert [(a.id, b.id) for a, b in duplicate_questions(questions, rows)] == [("b", "a")]
    rows[0].review_state = "required"
    assert duplicate_questions(questions, rows) == []


def test_previously_answered_exact_question_is_reported():
    rows = [Item(id="r", conflicts=[], status="confirmed", review_state="clear")]
    questions = [Item(id="new", text="Which colors?", related_requirement_ids=["r"],
                      manually_reviewed=False),
                 Item(id="other", text="Which pages?", related_requirement_ids=["r"],
                      manually_reviewed=False)]
    pairs = answered_repeats(questions, rows, [{"id": "old", "text": "Which colors?"}],
                             [Item(question_id="old")])
    assert [(q.id, prior.id) for q, prior in pairs] == [("new", "old")]
