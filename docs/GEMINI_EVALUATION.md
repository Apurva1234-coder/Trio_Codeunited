# Gemini architecture discovery evaluation

Date: 2026-12-18

## Scope

This was a bounded live integration check of the new hybrid architecture output contract using the configured `gemini-3.5-flash-lite` model. It used synthetic input and tested one unfamiliar software domain. It is an integration sample, not a held-out quality benchmark or proof of general requirement accuracy.

## Test case

A synthetic marine-acoustics desktop product needed to align multichannel hydrophone recordings with proprietary timestamped sonar data, compensate for calibration offsets, and compare spectrograms with annotated species recordings. The prompt explicitly said ordinary storage and a generic interface did not represent the specialized responsibilities.

## Observed result

- Structured response validated as `AnalysisCandidate`.
- 5 requirement candidates returned.
- 2 custom logical component proposals returned: a marine data processing engine and a spectrogram analysis module.
- Both proposals linked to reconciled candidate requirements.
- Both proposals included exact source quotations that passed the backend verifier.
- The spectrogram module proposed a typed hard dependency on the marine data processing engine.
- Both components were accepted as proposals; no validation review items were produced. They were not promoted to approved architecture.
- Model-reported usage: 1,489 input tokens and 2,150 output tokens.
- Measured generation latency: 10,814 ms.

The same configured model and original large schema first returned HTTP 400 `INVALID_ARGUMENT`: the nested array constraints produced a schema with too many serving states. The schema was simplified by removing nested array length bounds, limiting the top-level component proposal list, and requiring the architecture proposal field to be explicitly returned. The final live check then succeeded. The schema change is versioned as `0.8.0` and the extraction cache key changes accordingly.

## Limitations

This single synthetic case confirms that the provider schema, unfamiliar-component response, evidence validator, requirement linker, and typed dependency validator work together. It does not establish precision, recall, domain coverage, question quality, production reliability, or improvement over Gemini-only and registry-only baselines. Several earlier live cases returned no custom proposals; the harness now requires the model to explicitly return either proposals or an empty list. A held-out evaluation set and human-reviewed scorecard remain outstanding. No API price estimate is reported because token pricing/discount context was not independently verified for this account.
