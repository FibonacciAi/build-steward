# Changelog

## 0.2.0 — 2026-10-11

- Added opt-in recognition and exact-selection cleanup for flat Go compilation-cache shards; modules, toolchains, fuzz corpora and mixed trees remain protected.
- Added explicit protection roots and 100-item / 10-GiB batch limits.
- Recheck shared reservations and running build producers at apply and before each item.
- Reject symlink components and unsafe permissions in private control-output paths.
- Report candidate discovery caps as partial audits.
- Retained read-only audits, Xcode cleanup, headroom reservations, approvals and receipts.
- Added synthetic safety tests and a portable manifest alongside compatibility overlays.

## 0.1.1 — 2026-09-12

- Added strict `audit --read-only`, which builds the bounded inventory in memory and creates no plan, output, or local state.
- Made `--read-only` and `--output` mutually exclusive so a saved plan is an explicit choice.
- Added public publisher, repository, privacy, terms, issue-tracker metadata, and a package icon.

## 0.1.0 — 2026-09-04

- Added a shared OpenAI and Claude skill for local build-space hygiene.
- Added read-only preflight, bounded macOS power-user inventory, expiring exact-item plans, and redacted summaries.
- Added approval-digest binding, executor locking, identity revalidation, open-handle checks, pre-action receipts, atomic tombstoning, and observed free-space receipts.
- Kept simulator state, application bundles, repository roots, incomplete scans, and unknown activity outside the reclaim path.
