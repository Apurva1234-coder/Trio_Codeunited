# Multilingual and Client Collaboration

Owns authentication and the questionnaire services in `services/`. The client questionnaire and approval endpoints are in `app/main.py`. The frontend is in the repository's `frontend/` directory, including client pages, the workspace and architecture visualization.

Dynamic translation is planned and has not been implemented. Add localization here when developed, preserving original source text and evidence. Coordinate changes to shared API schemas with the other owners.

Run `python -m pytest -q tests/test_api.py` from `backend` using the project environment. Frontend checks are defined in `frontend/package.json`.
