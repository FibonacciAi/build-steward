# Build Steward

**Know what’s safe. Reclaim with receipts.**

Build Steward is a local-first plugin for power users running many Codex, ChatGPT, Claude Code, Xcode, and automation sessions on one machine. It audits the build residue those workflows leave behind, separates proven rebuildable data from live or ambiguous work, and can reclaim only exact items approved from an expiring plan.

It is intentionally not a general disk cleaner.

## What v0.2.0 handles

- Xcode DerivedData candidates and temporary Xcode distribution pipelines
- large agent/session directories under explicitly inspected temporary roots
- repository and worktree protection
- simulator-state inventory without deletion
- duplicate or rollback-looking app inventory without deletion
- plan digest, object-identity revalidation, executor lock, and before/after receipt

The automatic profile is macOS/Xcode focused. Explicit-path inventory works on other POSIX systems with Python 3.10+.

## Safety defaults

- `audit --read-only` creates no plan, output, or local state; it only prints a redacted in-memory summary.
- A saved-plan audit writes only its explicitly named private plan; no target mutation occurs during inventory.
- No network calls, telemetry, package install, or background service.
- No file-content reads; inventory hashes filesystem metadata only.
- Exact roots and opaque item IDs; no glob or parent cleanup.
- Process/open-handle uncertainty stops cleanup.
- Dirty repositories, version-control roots, simulator devices, and app bundles stay protected.
- Final receipts distinguish estimated bytes from observed free-space change.

## Host behavior

Codex and Claude Code can run the bundled local engine when the user grants their normal shell/filesystem permissions. The OpenAI plugin listing is shared by ChatGPT and Codex, but a ChatGPT surface without local execution can only guide an audit or analyze a user-supplied redacted summary; it must not claim it changed the machine.

## Local development

From this plugin directory:

```sh
python3 skills/build-space/scripts/build_steward.py --version
python3 skills/build-space/scripts/build_steward.py preflight --path . --required-gib 20
```

Test Claude Code directly from the repository’s marketplace root:

```sh
claude --plugin-dir ./plugins/build-steward
```

Run all deterministic tests from the repository root:

```sh
python3 -m unittest discover -s tests -v
```

## Status

Version 0.2.0 is a skills-plus-local-engine release. Hooks, scheduled monitoring, automatic policies, application management, and simulator deletion are deliberately out of scope.

Published by [FibonacciAi](https://github.com/FibonacciAi). See the [repository](https://github.com/FibonacciAi/build-steward), [privacy policy](https://github.com/FibonacciAi/build-steward/blob/main/docs/privacy.md), [terms](https://github.com/FibonacciAi/build-steward/blob/main/docs/terms.md), and [issue tracker](https://github.com/FibonacciAi/build-steward/issues).

## Bounded Go cache cleanup

Use `audit --go-cache-root <attributed-compilation-cache>` to inspect only
canonical flat compilation-cache shards. Add repeatable `--protect-root` values
for active work, current deliverables and evidence. The automatic macOS profile
does not discover Go caches. Modules, toolchains, fuzz corpora, source, mixed
layouts and links remain outside cleanup. Removing a shard makes a later build
recompile; keep source, dependency caches and toolchains available.

Prepare and approve one exact selection before applying it. Each batch is
limited to 100 items and 10 GiB. Process, layout, open-handle and shared reservation
checks run again at execution. Recent or uncertain work remains protected.

Codex marketplace installation uses the existing repository identity:

```sh
codex plugin marketplace add FibonacciAi/build-steward
codex plugin add build-steward@build-steward
```

The public OpenAI directory is a separate review and publication workflow.
A GitHub tag, archive or marketplace install does not establish public review
approval. Hosted AI sessions without a local shell provide guidance only.
