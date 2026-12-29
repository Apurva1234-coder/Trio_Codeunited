# IndicTrans2 client questionnaire translation

BriefReady stores requirements, decisions, questionnaire revisions, and option
values in canonical English. The adaptive client questionnaire uses a single
batched Gemini structured-output call to create display wording in the
selected language, then reuses project-scoped PostgreSQL cache entries.
Structured answers submit their unchanged canonical option values and never
need reverse translation. Written Indic answers keep their original text and
language; the Azure IndicTrans2 provider translates those answers to English
for the existing reconciliation flow. If that translation fails, the original
answer stays pending and cannot resolve a decision. Gemini does not replace
IndicTrans2 for written-answer translation.

## Official models and pinned revisions

| Direction | Official checkpoint | Revision |
|---|---|---|
| English → Hindi, Marathi, Bengali, Tamil, Telugu | [`ai4bharat/indictrans2-en-indic-dist-200M`](https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M) | `2cfd0a20057756d756bf3e53528f492afc52f91a` |
| Hindi, Marathi, Bengali, Tamil, Telugu → English | [`ai4bharat/indictrans2-indic-en-dist-200M`](https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M) | `d66a2122ad6d28184f3dc3797b652bd80ae3f65f` |

The checkpoints are gated and require accepting both Hugging Face model
conditions. The model cards identify the distilled variants and MIT license.
Supported codes are `eng_Latn`, `hin_Deva`, `mar_Deva`, `ben_Beng`,
`tam_Taml`, and `tel_Telu`. English is the pivot; Indic-to-Indic translation
is not offered.

The adapter follows the checkpoint preprocessing, tokenizer, beam generation,
decode, and postprocessing flow. Transformers `4.57.6` failed during real
generation because its cache shape was incompatible with the checkpoint's
custom decoder (`NoneType.shape`). `4.51.3`, which is within the toolkit's
recommended `>=4.51` range, passed real inference with the official
`use_cache=True` path and is pinned in the optional CPU requirements.

## Provisioning and local configuration

PyTorch and translation packages stay out of the main backend lockfile. Use a
separate Python 3.13 environment with the locked backend runtime dependencies:

```bash
uv venv "$HOME/.venvs/briefready-indictrans2" --python 3.13
uv pip install --python "$HOME/.venvs/briefready-indictrans2/bin/python" \
  --index-url https://download.pytorch.org/whl/cpu torch==2.10.0
uv pip install --python "$HOME/.venvs/briefready-indictrans2/bin/python" \
  -r backend/translation/requirements-cpu.txt
uv export --project backend --locked --no-dev \
  -o /tmp/briefready-backend-runtime.txt
uv pip install --python "$HOME/.venvs/briefready-indictrans2/bin/python" \
  -r /tmp/briefready-backend-runtime.txt
"$HOME/.venvs/briefready-indictrans2/bin/hf" auth login
"$HOME/.venvs/briefready-indictrans2/bin/python" \
  backend/scripts/provision_translation_models.py
```

The provisioner pins both revisions and downloads the SafeTensors weights and
required tokenizer/model files to `~/.cache/briefready/indictrans2/`. It does
not download the duplicate `pytorch_model.bin` serialization. Authentication
is read from the Hugging Face CLI session or `HF_TOKEN`; credentials are never
printed or written to this repository. Model files are not tracked by Git.
Use the two paths printed by the provisioner for the backend settings:

```dotenv
TRANSLATION_PROVIDER=indictrans2
TRANSLATION_MODEL_VERSION=en-indic=2cfd0a20057756d756bf3e53528f492afc52f91a;indic-en=d66a2122ad6d28184f3dc3797b652bd80ae3f65f
TRANSLATION_EN_INDIC_MODEL_PATH=/home/USER/.cache/briefready/indictrans2/en_indic-2cfd0a200577
TRANSLATION_INDIC_EN_MODEL_PATH=/home/USER/.cache/briefready/indictrans2/indic_en-d66a2122ad6d
```

