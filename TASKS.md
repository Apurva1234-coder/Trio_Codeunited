# Tasks

## Active
- [ ] Add authentication and project authorization before exposing projects beyond local development.
- [ ] Add rate limiting and duplicate request protection.
- [ ] Add source deletion and retention controls.
- [ ] Improve long-running analysis feedback and validate latency across supported Gemini models.
- [ ] Add Playwright end-to-end coverage for the browser workflow.

## Completed — Reliability and state integrity
- [x] Replace destructive requirement replacement with stable transactional reconciliation.
- [x] Preserve manual fields, IDs, source evidence, and question links across reanalysis.
- [x] Separate immutable AI candidate cache from analysis snapshots and user brief drafts.
- [x] Fix saved brief loading and frontend draft state resets.
- [x] Reject unsupported citations into review instead of misclassifying them as missing decisions.
- [x] Add basic negation, exclusion, uncertainty and contradiction rules with persistent conflict review.
- [x] Add non-destructive PostgreSQL migration and verify local migration state.
- [x] Add SQLite regression tests and opt-in PostgreSQL concurrency/rollback coverage in CI.
- [ ] Add authentication and project authorization before exposing projects beyond local development.
- [ ] Add rate limiting and duplicate request protection.
- [ ] Add source deletion and retention controls.
- [ ] Improve long-running analysis feedback and validate latency across supported Gemini models.
- [ ] Add Playwright end-to-end coverage for the browser workflow.

## Next
- [ ] Add PDF and image ingestion with evidence navigation.
- [ ] Add project-specific domain ontologies and dependency/blocker analysis.
- [ ] Add a shareable questionnaire and response reconciliation.
- [ ] Add English, Hindi, and Marathi UI localization.
