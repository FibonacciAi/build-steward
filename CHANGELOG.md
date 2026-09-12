# Changelog

## 0.1.1 — 2026-09-12

- Added strict `audit --read-only`, which builds the bounded inventory in memory and creates no plan, output, or local state.
- Made `--read-only` and `--output` mutually exclusive so a saved plan is an explicit choice.
- Added public publisher, repository, privacy, terms, issue-tracker metadata, and a package icon.

## 0.1.0 — 2026-09-04

- Added a shared OpenAI and Claude skill for local build-space hygiene.
- Added read-only preflight, bounded macOS power-user inventory, expiring exact-item plans, and redacted summaries.
- Added approval-digest binding, executor locking, identity revalidation, open-handle checks, pre-action receipts, atomic tombstoning, and observed free-space receipts.
- Kept simulator state, application bundles, repository roots, incomplete scans, and unknown activity outside the reclaim path.