The provider lazily loads each direction once and keeps both loaded for the
process lifetime after first use. This avoids checkpoint reloads when a client
switches between an Indic question and a written answer. It uses
four-item inference batches, rejects input truncation, and treats incomplete,
malformed Unicode, and pathologically repeated-punctuation output as a
translation failure. The Azure API isolates each text into a single-item model
generation: real mixed question/option batches produced malformed or incomplete
outputs on the two-thread CPU VM. Questionnaire requests remain batched at the
application boundary, with per-item failures retained rather than corrupting
the other translations. Common canonical labels (including `iOS only`,
`Android only`, `Both iOS and Android`, `Other`, `Something else`, and `Not
sure yet`) use fixed language mappings, so these labels do not depend on model
inference. They retain their original option values.

## Split production topology

The application backend can use the same provider contract remotely without
installing PyTorch, Transformers, IndicTransToolkit, or model files:

```dotenv
TRANSLATION_PROVIDER=remote_indictrans2
TRANSLATION_MODEL_VERSION=en-indic=2cfd0a20057756d756bf3e53528f492afc52f91a;indic-en=d66a2122ad6d28184f3dc3797b652bd80ae3f65f
TRANSLATION_SERVICE_URL=https://translation.example.com
TRANSLATION_SERVICE_API_KEY=<secret set only in the backend host>
TRANSLATION_REQUEST_TIMEOUT_SECONDS=180
```

`backend/translation/api.py` is the standalone model service. It uses the
existing local provider, accepts bounded batches, compares bearer keys in
constant time, checks model-version identity, and returns no client text in
errors or logs. The main backend continues to own project-scoped PostgreSQL
caching, answer provenance, and reconciliation. The remote API is called only
for uncached dynamic text. Local `TRANSLATION_PROVIDER=indictrans2` remains
available for development.

The model service uses its own environment from
`backend/translation/requirements-service.txt`; the conventional backend uses
only the main locked dependencies. On Ubuntu, install the service in a
dedicated virtual environment, copy only the translation provider, language
registry, and `backend/translation/api.py`, then run it behind Caddy with
`backend/translation/briefready-translation.service`. Bind Uvicorn to loopback,
allow public HTTPS only, and restrict SSH to the operator's current address.
Keep the service key and model paths in a root-owned
`/etc/briefready-translation.env`, never in Git or a frontend environment.

The service uses one worker because each worker would load both checkpoints
again. The Azure VM uses 8 GiB; the measured Python process high-water RSS was
2,070,524 KiB after both translation directions were exercised. A 4 GiB VM was
not selected: the 8 GiB VM fits the credit budget and leaves more operating
headroom.

## Reproduction and measured results

Run the benchmark from the repository root after provisioning. Set the two
model path values as above; keep `OMP_NUM_THREADS=2` and `MKL_NUM_THREADS=2`
for the recorded two-thread CPU comparison:

```bash
TRANSLATION_PROVIDER=indictrans2 \
TRANSLATION_MODEL_VERSION='en-indic=2cfd0a20057756d756bf3e53528f492afc52f91a;indic-en=d66a2122ad6d28184f3dc3797b652bd80ae3f65f' \
TRANSLATION_EN_INDIC_MODEL_PATH="$HOME/.cache/briefready/indictrans2/en_indic-2cfd0a200577" \
TRANSLATION_INDIC_EN_MODEL_PATH="$HOME/.cache/briefready/indictrans2/indic_en-d66a2122ad6d" \
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTHONPATH=backend \
"$HOME/.venvs/briefready-indictrans2/bin/python" \
backend/scripts/benchmark_translation.py
```

Real run on 2026-12-27, CPU-only, two OpenMP threads:

