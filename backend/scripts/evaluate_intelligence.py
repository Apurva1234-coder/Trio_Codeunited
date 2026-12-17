"""Run the held-out synthetic corpus against the configured Lite Gemini model."""

import argparse
import asyncio
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.provider import analyze_with_gemini
from app.engines import requirement_identity, verify_requirements
from app.registries import (
    COMPONENT_REGISTRY,
    augment_analysis_candidate,
    canonical_domain_key,
    capabilities_for_requirements,
)
from app.schemas import AnalysisCandidate
from app.services.architecture import verify_architecture_candidates

CORPUS = REPO_ROOT / "docs/evaluation/held_out_projects.json"
REPORT_DIR = REPO_ROOT / "docs/evaluation/results"
JARGON = {
    "oauth", "rbac", "database", "api", "cloud", "synchronization",
    "synchronisation", "latency", "webhook", "infrastructure", "authentication",
}


def matches_any(text: str, alternatives: list[str]) -> bool:
    folded = re.sub(r"[^a-z0-9]+", " ", text.casefold())
    return any(re.sub(r"[^a-z0-9]+", " ", item.casefold()) in folded for item in alternatives)


def discover_components(domain: str, capability_keys: set[str]) -> list[dict]:
    return [
        item.model_dump(mode="json")
        for item in COMPONENT_REGISTRY.components
        if domain in item.trigger_domains or capability_keys.intersection(item.trigger_capabilities)
    ]


