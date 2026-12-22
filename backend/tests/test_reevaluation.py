from app.services.reevaluation import assessment_changes


def test_assessment_changes_tracks_resolved_and_new_blockers():
    before = {
        "overall": 0, "modules": {"m": {"score": 0}},
        "requirements": {"r": {"status": "unclear"}},
        "blockers": {"old": {"explanation": "Pending"}, "stay": {"explanation": "Other"}},
        "components": {"m": {"status": "blocked"}}, "edges": {},
    }
    after = {
        "overall": 50, "modules": {"m": {"score": 50}},
        "requirements": {"r": {"status": "confirmed"}},
        "blockers": {"stay": {"explanation": "Other"}, "new": {"explanation": "New issue"}},
        "components": {"m": {"status": "awaiting_developer_review"}}, "edges": {"e": {"id": "e"}},
    }
    result = assessment_changes(before, after)
    assert result["previous_readiness"] == 0
    assert result["updated_readiness"] == 50
    assert result["resolved_blockers"] == [{"explanation": "Pending"}]
    assert result["new_blockers"] == [{"explanation": "New issue"}]
    assert len(result["current_blockers"]) == 2
    assert result["requirements"][0]["after"]["status"] == "confirmed"
    assert result["relationships"][0]["id"] == "e"
    assert not assessment_changes(after, after)["modules"]