| Measurement | Result |
|---|---:|
| English→Indic checkpoint directory | 1,106,593,367 bytes |
| Indic→English checkpoint directory | 921,519,908 bytes |
| Combined provisioned storage | 2,028,113,275 bytes (about 1.89 GiB) |
| Benchmark process peak RSS | 1,933,873,152 bytes (about 1.80 GiB) |
| Host memory | 7.40 GiB total; 3.88 GiB available at measurement |
| English→Hindi first request (load + inference) | 9.50 s |
| Indic→English first Hindi request (load + inference) | 2.92 s |
| Warm English→Indic single text | 2.61–3.47 s |
| Warm Indic→English single text | 1.57–2.10 s |
| Reverse-to-forward direction switch | 4.55 s |
| RSS range across six repeated requests, each direction | 22–25 MB |
| 14-item questionnaire batch, five target languages | 23.67–92.03 s |
| Persistent translation cache, miss / hit | 2.27 s / 8.8 ms |

The standalone IndicTrans2 14-item timings are high and variable on a
two-thread CPU. These measurements describe model inference, not the current
adaptive question-display path, which now uses one batched Gemini localization
request and the existing project-scoped cache.

Representative real outputs for “Should users be able to recover their saved
work on another phone?”:

| Language | English→Indic | Indic→English sample |
|---|---|---|
| Hindi | क्या उपयोगकर्ताओं को दूसरे फोन पर अपने सहेजे गए काम को पुनर्प्राप्त करने में सक्षम होना चाहिए? | Can users get their saved work back on another phone? |
| Marathi | वापरकर्ते त्यांचे जतन केलेले काम दुसऱ्या फोनवर पुनर्प्राप्त करू शकतील का? | One Marathi input containing `दुसऱ्या` produced malformed `\\ u093C`; the output guard now rejects that form. A simpler booking question translated to “Can customers cancel bookings?” |
| Bengali | ব্যবহারকারীদের কি অন্য ফোনে তাদের সংরক্ষিত কাজ পুনরুদ্ধার করতে সক্ষম হওয়া উচিত? | Will users get their saved work back on another phone? |
| Tamil | பயனர்கள் தங்கள் சேமிக்கப்பட்ட வேலையை மற்றொரு தொலைபேசியில் மீட்டெடுக்க முடியுமா? | Do users need to restore a saved task on another phone? |
| Telugu | వినియోగదారులు తమ సేవ్ చేసిన పనిని మరొక ఫోన్లో తిరిగి పొందగలరా? | Should users recover work saved on another phone? |

These examples show successful inference, not a human-rated translation
quality result. The malformed Marathi output and excessive repeated dots on
some short labels were observed in real runs; output checks and deterministic
canonical labels address those cases conservatively. Fluent-speaker review is
still needed for meaning, naturalness, negation, terminology, dates, and prices.
The real application translation service also translated one synthetic sentence
into all five languages while exactly restoring `BriefReady`, `UPI`, `Visa`,
`₹12,500`, `15/02/2027`, `https://example.com`, and `team@example.com` in every
output. That verifies preservation mechanics for this case; it is not a broad
translation-quality evaluation. A separate real Marathi failure case returned
`[None]` through the partial service path and inserted no cache row, so the
malformed interpretation was not made available to reconciliation.

## End-to-end and regression checks

The real API round-trip test uses the same FastAPI questionnaire endpoint and
the real local models. It verifies Hindi question rendering, stable canonical
platform option values, original written answer retention, and an English
translation for reconciliation:

```bash
cd backend
BRIEFREADY_TRANSLATION_LIVE=1 \
TRANSLATION_PROVIDER=indictrans2 \
TRANSLATION_MODEL_VERSION='en-indic=2cfd0a20057756d756bf3e53528f492afc52f91a;indic-en=d66a2122ad6d28184f3dc3797b652bd80ae3f65f' \
TRANSLATION_EN_INDIC_MODEL_PATH="$HOME/.cache/briefready/indictrans2/en_indic-2cfd0a200577" \
TRANSLATION_INDIC_EN_MODEL_PATH="$HOME/.cache/briefready/indictrans2/indic_en-d66a2122ad6d" \
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
"$HOME/.venvs/briefready-indictrans2/bin/python" -m pytest -q \
  tests/test_api.py -k live_indictrans_questionnaire_display_and_answer_roundtrip
```

