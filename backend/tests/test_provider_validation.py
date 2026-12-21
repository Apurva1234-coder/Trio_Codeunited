import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.ai import provider

VALID = {
    "requirements": [], "goals": [], "workflows": [], "questions": [],
    "architecture_components": [], "capabilities": [],
}


def _response(text=None, finish="STOP", parsed=None):
    return SimpleNamespace(
        text=text, parsed=parsed,
        candidates=[SimpleNamespace(finish_reason=finish)], prompt_feedback=None,
        usage_metadata=None,
    )


def test_valid_and_fenced_json_are_validated():
    import json

    assert provider.parse_provider_response(_response(json.dumps(VALID))).requirements == []
    fenced = "```json\n" + json.dumps(VALID) + "\n```"
    assert provider.parse_provider_response(_response(fenced)).requirements == []


@pytest.mark.parametrize(("response", "category"), [
    (_response('{"requirements":'), "invalid_json"),
    (_response('{"requirements":', "MAX_TOKENS"), "truncated"),
    (_response(""), "empty"),
    (_response("{}"), "missing_fields"),
    (_response("{}", "SAFETY"), "blocked"),
])
def test_invalid_provider_responses_are_classified(response, category):
    with pytest.raises(provider.ProviderResponseError) as error:
        provider.parse_provider_response(response)
    assert error.value.category == category


@pytest.mark.parametrize("requirements", [
    "wrong type",
    [{"title": "A requirement", "status": "unknown_enum"}],
    [{"title": None, "status": "confirmed"}],
])
def test_schema_errors_remain_rejected(requirements):
    with pytest.raises(ValidationError):
        provider.parse_provider_response(_response(parsed={**VALID, "requirements": requirements}))


def test_invalid_structured_response_retries_with_safe_schema_feedback(monkeypatch):
    prompts = []

    def generate_content(**kwargs):
        prompts.append(kwargs["contents"])
        data = (
            {**VALID, "requirements": [{"title": "private client wording", "status": "invalid"}]}
            if len(prompts) == 1 else {
                "overview": "Valid response", "requirements": [], "goals": [], "workflows": [],
                "questions": [], "architecture_components": [], "capabilities": [],
            }
        )
        return SimpleNamespace(parsed=data, usage_metadata=None)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test", ai_request_timeout_ms=1000, gemini_default_model="test",
        ai_max_retries=1, ai_max_output_tokens=1000,
    ))

    async def no_wait(_):
        pass

    monkeypatch.setattr(provider.asyncio, "sleep", no_wait)
    candidate, _, _, _, _, attempts = asyncio.run(provider._generate_candidate("Synthetic prompt", "test"))
    assert candidate.overview == "Valid response"
    assert attempts == 2
    assert "requirements.0.status" in prompts[1]
    assert "private client wording" not in prompts[1]


def test_truncation_uses_bounded_recovery_budget(monkeypatch):
    budgets = []

    def generate_content(**kwargs):
        budgets.append(kwargs["config"].max_output_tokens)
        return _response(parsed=VALID, finish="MAX_TOKENS") if len(budgets) == 1 else _response(parsed=VALID)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test", ai_request_timeout_ms=1000, gemini_default_model="test",
        ai_max_retries=1, ai_max_output_tokens=8000, ai_recovery_output_tokens=12000,
    ))

    async def no_wait(_):
        pass

    monkeypatch.setattr(provider.asyncio, "sleep", no_wait)
    _, _, _, _, _, attempts = asyncio.run(provider._generate_candidate("Synthetic", "test"))
    assert budgets == [8000, 12000]
    assert attempts == 2


def test_quota_failure_is_distinguished(monkeypatch):
    def generate_content(**kwargs):
        raise provider.errors.ClientError(429, {"error": {"message": "Rate limit"}})

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test", ai_request_timeout_ms=1000, gemini_default_model="test",
        ai_max_retries=0, ai_max_output_tokens=8000, ai_recovery_output_tokens=12000,
    ))
    with pytest.raises(provider.ProviderFailure) as error:
        asyncio.run(provider._generate_candidate("Synthetic", "test"))
    assert error.value.category == "quota_or_rate_limit"
    assert error.value.provider_status == 429