def score_case(case: dict, candidate: AnalysisCandidate, source_id: str, approach: str) -> dict:
    mapping = {requirement_identity(item.title): requirement_identity(item.title) for item in candidate.requirements}
    verified_requirements, review = verify_requirements(candidate, source_id, case["source"])
    verified_titles = [" ".join((item["title"], item["description"])) for item in verified_requirements]
    raw_titles = [f"{item.title} {item.description}" for item in candidate.requirements]
    expected = case["expected_requirement_terms"]
    requirement_source = raw_titles if approach == "Gemini-only" else verified_titles
    requirement_recall = (
        sum(matches_any(" ".join(requirement_source), alternatives) for alternatives in expected) / len(expected)
        if expected else 1.0
    )
    forbidden_mentions = [
        term for term in case["forbidden_assumptions"]
        if matches_any(" ".join(raw_titles), [term]) and not matches_any(case["source"], [term])
    ]
    citations = [
        evidence.quote.strip()
        for item in candidate.requirements if item.status.value != "missing"
        for evidence in item.evidence if evidence.quote.strip()
    ]
    evidence_accuracy = sum(quote in case["source"] for quote in citations) / len(citations) if citations else None
    active_capabilities = capabilities_for_requirements([
        {"title": item.title, "description": item.description, "category": item.category,
         "status": item.status.value, "disposition": item.disposition,
         "evidence": [{"quote": evidence.quote} for evidence in item.evidence]}
        for item in candidate.requirements if item.status.value != "missing"
    ])
    registry_components = discover_components(canonical_domain_key(candidate.project_type), active_capabilities)
    component_text = " ".join(
        [f"{item.label} {item.description}" for item in candidate.architecture_components]
        + [f"{item['label']} {item['description']}" for item in registry_components]
    )
    component_relevance = (
        sum(matches_any(component_text, [term]) for term in case["expected_component_terms"])
        / len(case["expected_component_terms"])
        if case["expected_component_terms"] else None
    )
    question_text = " ".join(item.text for item in candidate.questions)
    question_coverage = (
        sum(matches_any(question_text, [term]) for term in case["expected_question_terms"])
        / len(case["expected_question_terms"])
        if case["expected_question_terms"] else None
    )
    question_words = re.findall(r"[A-Za-z]+", question_text.casefold())
    jargon_rate = sum(word in JARGON for word in question_words) / len(question_words) if question_words else None
    evidence_map = {identity: identity for identity in mapping.values()}
    _, component_review = verify_architecture_candidates(
        candidate, source_id, case["source"], evidence_map
    )
    dependency_review_rate = (
        len(component_review) / max(1, sum(len(item.dependencies) for item in candidate.architecture_components))
    ) if candidate.architecture_components else None
    predicted_dependencies = []
    candidate_labels = {item.key: f"{item.label} {item.description}" for item in candidate.architecture_components}
    for item in candidate.architecture_components:
        for dependency in item.dependencies:
            predicted_dependencies.append((candidate_labels.get(dependency.component_key, dependency.component_key), candidate_labels[item.key]))
    for component in registry_components:
        for prerequisite in component.get("depends_on", []):
            target = next((item for item in registry_components if item["key"] == prerequisite), None)
            if target:
                predicted_dependencies.append((f"{target['label']} {target['description']}", f"{component['label']} {component['description']}"))
    expected_pairs = case.get("expected_dependency_pairs", [])
    dependency_accuracy = (
        sum(any(matches_any(source, [left]) and matches_any(target, [right]) for source, target in predicted_dependencies)
            for left, right in expected_pairs) / len(expected_pairs)
        if expected_pairs else None
    )
    return {
        "approach": approach,
        "requirement_coverage_proxy": round(requirement_recall, 3),
        "unsupported_assumptions_detected": forbidden_mentions,
        "unsupported_assumption_count": len(forbidden_mentions),
        "evidence_exact_match_accuracy": round(evidence_accuracy, 3) if evidence_accuracy is not None else None,
        "component_relevance_proxy": round(component_relevance, 3) if component_relevance is not None else None,
        "question_coverage_proxy": round(question_coverage, 3) if question_coverage is not None else None,
        "client_question_jargon_rate": round(jargon_rate, 3) if jargon_rate is not None else None,
        "dependency_review_rate": round(dependency_review_rate, 3) if dependency_review_rate is not None else None,
        "expected_dependency_coverage_proxy": round(dependency_accuracy, 3) if dependency_accuracy is not None else None,
        "verified_requirement_count": len(verified_requirements),
        "candidate_component_count": len(candidate.architecture_components),
        "review_item_count": len(review) + len(component_review),
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Call the configured Gemini model.")
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to execute provider calls; offline evaluations are not semantic scores.")
    cases = json.loads(CORPUS.read_text())[: max(1, min(args.limit, 12))]
    results = []
    for case in cases:
        record = {"id": case["id"], "category": case["category"], "model": None, "latency_ms": None,
                  "input_tokens": None, "output_tokens": None, "error": None, "approaches": []}
        try:
            candidate, model_id, input_tokens, output_tokens, latency_ms = await analyze_with_gemini(case["source"])
            record.update({"model": model_id, "latency_ms": latency_ms,
                           "input_tokens": input_tokens, "output_tokens": output_tokens})
            registry = augment_analysis_candidate(
                AnalysisCandidate(project_type=case["domain"]), case["source"]
            ).candidate
            hybrid = augment_analysis_candidate(candidate, case["source"]).candidate
            record["approaches"] = [
                score_case(case, candidate, f"{case['id']}-gemini", "Gemini-only"),
                score_case(case, registry, f"{case['id']}-registry", "Registry-only"),
                score_case(case, hybrid, f"{case['id']}-hybrid", "Hybrid"),
            ]
        except Exception as exc:  # noqa: BLE001 - each failed case must be recorded in the evaluation report
            record["error"] = f"{type(exc).__name__}: {exc}"
        results.append(record)
        print(json.dumps({"id": record["id"], "model": record["model"], "latency_ms": record["latency_ms"],
                          "error": record["error"]}, ensure_ascii=False))

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"run-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    report_path.write_text(json.dumps({
        "run_at_utc": datetime.now(UTC).isoformat(),
        "dataset": str(CORPUS.relative_to(REPO_ROOT)),
        "held_out": True,
        "model": next((item["model"] for item in results if item["model"]), None),
        "live_api_call_count": sum(item["model"] is not None for item in results),
        "cache_effectiveness": "Not measured: this runner calls the provider directly and bypasses application cache.",
        "human_review": "Pending; automatic metrics are lexical proxies and are not semantic ground truth.",
        "results": results,
    }, indent=2, ensure_ascii=False) + "\n")
    failed = sum(item["error"] is not None for item in results)
    print(json.dumps({"report": str(report_path), "cases": len(results), "provider_failures": failed}))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
