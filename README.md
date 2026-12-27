# BriefReady

**From scattered conversations to development-ready clarity.** BriefReady turns an informal client request into source-backed requirements, prioritized clarification questions, and an editable brief.

## Multimodal project intake

Run `uv sync --dev` and `uv run alembic upgrade head` from `backend` before
starting the API. Use the existing Gemini key. PyAV wheels provide FFmpeg
libraries. Local development stores uploads below `UPLOAD_ROOT` (default
`backend/var/uploads`); keep that directory private. Production uses private
Vercel Blob storage and persists upload processing metadata in Neon, so media
remains available across serverless requests and deployments. The public Vercel
upload flow sends file bytes directly to Blob rather than through a Vercel
Function request body.

Name a project, optionally paste text, drop files, then choose **Extract and review**.
Check the OCR and speech against the original. Edit any errors or clear unwanted
excerpts. **Analyze request** submits the reviewed text to the existing V4 workflow.
For an existing project open **Source** and choose **Add information to this project**.
Evidence links show the associated page or approximate time and original download.
Visual interpretations are review notes only. Confirm inferred details with the client
before adding them as source text. A file with only visual notes needs additional text.

See [media processing and limits](docs/MULTIMODAL.md) before handling client files.

## Text workflow

Pasted text still follows the original workflow:

1. Create a project and preserve the original client text.
2. Ask Gemini for structured candidate requirements and questions.
3. Verify every confirmed or unclear quotation against the original source.
4. Persist the project, source, requirements, and analysis metadata in PostgreSQL.
5. Review classifications, edit requirements, and copy the brief, checklist, or questions.

The Gemini API key is required for analysis. BriefReady does not substitute synthetic analysis when the key is absent.

## Local development

Prerequisites: Node.js 20+, pnpm, Python 3.12 or 3.13, uv, and Docker Compose.

```bash
cp .env.example .env
# Set GEMINI_API_KEY in .env. For a single-user local workspace, set
# LOCAL_AUTH_BYPASS=true. Never enable this outside local development.
docker compose up -d postgres
cd backend
uv sync --dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
pnpm install
pnpm dev --hostname 127.0.0.1
```

Open <http://localhost:3000>. PostgreSQL runs on port 5432. The API docs are at <http://localhost:8000/docs>.

## Current scope and limitations

The local single-user mode skips the sign-in screen and reuses the first existing account so its projects remain visible. It is guarded by `LOCAL_AUTH_BYPASS=true` and `APP_ENV=development`; keep both development servers bound to loopback. Authentication remains required when the bypass is disabled. Do not expose local mode to a network or use it for production data.

## Engineering notes

- `AGENTS.md` carries persistent product and coding instructions.
- `ARCHITECTURE.md`, `ROADMAP.md`, `TASKS.md`, `DECISIONS.md`, and `IMPLEMENTATION_STATUS.md` track the actual project state.
- Gemini prompts are modular files under `backend/app/ai/harness/`.
- The backend owns canonical classifications and quote verification. The browser never receives the Gemini API key.
