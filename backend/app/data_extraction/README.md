# Data Extraction

Owns the Gemini provider, prompt harness and extraction instructions in `ai/`.
The source intake and analysis HTTP endpoints remain in `app/main.py` and use the shared database models. Evidence verification and cache helpers currently live in `main_engine/engines.py` and are coordinated with the engine owner.

The provider returns structured candidates for validation by the engine. Keep API keys server-side and mock provider calls in tests.

Run `python -m pytest -q tests/test_api.py tests/test_engines.py` from `backend` using the project environment.
