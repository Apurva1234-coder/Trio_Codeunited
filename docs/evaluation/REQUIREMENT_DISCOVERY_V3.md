# Requirement Discovery V3 — integration notes

Date: 2026-12-18

This is a small live integration record, not a benchmark or a claim of semantic accuracy. Gemini was called through the configured Lite model. The actual API key and private source data are not included here.

## Observed cases

### Broad mobile category versus platform choice

The request about a mobile sticker app produced confirmed sticker creation/sharing requirements while leaving supported platform unresolved. A model candidate that treated `mobile_application` as the platform answer was rejected by server-side finite-value validation. The registry generated the client-facing Android/iPhone/both decision. The live structured response completed in roughly 4.8 seconds in one direct request; model latency and token counts vary by run and are not used as a quality score.

### Team workspaces with monthly paid storage

Input:

> Small teams can create shared workspaces, invite colleagues, and pay monthly for additional storage. Workspace owners can remove members.

A persisted API run returned HTTP 200 and stored requirements for workspace creation, invitations, monthly storage charges, and owner removal of members. It generated unresolved decisions for billing collection and storage-limit behavior. The persisted graph included review-required workspace membership, recurring billing, and storage-entitlement capabilities; storage allowance and recurring billing components were blocked by their associated decisions. The final question batch included client-facing questions about charge collection and what happens at the storage limit.

Direct Gemini samples identified recurring billing and membership but did not reliably return a distinct storage-entitlement capability. The deterministic reviewed registry supplied that missing decision/component path. This demonstrates useful fallback behavior for this example; it does not demonstrate general capability recall.

## Current constraints and evaluation plan

- Exact quotation presence validates provenance, not semantic entailment.
- Finite alias mapping is intentionally conservative and may leave paraphrases unresolved.
- Negation handling is rule-based and not a general natural-language contradiction detector.
- The live sample count is too small for precision/recall estimates or comparisons against Gemini-only and registry-only baselines.
- No claim is made about broad semantic accuracy, held-out generalization, or human-rated question quality.

Next quality work should use separated development and held-out synthetic projects, persisted outcomes for each independent baseline, human-reviewed labels, and explicit scoring of wrong confirmations, decision resolution, capability relevance, question usefulness, and dependency correctness.
