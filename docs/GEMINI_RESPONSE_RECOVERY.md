# Gemini response recovery

## Diagnosis

The supplied bakery request was traced through the initial extraction. Two live responses completed at the HTTP layer and reported `MAX_TOKENS` at the 4,000-token output limit. Reported candidate token counts were 3,982 and 3,983. The JSON ended inside a string, producing a JSON decoding error for an unterminated string. The initial extraction failed before supplemental discovery or candidate merging ran. The initial prompt contained approximately 4,878 tokens, including instructions and schema-related context.

## Changes

- `backend/app/ai/provider.py` checks finish reasons before parsing, accepts complete JSON fences, validates required fields and Pydantic types, and reports distinct provider and response failures. Logs contain categories and field paths, without response values. A truncated response can use the existing retry with a bounded higher output budget.
- `backend/app/config.py` and `.env.example` set the default output budget to 8,000 tokens and recovery ceiling to 12,000. Existing environment overrides still apply.
- `backend/app/main.py` retains validated first-pass results when supplemental discovery fails and exposes `POST /api/v1/projects/{project_id}/sources/{source_id}/retry-discovery` to retry discovery using the cached first pass. Evidence checks and the intelligence engine remain active.
- `backend/tests/test_provider_validation.py`, `backend/tests/test_translation_provider.py`, and `backend/tests/test_api.py` cover response validation, bounded recovery, provider errors, the bakery workflow, and partial discovery retry.

## Verification

The bakery regression runs the complete API workflow with simulated Gemini responses, including initial truncation and successful recovery. The backend test suite and Ruff passed. Subsequent live requests to Gemini returned HTTP 503, so successful live completion after the fix could not be verified. The local API health check passed after restart.

Responses can still exceed the configured recovery ceiling. Provider outages and invalid credentials require recovery at the provider or configuration level. The retry endpoint requires a current cached initial analysis and project write access.

## JSON mode fallback

After repeated 503 responses, a generic live probe succeeded in JSON mode while generic schema-constrained probes returned 503 or 504. The provider now uses the existing bounded retry to switch to JSON mode after a 503 or 504 from a schema-constrained request. Required fields, Pydantic validation, and evidence verification remain enforced. This observation does not establish the cause of every upstream error.

The local suite passed 242 tests with one skipped and Ruff passed. Full live verification of this fallback remains pending authorization to transmit the internal prompt and schema to Google Gemini.

## Long requests

If initial extraction still reaches the output limit after its bounded retry, requests longer than 6,000 characters are split into at most four sections. Section proposals are combined and verified against the original source. A failed section fails extraction, preventing an incomplete result from being presented as complete. This recovery uses additional sequential requests only after truncation. Component and capability proposals remain subject to existing schema limits. The latest suite passed 245 tests with one skipped and Ruff passed. The replacement key passed a generic live JSON request. Full live workflow verification remains pending approval for the internal prompt and schema.
