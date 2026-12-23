"""Evaluate registry-only, Gemini-only, and hybrid runs through persisted app state.

Run with ``uv run python scripts/evaluate_intelligence.py --live --limit 12``.
The initial Gemini result is reused for Gemini-only and hybrid approaches. Only the
hybrid live approach can request the bounded supplemental gap pass; baselines and
replays disable it. All approaches run through the normal analysis API and an isolated
SQLite database. This is a comparative harness, not a substitute for human review.
"""

import argparse
import asyncio
import json
import re
import sys
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app import main as api
from app.ai.provider import ProviderFailure, analyze_with_gemini_detailed
from app.authentication import get_current_user
from app.database import Base, get_db
from app.engines import requirement_identity
from app.models import (
    AnalysisRun,
    ArchitectureComponent,
    ClarificationQuestion,
    Project,
    ProjectCapability,
    ProjectGoal,
    ProjectMembership,
    ProjectRelationship,
    ProjectWorkflow,
    QuestionnaireDraft,
    Requirement,
    User,
)
from app.registries.service import (
    RegistryAugmentation,
    augment_analysis_candidate,
    canonical_domain_key,
)
from app.schemas import AnalysisCandidate

CORPUS = REPO_ROOT / "docs/evaluation/held_out_projects.json"
REPORT_DIR = REPO_ROOT / "docs/evaluation/results"
JARGON = {
    "oauth",
    "rbac",
    "database",
    "api",
    "cloud",
    "synchronization",
    "synchronisation",
    "latency",
    "webhook",
    "infrastructure",
    "authentication",
}
APPROACHES = ("Gemini-only", "Registry-only", "Hybrid")


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def matches_any(text: str, alternatives: list[str]) -> bool:
    folded = normalize(text)
    return any(normalize(item) in folded for item in alternatives)


def metric(covered: int, total: int) -> float | None:
    return round(covered / total, 3) if total else None


def candidate_summary(candidate: AnalysisCandidate) -> dict:
    # Preserve the complete validated provider candidate so replay includes
    # evidence, domains, goals, workflows, option values and dependencies.
    return candidate.model_dump(mode="json")


def canonical_component_identity(component: dict, case: dict) -> str:
    key = normalize(component.get("key", ""))
    text = normalize(
        " ".join(
            (component.get("key", ""), component.get("label", ""), component.get("description", ""))
        )
    )
    aliases = case.get("component_identity_aliases", {})
    for identity, alternatives in aliases.items():
        if any(normalize(alias) in text for alias in [identity, *alternatives]):
            return identity
    return key.replace(" ", "_")


def _db_override(factory):
    def override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    return override


def _registry_only_candidate(case: dict) -> AnalysisCandidate:
    return augment_analysis_candidate(
        AnalysisCandidate(project_type=case["domain"]), case["source"]
    ).candidate


