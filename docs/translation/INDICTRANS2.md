# IndicTrans2 client questionnaire translation

BriefReady stores requirements, decisions, questionnaire revisions, and option
values in canonical English. It translates question text and display labels at
the client-questionnaire boundary. Structured answers submit their unchanged
canonical option values and never need reverse translation. Written Indic
answers keep their original text and language, plus an English interpretation
for the existing reconciliation flow. If translation fails, the original
answer is kept pending and cannot resolve a decision. There is no Gemini
translation fallback.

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
translation failure. A few canonical labels (`Other`, `Something else`, and
`Not sure yet`) use fixed language mappings, so these labels do not depend on
model inference. They retain their original option values.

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

The 14-item timings are high and variable on a two-thread CPU. Cache hits are
fast, but first-time synchronous questionnaire translation is not yet a
polished experience. The benchmark exercises generation directly; the
questionnaire API additionally uses project-scoped caching and fixed mappings
for common option labels.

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
inference and an in-memory test database; the full backend suite passed
`430 passed, 2 skipped`.

## One-day zero-cost hosting assessment (not deployed)

The two models fit comfortably in a single 8 GB-class CPU service by measured
RSS, and the active SafeTensors files use about 2.03 GB. This establishes
memory/disk feasibility, not an end-to-end free deployment. First-time 14-item
translation takes 24–92 seconds on two CPU threads, and a cold instance must
obtain gated files from Hugging Face or have the weights provisioned in its
image/storage.

Hugging Face currently documents CPU Basic as 2 vCPU/16 GB with no hourly
hardware charge, but Gradio/Docker compute Spaces require a paid account
subscription; free static Spaces cannot host this backend inference. Render's
free web service is 512 MB RAM and uses ephemeral filesystem storage, so it
does not meet the measured runtime/storage needs. Therefore this integration
is technically runnable on the target RAM budget, but **a complete one-day,
zero-cost cloud deployment is not established** without an already available
eligible hosting entitlement and a practical persistent model-provisioning
path. No deployment was attempted.

Sources: [official English→Indic model card](https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M), [official Indic→English model card](https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M), [Hugging Face Spaces hardware and access rules](https://huggingface.co/docs/hub/spaces-overview), and [Render free service limits](https://render.com/docs/free).