The deterministic backend suite also checks cache isolation, partial failure,
canonical labels, malformed output rejection, and unchanged option values.
Frontend language switching retains local draft answers and option values;
that interaction is covered by the existing Playwright client workflow test
(`1 passed`). The live API test passed in 33.87 seconds with actual model
inference and an in-memory test database; the latest full backend suite passed
`460 passed, 2 skipped`.

## Azure translation-only deployment

The Azure VM hosts only the authenticated IndicTrans2 API. It does not host
BriefReady's FastAPI application, Gemini integration, questionnaire logic, or
PostgreSQL. The deployed instance is `Standard_B2s_v2` in Austria East
(2 vCPUs, 8 GiB RAM, 30 GiB OS disk). Uvicorn binds to loopback; Caddy serves
HTTPS at:

`https://trio-briefready-translation-at-20261227.austriaeast.cloudapp.azure.com`

Both `/health` and `/v1/translate` require the bearer key. An unauthenticated
health request returned 401. systemd restarts the inference service after
failure. A one-shot Azure managed-identity timer is scheduled to deallocate
the VM at `2027-01-03 13:30:00 UTC`, just over five days after the current
extension. The Azure for Students spending limit remains enabled. Azure Cost
Management reported **₹509.20 month-to-date** for the translation resource
group on 2026-12-29. The Azure Retail Prices API returned **₹8.9192/hour** for
the Linux `Standard_B2s_v2` in Austria East. Five more days of compute are
about ₹1,070; the projected group total is about ₹1,580 before future variable
network use. This is a narrow estimate against the earlier $20 target, not a
guaranteed invoice; Azure cost data can lag. Deallocating the VM does not
remove the disk or public IP, so small charges may continue afterward.

Provisioned checkpoint directory sizes were 1,106,593,367 bytes
(English→Indic) and 921,519,908 bytes (Indic→English), 2,028,113,275 bytes
total. Actual HTTPS inference succeeded in both directions for Hindi, Marathi,
Bengali, Tamil, and Telugu. On this two-thread VM, first English→Hindi took
7.71 s; first-direction requests for Marathi, Bengali, Tamil, and Telugu took
4.30, 4.04, 4.40, and 4.48 s. Indic→English requests took 0.91–1.76 s. A
14-question English→Hindi API batch took 8.96 s and a repeated warm batch took
8.85 s. The service process high-water RSS was 2,070,524 KiB. These are
observed inference measurements, not a human-reviewed translation-quality
score. The repeated batch still performs inference at this service; persistent
translation cache hits belong to the main backend's PostgreSQL cache.

The application deployment is split across three services:

- The Next.js frontend is at `https://briefready-teamtrio.vercel.app`.
- The existing FastAPI application is a separate Vercel Python Function at
  `https://briefready-api-teamtrio.vercel.app`.
- PostgreSQL is hosted by Neon and attached to the FastAPI Vercel project.
- Azure hosts only the IndicTrans2 API and both model checkpoints.

The FastAPI function image does not contain PyTorch, Transformers,
IndicTransToolkit, or model files. `backend/vercel.json` pins the function to
Singapore, sets a 300-second maximum duration, and includes the Markdown
harness and JSON registries loaded dynamically. Production configuration is
stored in Vercel project environment variables; no service credential belongs
in the frontend bundle. The production Neon database is at the latest
Alembic revision, and `alembic check` reports no model/schema drift.

Public verification through a fresh browser session succeeded for project
creation, live Gemini analysis, questionnaire-link creation, switching the
client questionnaire to Hindi, and submitting a structured answer plus a
written Indic-language answer. The API returned a persisted response and an
updated project revision. The separate live integration test also confirms
that original Indic text is retained and English translation is available to
the reconciliation path. Language switching is served from the translation
cache when available; a cache miss calls the authenticated Azure service.

