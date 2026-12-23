from types import SimpleNamespace as Record

from app.registries.schemas import CapabilityRequirementSlot
from app.services.blocker_intelligence import blocker_projection
from app.services.dependency_intelligence import hard_adjacency
from app.services.trace_projection import trace_entities


def decision(key, status="missing", owner="client", applicability="applicable"):
    return Record(id=key, identity_key=key, title=key, kind="decision", status=status,
                  applicability=applicability, disposition="included" if status == "confirmed" else "uncertain",
                  review_state="clear", importance="high", decision_owner=owner, evidence=[],
                  active_parent_capability_keys=["feature"], parent_capability_keys=["feature"])


def component(key, applicability="applicable"):
    return Record(id=key, component_key=key, label=key, active=True, status="approved",
                  applicability=applicability, active_requirement_ids=[], review_issues=[], evidence=[])


def edge(a, b, kind):
    return {"source_type": "component", "source_id": a, "target_type": "component",
            "target_id": b, "relationship_type": kind}


def project(rows, components, edges=()):
    slot = lambda key: CapabilityRequirementSlot(key=key, identity=key, title=key,
                                                  blocking_activity=f"Finalize {key} behavior")
    definitions = {"feature": [slot(r.id) for r in rows],
                   ("component", "a"): Record(trigger_capabilities=["feature"]),
                   ("targets", "feature"): []}
    caps = [Record(capability_key="feature", active=True, review_state="clear")]
    return blocker_projection("project", 7, rows, components, caps, definitions, edges,
                              {r.id: [{"id": f"q-{r.id}", "text": "Choose a value"}] for r in rows})


def test_roots_are_stable_scoped_and_only_hard_edges_propagate():
    rows = [decision("first"), decision("second", owner="developer")]
    components = [component(key) for key in ("a", "b", "c", "reader")]
    edges = [edge("a", "b", "depends_on"), edge("b", "c", "requires"),
             edge("a", "reader", "reads_from"), edge("c", "a", "communicates_with")]
    roots, paths, states = project(rows, components, edges)
    assert len(roots) == 2
    assert all(r["project_revision"] == 7 for r in roots)
    assert {p["component_id"] for p in paths} == {"a", "b", "c"}
    assert states == {"a": "awaiting_clarification", "b": "blocked", "c": "blocked"}
    assert next(p for p in paths if p["component_id"] == "c")["dependency_path"] == ["a", "b", "c"]
    assert next(r for r in roots if r["owner"] == "developer")["questions"] == []
    rows[0].status, rows[0].disposition = "confirmed", "included"
    rows[0].evidence = [{"quote": "First choice", "verified": True}]
    updated, paths, _ = project(rows, components, edges)
    assert {r["id"] for r in updated} == {r["id"] for r in roots}
    assert next(r for r in updated if r["requirement_id"] == "first")["state"] == "resolved"
    assert {p["requirement_id"] for p in paths} == {"second"}


def test_conditional_and_incomplete_decisions_do_not_resolve_or_propagate():
    row = decision("choice", status="unclear", applicability="conditional")
    roots, paths, states = project([row], [component("a"), component("b")], [edge("a", "b", "depends_on")])
    assert roots[0]["state"] == "conditional"
    assert not paths and not states
    row.applicability = "applicable"
    roots, paths, _ = project([row], [component("a"), component("b")], [edge("a", "b", "depends_on")])
    assert roots[0]["state"] == "active"
    assert len(paths) == 2
    row.status, row.disposition = "confirmed", "included"
    row.evidence = [{"quote": "Ambiguous", "verified": False}]
    roots, paths, _ = project([row], [component("a"), component("b")])
    assert roots[0]["state"] == "active" and paths
    row.evidence = [{"quote": "Chosen", "verified": True}]
    roots, paths, _ = project([row], [component("a"), component("b")])
    assert roots[0]["state"] == "resolved" and not paths


def test_missing_information_without_a_policy_is_not_a_blocker():
    row = decision("planning")
    row.kind = "requirement"
    roots, paths, states = project([row], [component("a")])
    assert not roots and not paths and not states


