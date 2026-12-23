"""Run a reviewable deterministic architecture rubric through the real API.

Synthetic candidate extraction is supplied by the corpus. No provider calls
are made. Scores measure this fixture pipeline and require independent review.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend/scripts"))

import evaluate_intelligence as evaluation

from app.engines import requirement_identity
from app.schemas import AnalysisCandidate

WEIGHTS = {"requirements_capabilities": 25, "architecture": 20, "dependencies": 15,
           "blockers": 15, "evidence": 10, "reevaluation": 10, "usability": 5}


def set_score(actual, required, allowed=()):
    """Precision allows reviewed alternatives. Recall requires each gold item."""
    actual, required, allowed = set(actual), set(required), set(allowed)
    if not actual and not required:
        return 1.0
    precision = len(actual & (required | allowed)) / len(actual) if actual else 1.0
    recall = len(actual & required) / len(required) if required else 1.0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def candidate_for(case):
    requirements = []
    for claim in case["claims"]:
        requirements.append({"title": claim["title"], "description": claim["quote"],
                             "status": claim.get("status", "confirmed"),
                             "kind": claim.get("kind", "requirement"),
                             "disposition": claim.get("disposition", "included"),
                             "evidence": [{"quote": claim["quote"]}]})
    return AnalysisCandidate.model_validate({"project_type": case["domain"], "requirements": requirements})


def probe(client, project_id, graph, readiness):
    """Refresh a disposable project and compare the public projections."""
    refresh = client.post(f"/api/v1/projects/{project_id}/architecture/refresh")
    response = client.get(f"/api/v1/projects/{project_id}/intelligence")
    if refresh.status_code != 200 or response.status_code != 200:
        return {"refresh_stable": False, "consistent": False}
    updated = response.json()
    other = updated["graph"]
    module_ids = {n["id"] for n in other["nodes"] if n["type"] == "component"
                  and n.get("review_status") != "rejected" and n.get("applicability") != "not_applicable"}
    scored_ids = {m["id"] for m in updated["readiness"]["scores"]["modules"]}
    return {
        "refresh_stable": {n["id"] for n in graph["nodes"]} == {n["id"] for n in other["nodes"]}
            and {e["id"] for e in graph["edges"]} == {e["id"] for e in other["edges"]},
        "consistent": module_ids == scored_ids and other["project_revision"] == updated["project_revision"]
            and readiness["architecture_readiness"] == updated["readiness"]["architecture_readiness"],
    }


def evaluate(case, candidate=None):
    captured = {}

    def capture(_case, _approach, state, graph, readiness):
        captured.update(state=state, graph=graph, readiness=readiness)
        return {}

    with patch.object(evaluation, "_score_final", capture):
        result = evaluation._run_persisted_approach(
            case, "Hybrid", candidate or candidate_for(case), include_supplemental_gap_pass=False,
            quality_probe=probe,
        )
    state, graph = captured["state"], captured["graph"]
    claims = {requirement_identity(c["title"]) for c in case["claims"]
              if c.get("status", "confirmed") == "confirmed" and c.get("disposition", "included") == "included"
              and c.get("kind", "requirement") == "requirement"}
    actual_claims = {r["identity"] for r in state["requirements"]
                     if r["origin"] in {"ai", "client", "client_stated"} and r["kind"] == "requirement"
                     and r["status"] == "confirmed" and r["disposition"] == "included"}
    conditional_claims = {requirement_identity(c["title"]) for c in case["claims"]
                          if c.get("disposition") in {"conditional", "uncertain", "conflicting"}
                          or (c.get("status", "confirmed") != "confirmed"
                              and c.get("disposition") != "excluded")}
    actual_conditional = {r["identity"] for r in state["requirements"]
                          if r["origin"] in {"ai", "client", "client_stated"}
                          and r["kind"] == "requirement" and r["disposition"] != "excluded"
                          and (r["disposition"] in {"conditional", "uncertain", "conflicting"}
                               or r["status"] == "unclear")}
    caps = {c["key"] for c in state["capabilities"] if c["active"] and c["review_state"] != "rejected"}
    components = {c["key"] for c in state["components"] if c["status"] != "rejected"}
    node_keys = {n["id"]: n.get("component_key") for n in graph["nodes"] if n["type"] == "component"}
    edges = {(node_keys[e["source"]], node_keys[e["target"]], e["type"]) for e in graph["edges"]
             if e["source"] in node_keys and e["target"] in node_keys and e["type"] != "blocks"}
    identities = state["requirement_identity_by_id"]
    blockers = {identities.get(b.get("requirement_id"), "component:" + str(node_keys.get(b.get("root_component_id"))))
                for b in graph["blockers"]}
    all_ids = {n["id"] for n in graph["nodes"]}
    valid_edges = all(e["source"] in all_ids and e["target"] in all_ids for e in graph["edges"])
    confirmed = [r for r in state["requirements"] if r["status"] == "confirmed"
                 and r["origin"] in {"ai", "client", "client_stated"}]
    valid_evidence = sum(bool(r["evidence"]) and all(
        e.get("verified") and case["source"][e["start_offset"]:e["end_offset"]] == e["quote"]
        for e in r["evidence"]) for r in confirmed)
    linked = sum(bool(n.get("source_requirement_ids")) and all(
        rid in identities for rid in n["source_requirement_ids"]) for n in graph["nodes"] if n["type"] == "component")
    sections = {
        "requirements_capabilities": (set_score(actual_claims, claims) +
            set_score(caps, case["required_capabilities"], case.get("allowed_capabilities", []))) / 2,
        "architecture": set_score(components, case["required_components"], case.get("allowed_components", [])),
        "dependencies": set_score(edges, map(tuple, case["required_edges"]), map(tuple, case["allowed_edges"])),
        "blockers": set_score(blockers, map(requirement_identity, case["expected_blockers"])),
        "evidence": ((valid_evidence / len(confirmed) if confirmed else 1) +
                     (linked / len(node_keys) if node_keys else 1)) / 2,
        "reevaluation": sum(bool(v) for v in result["quality_probe"].values()) / 2,
        "usability": float(valid_edges and len(all_ids) == len(graph["nodes"])),
    }
    return {"id": case["id"], "score": round(sum(WEIGHTS[k] * v for k, v in sections.items()), 2),
            "sections": {k: round(WEIGHTS[k] * v, 2) for k, v in sections.items()},
            "expected_claims": sorted(claims), "actual_claims": sorted(actual_claims),
            "expected_conditional_claims": sorted(conditional_claims),
            "actual_conditional_claims": sorted(actual_conditional),
            "expected_capabilities": case["required_capabilities"], "actual_capabilities": sorted(caps),
            "missing_components": sorted(set(case["required_components"]) - components),
            "unexpected_components": sorted(components - set(case["required_components"]) - set(case.get("allowed_components", []))),
            "edges": sorted(edges), "blockers": sorted(blockers), "probe": result["quality_probe"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / "docs/evaluation/architecture_quality_cases.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live-case", help="Opt in to one Gemini extraction for the named synthetic case")
    args = parser.parse_args()
    cases = json.loads(args.corpus.read_text(encoding="utf-8"))
    usage = {"provider_requests": 0, "input_tokens": 0, "output_tokens": 0}
    if args.live_case:
        from app.ai.provider import analyze_with_gemini_detailed

        case = next(c for c in cases if c["id"] == args.live_case)
        candidate, model, inputs, outputs, latency, requests = asyncio.run(
            analyze_with_gemini_detailed(case["source"])
        )
        usage = {"model": model, "provider_requests": requests, "input_tokens": inputs,
                 "output_tokens": outputs, "latency_ms": latency}
        results = [evaluate(case, candidate)]
    else:
        results = [evaluate(case) for case in cases]
    report = {"protocol": "Synthetic extraction, isolated SQLite, real API. Gold labels need independent human review. "
              "Usability is a structural proxy; refresh checks do not measure answer interpretation.",
              "usage": usage, "weights": WEIGHTS, "results": results,
              "overall": round(sum(r["score"] for r in results) / len(results), 2)}
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print("Overall:", report["overall"], "/ 100")
    for item in results:
        print(item["id"], item["score"])


if __name__ == "__main__":
    main()
