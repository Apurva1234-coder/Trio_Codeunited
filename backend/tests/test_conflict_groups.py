from types import SimpleNamespace

from app.services.conflict_groups import group_conflicts, group_value


def pair(cid, incoming_offset=20, value=None, owner="client"):
    details = {
        "previous_text": "Budget is 100.",
        "incoming_text": "Budget is 75.",
        "previous_evidence": [{"source_id": "old", "start_offset": 0, "end_offset": 14,
                               "quote": "Budget is 100.", "verified": True}],
        "incoming_evidence": [{"source_id": "new", "start_offset": incoming_offset,
                               "end_offset": incoming_offset + 13, "quote": "Budget is 75.", "verified": True}],
        "incoming_value": value,
    }
    return (SimpleNamespace(id=cid, resolution_status="open", review_details=details),
            SimpleNamespace(id=cid, decision_owner=owner))


def test_only_matching_evidence_and_compatible_values_are_grouped():
    groups = group_conflicts([pair("a"), pair("b", value=75), pair("c", value=80),
                              pair("d", incoming_offset=30), pair("e", owner="developer")])
    assert [[c.id for c, _ in group] for group in groups] == [["a", "b"], ["c"], ["d"], ["e"]]
    assert group_value(groups[0], "incoming_value") == 75


def test_unverified_evidence_is_never_grouped():
    first, second = pair("a"), pair("b")
    first[0].review_details["incoming_evidence"][0]["verified"] = False
    assert len(group_conflicts([first, second])) == 2
