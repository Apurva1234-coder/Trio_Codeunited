from types import SimpleNamespace

from app.services.readiness_scores import readiness_scores


def requirement(key, status="confirmed", importance="medium", **changes):
    values = {"id": key, "title": key, "status": status, "importance": importance,
              "review_state": "clear", "applicability": "applicable",
              "disposition": "included", "origin": "developer"}
    return SimpleNamespace(**(values | changes))


def module(key, ids=(), status="ready_to_develop", review="approved", **changes):
    return {"id": key, "label": key, "type": "component", "source_requirement_ids": list(ids),
            "readiness_status": status, "review_status": review} | changes


def test_weighted_scores_and_review():
    graph = {"nodes": [module("a", ["one", "two"], review="proposed"),
                       module("b", ["one"])], "blockers": []}
    result = readiness_scores(graph, [requirement("one", importance="high"),
                                      requirement("two", status="unclear", importance="low")])
    assert [item["score"] for item in result["modules"]] == [37.5, 100.0]
    assert result["overall"] == 68.8
    assert len(result["modules"][0]["reasons"]) == 2


def test_blocked_unassessed_and_rejected():
    graph = {"nodes": [module("blocked", status="blocked"), module("empty", status="unassessed"),
                       module("rejected", review="rejected")],
             "blockers": [{"component_id": "blocked", "explanation": "Prerequisite pending"}]}
    result = readiness_scores(graph, [])
    assert result["overall"] == 0
    assert result["assessed_count"] == 1
    assert result["module_count"] == 2
    assert result["modules"][1]["score"] is None
    assert "Prerequisite pending" in result["modules"][0]["reasons"]


def test_empty_and_missing_evidence_do_not_score_ready():
    assert readiness_scores({"nodes": [], "blockers": []}, [])["overall"] is None
    result = readiness_scores({"nodes": [module("a", ["missing"])], "blockers": []}, [])
    assert result["modules"][0]["score"] is None


def test_inferred_conflicting_and_optional_relationships():
    graph = {"nodes": [module("a", ["inferred", "conflict", "clear"])],
             "edges": [{"type": "optional_depends_on"}], "blockers": []}
    result = readiness_scores(graph, [requirement("inferred", origin="inferred"),
                                      requirement("conflict", review_state="required"),
                                      requirement("clear")])
    assert result["overall"] == 33.3