def _collect_state(factory, project_id: str) -> dict:
    with factory() as db:
        latest_analysis = db.scalar(
            select(AnalysisRun)
            .where(AnalysisRun.project_id == project_id)
            .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
        )
        requirements = db.scalars(
            select(Requirement).where(Requirement.project_id == project_id)
        ).all()
        goals = db.scalars(select(ProjectGoal).where(ProjectGoal.project_id == project_id)).all()
        workflows = db.scalars(
            select(ProjectWorkflow).where(ProjectWorkflow.project_id == project_id)
        ).all()
        components = db.scalars(
            select(ArchitectureComponent).where(
                ArchitectureComponent.project_id == project_id,
                ArchitectureComponent.active.is_(True),
            )
        ).all()
        capabilities = db.scalars(
            select(ProjectCapability).where(ProjectCapability.project_id == project_id)
        ).all()
        component_by_id = {row.id: row for row in components}
        questions = db.scalars(
            select(ClarificationQuestion)
            .join(QuestionnaireDraft, ClarificationQuestion.draft_id == QuestionnaireDraft.id)
            .where(
                QuestionnaireDraft.project_id == project_id,
                ClarificationQuestion.active.is_(True),
            )
            .order_by(ClarificationQuestion.position)
        ).all()
        relationships = db.scalars(
            select(ProjectRelationship).where(
                ProjectRelationship.project_id == project_id,
                ProjectRelationship.active.is_(True),
            )
        ).all()
        dependency_pairs = []
        for edge in relationships:
            if (
                edge.source_type == edge.target_type == "component"
                and edge.relationship_type == "depends_on"
                and edge.source_id in component_by_id
                and edge.target_id in component_by_id
            ):
                prerequisite = component_by_id[edge.source_id]
                dependent = component_by_id[edge.target_id]
                dependency_pairs.append(
                    {
                    "prerequisite_key": prerequisite.component_key,
                    "prerequisite_label": prerequisite.label,
                    "dependent_key": dependent.component_key,
                    "dependent_label": dependent.label,
                    "relationship_type": edge.relationship_type,
                    }
                )
        return {
            "goals": [
                {
                    "description": row.description,
                    "status": row.status,
                    "review_state": row.review_state,
                    "evidence": row.evidence or [],
                }
                for row in goals
            ],
            "requirements": [
                {
                    "id": row.id,
                    "identity": row.identity_key or requirement_identity(row.title),
                    "title": row.title,
                    "description": row.description,
                    "status": row.status,
                    "applicability": row.applicability,
                    "disposition": row.disposition,
                    "review_state": row.review_state,
                    "origin": row.origin,
                    "kind": row.kind,
                    "canonical_value": row.canonical_value,
                    "evidence": row.evidence or [],
                }
                for row in requirements
            ],
            "workflows": [
                {
                    "identity": row.identity_key,
                    "actor": row.actor,
                    "goal": row.goal,
                    "trigger": row.trigger,
                    "preconditions": row.preconditions or [],
                    "required_information": row.required_information or [],
                    "steps": row.steps or [],
                    "expected_outcome": row.expected_outcome,
                    "alternatives": row.alternatives or [],
                    "failure_scenarios": row.failure_scenarios or [],
                    "business_rules": row.business_rules or [],
                    "state_transitions": row.state_transitions or [],
                    "recovery_paths": row.recovery_paths or [],
                    "acceptance_criteria": row.acceptance_criteria or [],
                    "related_requirement_ids": row.related_requirement_ids or [],
                    "evidence": row.evidence or [],
                    "review_state": row.review_state,
                }
                for row in workflows
            ],
            "components": [
                {
                    "id": row.id,
                    "key": row.component_key,
                    "label": row.label,
                    "description": row.description,
                    "category": row.category,
                    "status": row.status,
                    "provenance": row.provenance,
                    "evidence": row.evidence or [],
                    "active_requirement_ids": row.active_requirement_ids or [],
                    "review_issues": row.review_issues or [],
                }
                for row in components
            ],
            "capabilities": [
                {
                    "id": row.id,
                    "key": row.capability_key,
                    "label": row.label,
                    "description": row.description,
                    "review_state": row.review_state,
                    "active": row.active,
                    "provenance": row.provenance,
                    "requirement_ids": row.requirement_ids or [],
                    "evidence": row.evidence or [],
                }
                for row in capabilities
            ],
            "dependency_pairs": dependency_pairs,
            "questions": [
                {
                    "id": row.id,
                    "text": row.text,
                    "priority": row.priority,
                    "intent": row.internal_intent,
                    "requirement_ids": row.related_requirement_ids or [],
                    "question_type": row.question_type,
                    "options": row.options or [],
                }
                for row in questions
            ],
            "requirement_identity_by_id": {
                row.id: row.identity_key or requirement_identity(row.title) for row in requirements
            },
            "analysis_usage": {
                "input_tokens": latest_analysis.prompt_tokens if latest_analysis else 0,
                "output_tokens": latest_analysis.output_tokens if latest_analysis else 0,
                "latency_ms": latest_analysis.latency_ms if latest_analysis else 0,
                "gap_investigation": (
                    (latest_analysis.result or {}).get("gap_investigation", {})
                    if latest_analysis
                    else {}
                ),
            },
            "question_backlog": (
                (latest_analysis.result or {}).get("question_backlog", [])
                if latest_analysis
                else []
            ),
        }