def test_conditional_edges_require_explicit_applicable_hard_evidence():
    conditional = edge("a", "b", "conditional_on")
    conditional["dependency_details"] = {"kind": "conditional", "applicability": "applicable"}
    assert not hard_adjacency([conditional], {"a", "b"})
    conditional["dependency_details"]["kind"] = "hard"
    assert hard_adjacency([conditional], {"a", "b"})["a"] == {"b"}
    conditional["dependency_details"]["applicability"] = "conditional"
    assert not hard_adjacency([conditional], {"a", "b"})


def test_unassessed_prerequisite_only_blocks_through_hard_edges():
    a, b = component("a"), component("b")
    a.status = "proposed"
    roots, paths, states = project([], [a, b], [edge("a", "b", "communicates_with")])
    assert not roots and not paths and not states
    roots, paths, states = project([], [a, b], [edge("a", "b", "depends_on")])
    assert len(roots) == 1 and states == {"b": "blocked"}
    assert [path["component_id"] for path in paths] == ["b"]


def test_legacy_decisions_recover_only_unique_active_capability_matches():
    row = decision("choice")
    row.active_parent_capability_keys = []
    row.parent_capability_keys = []
    slot = CapabilityRequirementSlot(key="choice", identity="choice", title="Choice",
                                     blocking_activity="Finalize choice behavior")
    caps = [Record(capability_key="feature", active=True, review_state="clear")]
    definitions = {
        "feature": [slot], "other": [slot],
        ("component", "a"): Record(trigger_capabilities=["feature"]),
    }
    roots, paths, states = blocker_projection("project", 2, [row], [component("a")], caps, definitions, [], {})
    assert len(roots) == 1 and states == {"a": "awaiting_clarification"}
    assert len(paths) == 1
    caps.append(Record(capability_key="other", active=True, review_state="clear"))
    assert not blocker_projection("project", 2, [row], [component("a")], caps, definitions, [], {})[0]
    row.parent_capability_keys = ["inactive"]
    caps.pop()
    assert not blocker_projection("project", 2, [row], [component("a")], caps, definitions, [], {})[0]


def test_trace_projection_uses_stable_ids_and_links_questions_evidence_and_roots():
    row = decision("choice")
    row.evidence = [{"source_id": "source", "quote": "Choose", "verified": True}]
    question = Record(id="question", text="Choose?", related_requirement_ids=["choice", "unknown"])
    roots, _, _ = project([row], [component("a")])
    nodes, edges = trace_entities("project", [row], [question], roots)
    assert {n["type"] for n in nodes} == {"evidence", "question", "blocker"}
    assert {e["type"] for e in edges} == {"supports", "clarifies", "originates", "blocks"}
    assert trace_entities("project", [row], [question], roots) == (nodes, edges)


def test_scope_review_and_cycles_recalculate_without_duplicate_impacts():
    row = decision("choice")
    a, b = component("a"), component("b")
    support = decision("support", status="confirmed")
    support.kind = "requirement"
    a.active_requirement_ids = b.active_requirement_ids = [support.id]
    cap = Record(capability_key="feature", active=True, review_state="clear")
    definitions = {
        "feature": [CapabilityRequirementSlot(key="choice", identity="choice", title="Choice",
                                             blocking_activity="Finalize choice behavior")],
        ("component", "a"): Record(trigger_capabilities=["feature"]),
    }
    edges = [edge("a", "b", "depends_on"), edge("b", "a", "requires")]

    def evaluate():
        return blocker_projection("project", 8, [row, support], [a, b], [cap], definitions, edges, {})

    roots, paths, _ = evaluate()
    assert len(roots) == 1 and len(paths) == 2
    assert len({p["component_id"] for p in paths}) == 2
    a.status = "rejected"
    assert not evaluate()[0]
    a.status = "approved"
    assert evaluate()[0][0]["id"] == roots[0]["id"]
    cap.active = False
    assert not evaluate()[0]
    cap.active = True
    row.applicability = "not_applicable"
    assert evaluate()[0][0]["state"] == "resolved"