def test_schema_unavailability_retries_in_json_mode_with_validation(monkeypatch):
    configs = []
    prompts = []

    def generate_content(**kwargs):
        configs.append(kwargs["config"])
        prompts.append(kwargs["contents"])
        if len(configs) == 1:
            raise provider.errors.ServerError(503, {"error": {"message": "Unavailable"}})
        return _response(parsed=VALID)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test", ai_request_timeout_ms=1000, gemini_default_model="test",
        ai_max_retries=1, ai_max_output_tokens=8000, ai_recovery_output_tokens=12000,
    ))

    async def no_wait(_):
        pass

    monkeypatch.setattr(provider.asyncio, "sleep", no_wait)
    candidate, _, _, _, _, attempts = asyncio.run(provider._generate_candidate("Synthetic", "test"))
    assert candidate.requirements == []
    assert attempts == 2
    assert configs[0].response_json_schema is not None
    assert configs[1].response_json_schema is None
    assert configs[1].response_mime_type == "application/json"
    assert "supporting_evidence (array of quote objects)" in prompts[1]
    assert "Evidence is always an array of objects" in prompts[1]
    assert provider.JSON_MODE_CONTRACT not in prompts[0]


def test_json_mode_fallback_still_rejects_invalid_nested_fields(monkeypatch):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise provider.errors.ServerError(503, {"error": {"message": "Unavailable"}})
        return _response(parsed={**VALID, "goals": [{"key": "goal", "evidence": "not an array"}]})

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(provider.genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test", ai_request_timeout_ms=1000, gemini_default_model="test",
        ai_max_retries=1, ai_max_output_tokens=8000, ai_recovery_output_tokens=12000,
    ))

    async def no_wait(_):
        pass

    monkeypatch.setattr(provider.asyncio, "sleep", no_wait)
    with pytest.raises(provider.ProviderFailure) as error:
        asyncio.run(provider._generate_candidate("Synthetic", "test"))
    assert error.value.category == "schema_validation"
    assert len(calls) == 2


def test_component_category_format_is_normalized_without_accepting_unknown_values():
    component = {"key": "orders", "label": "Order service", "description": "Manages order requests"}
    payload = {**VALID, "architecture_components": [{**component, "category": "Application Service"}]}
    parsed = provider.parse_provider_response(_response(parsed=payload))
    assert parsed.architecture_components[0].category == "application_service"
    assert payload["architecture_components"][0]["category"] == "Application Service"
    payload["architecture_components"][0]["category"] = "business logic"
    with pytest.raises(ValidationError):
        provider.parse_provider_response(_response(parsed=payload))
    for category in provider.COMPONENT_CATEGORIES:
        assert category in provider.JSON_MODE_CONTRACT


def test_long_source_recovers_from_truncation_without_losing_text(monkeypatch):
    from app.schemas import AnalysisCandidate

    source = "First section describes an online shop.\n" * 250
    calls = []

    async def extract(part):
        calls.append(part)
        if len(calls) == 1:
            raise provider.ProviderFailure("Truncated", attempts=2, category="truncated")
        candidate = AnalysisCandidate.model_validate({
            "goals": [{"key": "goal", "description": "A supported goal"}],
            "requirements": [{"title": f"Section {len(calls)}", "status": "missing", "parent_goal_key": "goal"}],
        })
        return candidate, "test", 10, 20, 30, 1

    monkeypatch.setattr(provider, "_extract_source", extract)
    candidate, _, inputs, outputs, _, attempts = asyncio.run(provider.analyze_with_gemini_detailed(source))
    assert "".join(calls[1:]) == source
    assert 2 <= len(calls[1:]) <= 4
    assert len(candidate.requirements) == len(calls[1:])
    assert {r.parent_goal_key for r in candidate.requirements} == {g.key for g in candidate.goals}
    assert inputs == 10 * len(calls[1:]) and outputs == 20 * len(calls[1:])
    assert attempts == 2 + len(calls[1:])


def test_short_truncated_source_does_not_split(monkeypatch):
    async def extract(_part):
        raise provider.ProviderFailure("Truncated", category="truncated")

    monkeypatch.setattr(provider, "_extract_source", extract)
    with pytest.raises(provider.ProviderFailure):
        asyncio.run(provider.analyze_with_gemini_detailed("Create a website with payment."))