def _score_final(case: dict, approach: str, state: dict, graph: dict, readiness: dict) -> dict:
    goal_text = " ".join(item["description"] for item in state.get("goals", []))
    expected_goals = case.get("expected_goal_terms", [])
    goal_coverage = metric(
        sum(matches_any(goal_text, alternatives) for alternatives in expected_goals),
        len(expected_goals),
    )
    requirement_text = " ".join(
        f"{item['title']} {item['description']} "
        + " ".join(evidence.get("quote", "") for evidence in item.get("evidence", []))
        for item in state["requirements"]
    )
    expected_requirements = case.get("expected_requirement_terms", [])
    requirement_coverage = metric(
        sum(matches_any(requirement_text, alternatives) for alternatives in expected_requirements),
        len(expected_requirements),
    )

    component_text = " ".join(
        f"{item['label']} {item['description']} {item['category']}" for item in state["components"]
    )
    expected_components = case.get("expected_component_terms", [])
    component_coverage = metric(
        sum(
            matches_any(component_text, term if isinstance(term, list) else [term])
            for term in expected_components
        ),
        len(expected_components),
    )

    capability_text = " ".join(
        f"{item['key']} {item['label']} {item['description']}"
        for item in state.get("capabilities", [])
        if item["active"] and item["review_state"] != "rejected"
    )
    expected_capabilities = case.get("expected_capability_terms", [])
    capability_coverage = metric(
        sum(matches_any(capability_text, alternatives) for alternatives in expected_capabilities),
        len(expected_capabilities),
    )

    final_question_text = " ".join(item["text"] for item in state["questions"])
    question_backlog = state.get("question_backlog", [])
    question_backlog_text = " ".join(item.get("text", "") for item in question_backlog)
    expected_questions = case.get("expected_question_terms", [])
    question_coverage = metric(
        sum(
            matches_any(final_question_text, term if isinstance(term, list) else [term])
            for term in expected_questions
        ),
        len(expected_questions),
    )
    backlog_question_coverage = metric(
        sum(
            matches_any(question_backlog_text, term if isinstance(term, list) else [term])
            for term in expected_questions
        ),
        len(expected_questions),
    )
    workflow_text = " ".join(
        " ".join(
            [
                item["actor"], item["trigger"],
                *item["required_information"], *item["steps"], *item["business_rules"],
            ]
        )
        for item in state.get("workflows", [])
    )
    expected_workflows = case.get("expected_workflow_terms", [])
    workflow_coverage = metric(
        sum(matches_any(workflow_text, alternatives) for alternatives in expected_workflows),
        len(expected_workflows),
    )
    question_words = re.findall(r"[A-Za-z]+", final_question_text.casefold())
    jargon_rate = metric(sum(word in JARGON for word in question_words), len(question_words))
    requirement_ids = {item["id"] for item in state["requirements"]}
    mapped_questions = sum(
        bool(set(item["requirement_ids"]).intersection(requirement_ids))
        for item in state["questions"]
    )

    component_identity_by_key = {
        item["key"]: canonical_component_identity(item, case) for item in state["components"]
    }
    actual_edges = {
        (
            component_identity_by_key[item["prerequisite_key"]],
            component_identity_by_key[item["dependent_key"]],
        )
        for item in state["dependency_pairs"]
    }
    expected_edges = set()
    for item in case.get("expected_dependency_pairs", []):
        if isinstance(item, dict):
            expected_edges.add((item["prerequisite_key"], item["dependent_key"]))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            expected_edges.add((str(item[0]), str(item[1])))
        else:
            raise ValueError("Expected dependency pairs must contain two canonical component keys.")
    correct_edges = actual_edges.intersection(expected_edges)
    dependency_precision = metric(len(correct_edges), len(actual_edges))
    dependency_recall = metric(len(correct_edges), len(expected_edges))

    forbidden = case.get("forbidden_assumptions", [])
    included_requirement_text = " ".join(
        f"{item['title']} {item['description']}" for item in state["requirements"]
        if item["status"] == "confirmed" and item["disposition"] == "included"
    )
    unsupported = [
        term for term in forbidden
        if any(matches_any(output, [term]) for output in (
            included_requirement_text, component_text, capability_text
        ))
    ]
    return {
        "approach": approach,
        "goal_coverage_proxy": goal_coverage,
        "persisted_goals": state.get("goals", []),
        "requirement_coverage_proxy": requirement_coverage,
        "persisted_requirement_count": len(state["requirements"]),
        "persisted_requirements": [
            {
                "identity": item["identity"],
                "title": item["title"],
                "description": item.get("description", ""),
                "status": item["status"],
                "applicability": item["applicability"],
                "disposition": item["disposition"],
                "review_state": item["review_state"],
                    "evidence": item.get("evidence", []),
            }
            for item in state["requirements"]
        ],
        "persisted_workflows": state.get("workflows", []),
        "persisted_component_count": len(state["components"]),
        "persisted_components": state["components"],
        "component_coverage_proxy": component_coverage,
        "persisted_capabilities": state.get("capabilities", []),
        "capability_coverage_proxy": capability_coverage,
        "canonical_component_identities": sorted(set(component_identity_by_key.values())),
        "final_question_coverage_proxy": question_coverage,
        "question_backlog_coverage_proxy": backlog_question_coverage,
        "workflow_coverage_proxy": workflow_coverage,
        "active_question_count": len(state["questions"]),
        "persisted_question_backlog_count": len(question_backlog),
        "persisted_question_backlog": [
            {
                "text": item.get("text", ""),
                "priority": item.get("priority", "medium"),
                "internal_intent": item.get("internal_intent", ""),
                "related_requirement_identities": sorted(
                    state["requirement_identity_by_id"].get(requirement_id, "unknown")
                    for requirement_id in item.get("related_requirement_ids", [])
                ),
            }
            for item in question_backlog
        ],
        "persisted_questions": [
            {
                "text": item["text"],
                "priority": item["priority"],
                "internal_intent": item["intent"],
                "question_type": item["question_type"],
                "options": item["options"],
                "related_requirement_identities": sorted(
                    state["requirement_identity_by_id"].get(requirement_id, "unknown")
                    for requirement_id in item["requirement_ids"]
                ),
            }
            for item in state["questions"]
        ],
        "questions_with_requirement_traceability": mapped_questions,
        "multiple_target_question_count": sum(
            len(set(item["requirement_ids"])) > 1 for item in state["questions"]
        ),
        "unmapped_question_count": len(state["questions"]) - mapped_questions,
        "client_question_jargon_rate": jargon_rate,
        "persisted_dependency_pairs": state["dependency_pairs"],
        "expected_dependency_pairs": sorted([list(pair) for pair in expected_edges]),
        "dependency_precision_proxy": dependency_precision,
        "dependency_recall_proxy": dependency_recall,
        "readiness": {
            "requirement_completeness": readiness["requirement_completeness"],
            "architecture_readiness": readiness["architecture_readiness"],
            "workflow_coverage": readiness["workflow_coverage"],
            "blocker_count": len(readiness["critical_blockers"]),
            "development_ready": readiness["development_ready"],
        },
        "forbidden_assumptions_detected": unsupported,
        "graph_component_node_count": sum(node["type"] == "component" for node in graph["nodes"]),
        "supplemental_usage": state.get("analysis_usage", {}),
    }


