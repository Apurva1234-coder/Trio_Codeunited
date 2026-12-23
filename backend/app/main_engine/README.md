# Main Engine

Owns `engines.py`, the versioned registries and `services/` for architecture, reconciliation, readiness and project state.

The engine consumes extraction candidates and produces verified, canonical project requirements and architecture data. HTTP integration remains in `app/main.py`; database models and schemas are shared.

Run `python -m pytest -q tests/test_engines.py tests/test_registries.py tests/test_api.py` from `backend` using the project environment.
