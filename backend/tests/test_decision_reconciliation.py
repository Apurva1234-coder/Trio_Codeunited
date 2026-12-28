"""Offline integration coverage for evidence-backed cross-source decisions."""
import asyncio

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import build_questions, verify_requirements
from app.models import Project, RequirementConflict, Source
from app.schemas import AnalysisCandidate
from app.services import decision_intelligence
from app.services.decision_review import reconcile_reviewed_requirements


def test_eight_explicit_decisions_preserve_both_sources(monkeypatch):
    pairs = [
        ("Registration", "Guest checkout", "Registration is mandatory.", "Guest checkout is allowed."),
        ("Payment methods", "Checkout payment", "Online payments are required.", "Cash on delivery is the only payment method."),
        ("Delivery radius", "Delivery distance", "Delivery is limited to 5 km.", "Delivery is limited to 15 km."),
        ("Email notifications", "WhatsApp alerts", "Email notifications are required.", "WhatsApp is the only notification channel."),
        ("Product reviews", "Review policy", "Product reviews are supported.", "Product reviews are prohibited."),
        ("Database choice", "Database technology", "PostgreSQL is the database.", "MySQL is the database."),
        ("Project budget", "Budget limit", "The budget is ₹1,00,000.", "The budget is ₹75,000."),
        ("Project deadline", "Delivery schedule", "The deadline is six weeks.", "The deadline is four weeks."),
    ]
    new_titles = {b: (a, old, new) for a, b, old, new in pairs}

    async def semantic_provider(instruction, payload, schema):
        if schema is not decision_intelligence.MatchResult:
            return schema.model_validate({})
        matches = []
        for incoming in payload["incoming"]:
            title = incoming["title"]
            for old in payload["existing"]:
                pair = new_titles.get(title)
                if pair and old["title"] == pair[0]:
                    matches.append({"candidate_index": incoming["index"], "requirement_id": old["id"],
                        "relation": "conflict", "previous_quote": pair[1], "incoming_quote": pair[2],
                        "reason": "The two explicit choices are incompatible."})
                elif title == old["title"] == "Admin reports":
                    matches.append({"candidate_index": incoming["index"], "requirement_id": old["id"],
                        "relation": "duplicate", "previous_quote": "Admins can view reports.",
                        "incoming_quote": "Admins can view reports.", "reason": "Same requirement."})
        return schema.model_validate({"matches": matches})

    monkeypatch.setattr(decision_intelligence, "generate_intelligence_json", semantic_provider)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        project = Project(name="Conflict integration")
        db.add(project)
        db.flush()

        def add_source(items, digest):
            text = "\n".join(quote for _, quote in items)
            source = Source(project_id=project.id, original_text=text, content_hash=digest)
            db.add(source)
            db.flush()
            candidate = AnalysisCandidate.model_validate({"requirements": [
                {"title": title, "status": "confirmed", "evidence": [{"quote": quote}]}
                for title, quote in items]})
            accepted, _ = verify_requirements(candidate, source.id, text)
            return source, accepted

        first, initial = add_source([(a, old) for a, _, old, _ in pairs] +
                                    [("Admin reports", "Admins can view reports.")], "first")
        rows, _, _ = reconcile_reviewed_requirements(db, project, first, initial)
        db.flush()
        second, incoming = add_source([(b, new) for _, b, _, new in pairs] +
            [("Admin reports", "Admins can view reports."), ("Wishlist", "Customers can save a wishlist.")], "second")
        matches = asyncio.run(decision_intelligence.match_decisions(rows, incoming))
        rows, _, _ = reconcile_reviewed_requirements(db, project, second, incoming, matches)
        db.flush()
        conflicts = db.scalars(select(RequirementConflict)).all()
        assert len(conflicts) == 8
        for conflict in conflicts:
            details = conflict.review_details
            for side, source in (("previous_evidence", first), ("incoming_evidence", second)):
                evidence = details[side][0]
                assert evidence["source_id"] == source.id
                assert source.original_text[evidence["start_offset"]:evidence["end_offset"]] == evidence["quote"]
            assert details["previous_text"] in first.original_text
            assert details["incoming_text"] in second.original_text
        assert not any(c.requirement.title == "Admin reports" for c in conflicts)
        assert any(r.title == "Wishlist" and r.status == "confirmed" for r in rows)
    engine.dispose()


def test_question_fallback_requires_a_specific_unresolved_decision():
    rows = [{"id": "a", "identity_key": "payment failure", "title": "Payment failure",
             "description": "Determine what customers see when payment fails.", "kind": "decision",
             "status": "missing", "disposition": "included", "importance": "high"},
            {"id": "b", "identity_key": "budget", "title": "Budget", "description": "",
             "kind": "decision", "status": "confirmed", "disposition": "included"}]
    questions = build_questions(AnalysisCandidate(), rows)
    assert len(questions) == 1
    assert questions[0]["related_requirement_ids"] == ["a"]
