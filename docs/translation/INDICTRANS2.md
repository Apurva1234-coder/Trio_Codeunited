# IndicTrans2 questionnaire translation

## Selected checkpoints

The adapter targets the official distilled 200M checkpoints:

- English to Indic: [`ai4bharat/indictrans2-en-indic-dist-200M`](https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M)
- Indic to English: [`ai4bharat/indictrans2-indic-en-dist-200M`](https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M)
- Language codes and model information: [AI4Bharat IndicTrans2 repository](https://github.com/AI4Bharat/IndicTrans2)
- Pre/postprocessing toolkit: [IndicTransToolkit on PyPI](https://pypi.org/project/indictranstoolkit/)

The initial supported languages map to `eng_Latn`, `hin_Deva`, `mar_Deva`, `ben_Beng`, `tam_Taml`, and `tel_Telu`. The published model repositories list MIT licensing. Hugging Face currently requires account access to the checkpoint files; accept the model terms and review the repository code before provisioning a pinned local snapshot. Loading uses `trust_remote_code=True`, so deployment preparation must pin and audit the selected checkpoint revision. The application never downloads model code or weights at runtime.

The runtime is an optional CPU dependency set in [`requirements-cpu.txt`](../../backend/translation/requirements-cpu.txt), separate from the API's normal dependencies. It pins PyTorch 2.10.0, Transformers 4.57.6, IndicTransToolkit 1.1.1, NumPy 2.2.6, and SentencePiece 0.2.1. These versions satisfy the toolkit's published minimum declarations, but this exact combination has **not** been exercised with model inference in this environment. The official model cards describe Transformers loading directly; they note that generic translation pipelines are deprecated in current Transformers releases.

## Configure a local inference environment

1. Obtain access to both official repositories and download immutable commit snapshots during image/environment preparation.
2. Audit and record the resolved checkpoint commit IDs and licenses.
3. Install a CPU PyTorch wheel from the official [CPU wheel index](https://download.pytorch.org/whl/cpu), then install `backend/translation/requirements-cpu.txt`.
4. Set `TRANSLATION_PROVIDER=indictrans2`, `TRANSLATION_MODEL_VERSION` to both pinned revisions plus preprocessing version, and the two local model paths in the server environment.
5. Run `cd backend && uv run python scripts/benchmark_translation.py` and retain its JSON output with the deployment review.

The provider keeps one direction's model loaded at a time. English-to-Indic reuses one checkpoint across the five Indic languages; Indic-to-English reuses the reverse checkpoint. It is lazy-loaded and CPU-only. Failed loading or inference returns an explicit unavailable/pending state; it does not send client text to Gemini.

## Measured status in this checkout

Actual model inference could not be run on 2026-12-18:

- The two Hugging Face repositories were access-gated and this environment had no accepted-access credential or cached checkpoint files.
- Torch, Transformers, IndicTransToolkit, SentencePiece, CTranslate2, and ONNX Runtime were not installed in the API environment.
- The translation benchmark therefore has no real checkpoint storage-size, RSS, cold-start, CPU latency, throughput, or concurrency results.
- There has been no qualified-speaker quality review. Mock-provider tests verify application state transitions only and are not translation-quality tests.

Do not infer hosting feasibility or a free-tier deployment from parameter count alone. Model storage, peak memory, cold-start, latency, batch size and concurrency need measurement with both pinned checkpoints. Until that is done, run the core BriefReady service with `TRANSLATION_PROVIDER=disabled` or use a provisioned local development model; the client interface clearly indicates when question text falls back to English and still preserves client answers safely.

## Evaluation set

Translation review should cover short client-facing questions, answer choices, negation, recurring terminology, dates, currencies, URLs, brand/product names, and written answers for all five Indic languages. Score preservation of intent, negation, identifiers and canonical option mapping separately from naturalness. Automated string checks do not establish translation quality. No quality scores are reported until a qualified human review is performed.