Production media uploads use private Vercel Blob storage for bytes and Neon
PostgreSQL for upload metadata and extracted parts. The Next.js frontend creates
a short-lived direct-upload authorization; the browser sends file bytes directly
to Blob, and the authenticated FastAPI backend verifies and processes the object.
Originals and previews are streamed through project-authorized API endpoints.
This avoids the Vercel Function request-body limit for the upload itself. The
configured application maximum remains 100 MiB per file. Vercel Blob Hobby
currently includes 1 GB stored and 10 GB transferred per month; there is no
overage charge, but service pauses if the allowance is exceeded. The extracted
parts are persisted in Neon. Media processing still runs in a bounded,
in-process background task and may require retry after a serverless interruption.

The deployment uses a Neon free plan and Vercel Hobby; provider limits and
terms can change. Azure remains under the enabled student spending limit and
has an automatic deallocation scheduled. Its OS disk and static IP may
continue to incur small charges until explicitly removed.

## Adaptive question localization update on 2026-12-29

The public adaptive-session route now localizes the full question batch,
including follow-ups, help text, and option labels, through the existing
Gemini structured localization operation. This avoids serial IndicTrans2
inference for every displayed questionnaire item. The translated display
labels remain separate from canonical option values. Written answers still use
the authenticated Azure IndicTrans2 service for English reconciliation.

A live Gemini call using the configured high-thinking model localized a
representative batch of 14 Hindi questions and four labels in 9.07 seconds;
all 14 questions contained Hindi script, while `UPI`, `15 February 2027`, and
`₹12,500` were preserved. A five-item warm-up sample took 4.99 seconds. These
local measurements are not a production latency guarantee or a human
translation-quality score.
The automated adaptive-session test verifies that a selected language is
applied to every question and option without changing canonical values.

On 2026-12-29, authenticated requests to the Azure service completed English
→ Hindi/Marathi/Bengali/Tamil/Telugu at 1.34–1.58 seconds each and the reverse
direction at 0.71–0.88 seconds each. After those requests, the service process
reported 2,080,280 KiB RSS and the 8 GiB host reported 6.6 GiB available. This
was a live inference check, not a sustained-load test.

## Production verification on 2026-12-27

A fresh public browser session exercised project analysis, question sharing,
questionnaire language switching, answer submission, and developer response
review. A synthetic sticker-app analysis produced 12 requirements, one
workflow, five questions, and a four-node architecture graph. The client
submitted the canonical `manual_editing` option and a Hindi note. The developer
response view retained the original Hindi text and displayed the English
translation as `translated`; one requirement was updated. This confirms the
actual response path, not only direct model inference.

For a separate synthetic questionnaire, cold language switches across Hindi,
Marathi, Bengali, Tamil, and Telugu all returned HTTP 200, changed question
text, and preserved every canonical option value. First-use translation took
16.1–20.5 seconds for that questionnaire. A warm Hindi switch took 210 ms;
subsequent cached language reads took 0.5–1.5 seconds. The standard platform
choices `iOS only`, `Android only`, and `Both iOS and Android` now have fixed
Indic display labels. This removed a Bengali partial result where the model
had translated the question but left two option labels unchanged. These timing
and functionality checks do not establish human-rated translation quality.

The full backend suite passed `460 passed, 2 skipped`; Ruff passed for all
changed Python files; frontend TypeScript and production build passed. The
local Playwright run completed `37 passed, 8 failed` out of 45. Failures were
in existing analysis-activity assertions, architecture/readiness fixtures,
project-refinement fixtures, and a graph stress case under four workers. The
live public workflow above passed independently. The Playwright failures remain
open and are not represented as a successful browser-suite run.

Sources: [official English→Indic model card](https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M), [official Indic→English model card](https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M), [Vercel FastAPI deployment](https://vercel.com/docs/frameworks/backend/fastapi), [Vercel Function limits](https://vercel.com/docs/functions/limitations), and [Vercel Postgres integrations](https://vercel.com/docs/postgres).