def _run_answer_adaptation(
    client: TestClient,
    factory,
    project_id: str,
    case: dict,
    state_before: dict,
    graph_before: dict,
    readiness_before: dict,
) -> dict:
    adaptation = case.get("answer_adaptation")
    if not adaptation:
        return {"status": "not_configured"}
    identity = adaptation["decision_identity"]
    requirement = next(
        (item for item in state_before["requirements"] if item["identity"] == identity), None
    )
    if not requirement:
        return {"status": "decision_not_discovered", "decision_identity": identity}
    related_questions = [
        item for item in state_before["questions"] if requirement["id"] in item["requirement_ids"]
    ]
    label_match = adaptation.get("answer_label_contains", "").casefold()
    question = next(
        (
            item
            for item in related_questions
            if any(
                option.get("value") == adaptation.get("answer_value")
                or (label_match and label_match in str(option.get("label", "")).casefold())
                for option in item["options"]
            )
        ),
        related_questions[0] if related_questions else None,
    )
    if not question:
        return {"status": "decision_not_asked", "decision_identity": identity}
    link = client.post(
        f"/api/v1/projects/{project_id}/questionnaire-links", json={"expires_in_days": 1}
    )
    if link.status_code != 201:
        return {"status": "publish_failed", "http_status": link.status_code}
    token = link.json()["url"].rstrip("/").split("/")[-1]
    public = client.get(f"/api/v1/public/questionnaires/{token}")
    if public.status_code != 200:
        return {"status": "public_read_failed", "http_status": public.status_code}
    public_question = next(
        (item for item in public.json()["questions"] if item["id"] == question["id"]), None
    )
    if public_question is None:
        return {"status": "question_missing_from_published_snapshot"}
    selected_option = next(
        (
            option
            for option in public_question["options"]
            if option.get("value") == adaptation.get("answer_value")
            or (label_match and label_match in str(option.get("label", "")).casefold())
        ),
        None,
    )
    if selected_option is None or not selected_option.get("value"):
        return {
            "status": "answer_not_an_allowed_option",
            "question_text": public_question["text"],
            "question_type": public_question["question_type"],
            "available_option_values": [
                option.get("value") for option in public_question["options"]
            ],
            "available_option_labels": [
                option.get("label") for option in public_question["options"]
            ],
            "related_question_count": len(related_questions),
        }
    answer_value = selected_option["value"]
    response = client.post(
        f"/api/v1/public/questionnaires/{token}/responses",
        headers={"Idempotency-Key": f"eval-{case['id']}-{identity}"},
        json={"answers": [{"question_id": question["id"], "value": answer_value}]},
    )
    if response.status_code != 200:
        return {"status": "submission_failed", "http_status": response.status_code}
    graph_after = client.get(f"/api/v1/projects/{project_id}/architecture").json()
    draft_after = client.get(f"/api/v1/projects/{project_id}/questionnaire-draft").json()
    readiness_after = client.get(f"/api/v1/projects/{project_id}/readiness").json()
    state_after = _collect_state(factory, project_id)
    before_requirement = next(
        item for item in state_before["requirements"] if item["id"] == requirement["id"]
    )
    after_requirement = next(
        item for item in state_after["requirements"] if item["id"] == requirement["id"]
    )
    before_blocker_count = sum(
        item.get("requirement_id") == requirement["id"] for item in graph_before.get("blockers", [])
    )
    after_blocker_count = sum(
        item.get("requirement_id") == requirement["id"] for item in graph_after.get("blockers", [])
    )
    after_identities = state_after["requirement_identity_by_id"]
    follow_up_identities = {
        after_identities.get(requirement_id)
        for item in draft_after.get("questions", [])
        for requirement_id in item.get("related_requirement_ids", [])
    }
    expected_follow_up = adaptation.get("expected_follow_up_identity")
    return {
        "status": "submitted",
        "decision_identity": identity,
        "answer_value": answer_value,
        "question_text": public_question["text"],
        "question_type": public_question["question_type"],
        "updated_requirement_count": response.json()["updated_requirement_count"],
        "requirement_status_before": before_requirement["status"],
        "requirement_status_after": after_requirement["status"],
        "requirement_canonical_value_after": after_requirement["canonical_value"],
        "decision_resolved": (
            after_requirement["status"] == "confirmed"
            and after_requirement["review_state"] == "clear"
            and after_requirement["canonical_value"]
            in adaptation.get(
                "expected_canonical_values", [adaptation.get("expected_canonical_value")]
            )
        ),
        "linked_blockers_before": before_blocker_count,
        "linked_blockers_after": after_blocker_count,
        "component_keys_before": sorted(item["key"] for item in state_before["components"]),
        "component_keys_after": sorted(item["key"] for item in state_after["components"]),
        "readiness_before": readiness_before["architecture_readiness"],
        "readiness_after": readiness_after["architecture_readiness"],
        "follow_up_questions": [item["text"] for item in draft_after["questions"]],
        "expected_follow_up_identity": expected_follow_up,
        "expected_follow_up_present": expected_follow_up in follow_up_identities
        if expected_follow_up
        else None,
    }


