# Third-party software and assets

- Next.js, React, Tailwind CSS, Lucide React
- FastAPI, Pydantic, SQLAlchemy, Alembic, Uvicorn, HTTPX
- Google Gen AI Python SDK and Gemini API
- PostgreSQL
- Optional translation runtime: PyTorch, Transformers, SentencePiece, IndicTransToolkit
- Optional translation checkpoints: AI4Bharat IndicTrans2 distilled En-Indic and Indic-En 200M, MIT-licensed; gated model access and audited pinned local snapshots are required. The model files are not committed to this repository.

Package licenses and exact locked versions are recorded by the package managers. No third-party media assets are currently used.

The optional translation dependency versions are recorded separately in `backend/translation/requirements-cpu.txt`; their notices and model revision identifiers must be preserved when that runtime is packaged. See [`docs/translation/INDICTRANS2.md`](docs/translation/INDICTRANS2.md).