def _run_persisted_approach(
    case: dict,
    approach: str,
    candidate: AnalysisCandidate,
    *,
    include_supplemental_gap_pass: bool = True,
    quality_probe=None,
) -> dict:
    from app.registries.service import load_registries
    from app.services.architecture import resolve_project_architecture as actual_resolver

    load_registries()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        user = User(
            email=f"{case['id']}-{approach.lower()}@evaluation.invalid", password_hash="evaluation"
        )
        db.add(user)
        db.flush()
        project = Project(name=f"Evaluation: {case['id']} / {approach}")
        db.add(project)
        db.flush()
        db.add(ProjectMembership(project_id=project.id, user_id=user.id, role="owner"))
        db.commit()
        project_id = project.id
        evaluation_user = User(id=user.id, email=user.email, password_hash=user.password_hash)

    async def canned_analysis(_source_text):
        if approach == "Registry-only":
            selected = _registry_only_candidate(case)
            return selected, "registry-only", 0, 0, 0
        return candidate, "evaluation-candidate", 0, 0, 0

    replacements = [patch.object(api, "analyze_with_gemini", canned_analysis)]
    if approach == "Registry-only":
        # This offline benchmark deliberately exercises the registry without a
        # provider. Production analysis still requires a usable initial result.
        replacements.append(patch.object(api, "_has_verified_analysis", lambda *_args: True))
    if approach != "Hybrid" or not include_supplemental_gap_pass:
        async def no_supplemental_gap_pass(source_text, initial_candidate, project_context):
            return (
                initial_candidate,
                {"status": "disabled_for_comparison", "target_count": 0, "provider_requests": 0},
                0,
                0,
                0,
            )

        replacements.append(
            patch.object(api, "_run_targeted_gap_investigation", no_supplemental_gap_pass)
        )
    if approach == "Gemini-only":
        domain = canonical_domain_key(candidate.project_type)
        augmentation = RegistryAugmentation(
            candidate=candidate,
            domain_key=domain,
            domain_keys=(),
            capability_keys=(),
            review_items=(),
        )
        replacements.append(
            patch.object(api, "augment_analysis_candidate", lambda *_args, **_kwargs: augmentation)
        )

        def no_registry_resolver(*args, **kwargs):
            return actual_resolver(*args, **kwargs, include_registry_components=False)

        replacements.append(patch.object(api, "resolve_project_architecture", no_registry_resolver))

    old_db_override = api.app.dependency_overrides.get(get_db)
    old_auth_override = api.app.dependency_overrides.get(get_current_user)
    try:
        with ExitStack() as stack:
            for replacement in replacements:
                stack.enter_context(replacement)
            api.app.dependency_overrides[get_db] = _db_override(factory)
            api.app.dependency_overrides[get_current_user] = lambda: evaluation_user
            with TestClient(api.app) as client:
                created = client.post("/api/v1/projects", json={"name": f"{case['id']} {approach}"})
                if created.status_code != 201:
                    raise RuntimeError(
                        f"Project creation failed ({created.status_code}): {created.text}"
                    )
                project_id = created.json()["id"]
                analyzed = client.post(
                    f"/api/v1/projects/{project_id}/analyses",
                    json={"source_text": case["source"]},
                )
                if analyzed.status_code != 200:
                    raise RuntimeError(
                        f"Persisted analysis failed ({analyzed.status_code}): {analyzed.text}"
                    )
                graph = client.get(f"/api/v1/projects/{project_id}/architecture").json()
                readiness = client.get(f"/api/v1/projects/{project_id}/readiness").json()
                state = _collect_state(factory, project_id)
                scored = _score_final(case, approach, state, graph, readiness)
                if quality_probe:
                    scored["quality_probe"] = quality_probe(client, project_id, graph, readiness)
                scored["persisted_brief"] = analyzed.json().get("brief", {})
                scored["answer_adaptation"] = _run_answer_adaptation(
                    client, factory, project_id, case, state, graph, readiness
                )
                return scored
    finally:
        if old_db_override is None:
            api.app.dependency_overrides.pop(get_db, None)
        else:
            api.app.dependency_overrides[get_db] = old_db_override
        if old_auth_override is None:
            api.app.dependency_overrides.pop(get_current_user, None)
        else:
            api.app.dependency_overrides[get_current_user] = old_auth_override
        Base.metadata.drop_all(engine)
        engine.dispose()


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live", action="store_true", help="Call the configured Lite Gemini model once per case."
    )
    parser.add_argument(
        "--replay",
        type=Path,
        help="Replay saved Gemini candidates through the current persistence pipeline without provider calls.",
    )
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--development", action="store_true", help="Mark cases used during prompt development; these are not held-out results.")
    parser.add_argument(
        "--corpus",
        type=Path,
        default=CORPUS,
        help="Evaluation case JSON file. Use a separate file for held-out cases.",
    )
    args = parser.parse_args()
    if args.live == bool(args.replay):
        parser.error("Pass exactly one of --live or --replay.")
    corpus_path = args.corpus.resolve()
    corpus = json.loads(corpus_path.read_text())
    cases = corpus[: max(1, min(args.limit, len(corpus)))]
    replay_records = {}
    if args.replay:
        replay_records = {
            item["id"]: item for item in json.loads(args.replay.read_text()).get("results", [])
        }
    results = []
    for case in cases:
        record = {
            "id": case["id"],
            "category": case["category"],
            "model": None,
            "latency_ms": None,
            "input_tokens": None,
            "output_tokens": None,
            "error": None,
            "approaches": [],
        }
        try:
            if args.live:
                started = perf_counter()
                (
                    candidate,
                    model_id,
                    input_tokens,
                    output_tokens,
                    latency_ms,
                    provider_requests,
                ) = await analyze_with_gemini_detailed(case["source"])
                record.update(
                    {
                    "model": model_id,
                        "latency_ms": latency_ms
                        if latency_ms is not None
                        else round((perf_counter() - started) * 1000),
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                        "provider_requests": provider_requests,
                    }
                )
            else:
                prior = replay_records.get(case["id"])
                if not prior or not prior.get("gemini_candidate"):
                    raise ValueError(
                        f"No saved Gemini candidate exists for {case['id']} in the replay file."
                    )
                candidate_data = prior["gemini_candidate"]
                # Accept the earlier lossy report format for historical runs.
                # New reports store the full Pydantic candidate and need no
                # evidence reconstruction from post-persistence components.
                if "architecture_components" not in candidate_data:
                    candidate_data["architecture_components"] = candidate_data.pop("components", [])
                    for item in candidate_data.get("requirements", []):
                        if "evidence_quotes" in item:
                            item["evidence"] = [
                                {"quote": quote} for quote in item.pop("evidence_quotes")
                            ]
                candidate = AnalysisCandidate.model_validate(candidate_data)
                record.update(
                    {
                    "model": prior.get("model"),
                    "latency_ms": prior.get("latency_ms"),
                    "input_tokens": prior.get("input_tokens"),
                    "output_tokens": prior.get("output_tokens"),
                    "replayed_from": str(args.replay),
                    }
                )
            record["gemini_candidate"] = candidate_summary(candidate)
            for approach in APPROACHES:
                record["approaches"].append(
                    _run_persisted_approach(
                        case,
                        approach,
                        candidate,
                        include_supplemental_gap_pass=args.live,
                    )
                )
        except Exception as exc:  # noqa: BLE001 - retain a complete per-case failure record
            record["error"] = f"{type(exc).__name__}: {exc}"
            if isinstance(exc, ProviderFailure):
                record["provider_requests"] = exc.attempts
        results.append(record)
        print(
            json.dumps(
                {"id": case["id"], "model": record["model"], "error": record["error"]},
                ensure_ascii=False,
            )
        )

    successful = [item for item in results if item["error"] is None]
    supplemental_usage = [
        approach.get("supplemental_usage", {})
        for item in successful
        for approach in item["approaches"]
    ]
    supplemental_requests = sum(
        usage.get("gap_investigation", {}).get("provider_requests", 0)
        for usage in supplemental_usage
    ) if args.live else 0
    supplemental_input_tokens = sum(
        usage.get("input_tokens", 0) for usage in supplemental_usage
    ) if args.live else 0
    supplemental_output_tokens = sum(
        usage.get("output_tokens", 0) for usage in supplemental_usage
    ) if args.live else 0
    supplemental_latency = sum(
        usage.get("latency_ms", 0) for usage in supplemental_usage
    ) if args.live else 0
    initial_requests = sum(item.get("provider_requests", 0) for item in results) if args.live else 0
    recorded_replay_input = sum(item.get("input_tokens", 0) or 0 for item in successful)
    recorded_replay_output = sum(item.get("output_tokens", 0) or 0 for item in successful)
    totals = {
        "provider_calls": initial_requests + supplemental_requests,
        "initial_analysis_provider_requests": initial_requests,
        "supplemental_provider_requests": supplemental_requests,
        "evaluation_case_failures": sum(item["error"] is not None for item in results),
        "mean_latency_ms": round(
            (
                sum(item["latency_ms"] or 0 for item in successful)
                + supplemental_latency
            ) / len(successful)
        )
        if successful and args.live
        else None,
        "input_tokens": (
            sum(item["input_tokens"] or 0 for item in successful) + supplemental_input_tokens
            if args.live
            else 0
        ),
        "output_tokens": (
            sum(item["output_tokens"] or 0 for item in successful) + supplemental_output_tokens
            if args.live
            else 0
        ),
        "replayed_candidate_input_tokens": recorded_replay_input if args.replay else 0,
        "replayed_candidate_output_tokens": recorded_replay_output if args.replay else 0,
        "approach_runs": sum(len(item["approaches"]) for item in successful),
        "cache_effectiveness": "Not measured; each approach uses one isolated project and immutable source analysis cache.",
        "human_review": "Pending. Coverage values are term-level proxies over final persisted outputs; dependencies use persisted canonical component keys and relationship direction.",
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"run-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    report_path.write_text(
        json.dumps(
            {
        "run_at_utc": datetime.now(UTC).isoformat(),
                "dataset": (
                    str(corpus_path.relative_to(REPO_ROOT))
                    if corpus_path.is_relative_to(REPO_ROOT)
                    else str(corpus_path)
                ),
        "held_out": not args.development,
        "harness_version": api.HARNESS_VERSION,
        "model": next((item["model"] for item in results if item["model"]), None),
        "protocol": {
            "Gemini-only": "Raw Gemini candidate; registry requirement augmentation, registry components, and the backend-guided supplemental gap pass are disabled; candidate validation and persistence still run.",
            "Registry-only": "No model response; domain templates and deterministic source matching feed the persistence, architecture, readiness, and questionnaire pipeline; the supplemental gap pass is disabled.",
            "Hybrid": "Raw Gemini candidate plus reviewed registry augmentation and registry architecture. The bounded supplemental gap pass runs only for live evaluations; replay does not call a provider.",
            "final_outputs": "Scoring reads persisted requirement/component/question records and graph edges after the complete analysis endpoint, not intermediate model candidates.",
        },
        "replayed_from": str(args.replay) if args.replay else None,
        "totals": totals,
        "results": results,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    print(json.dumps({"report": str(report_path), **totals}))
    return 0 if totals["evaluation_case_failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
