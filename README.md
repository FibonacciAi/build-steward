# Build Steward

**Know what’s safe. Reclaim with receipts.**

Build Steward helps Codex, ChatGPT, and Claude power users keep heavy local builds from exhausting disk space. It coordinates shared build headroom, audits a bounded set of known build locations, and reclaims only an exact selection after review.

Version 0.1.1 has two on-demand workflows:

1. Before a heavy build, reserve its expected peak space above a hard free-space floor. Release the reservation when the build succeeds, fails, or is interrupted. A reservation is local bookkeeping; it does not allocate or delete files.
2. When space needs review, run a bounded audit, prepare specific eligible item IDs for local inspection, then apply only that same selection with the selection-specific approval from `prepare`. Every apply writes a local before/after receipt.

```text
python3 <engine> reserve --workspace . --client codex --expected-peak-gib 10 --hard-floor-gib 20
python3 <engine> release --lease <reservation-id> --outcome succeeded

python3 -B <engine> audit --profile macos-power-user --read-only

# Create a private plan only for a later prepare/apply flow.
python3 -B <engine> audit --profile macos-power-user --output <private-plan>
python3 <engine> prepare --plan <private-plan> --item <selected-id> --review-output <private-review>
python3 <engine> apply --plan <private-plan> --item <selected-id> --approve <approval-from-prepare> --receipt <private-receipt>
```

The `--client` value may be `codex`, `claude`, `chatgpt`, or `other`. `release --outcome` accepts `succeeded`, `failed`, or `interrupted`. Use `reservations` to list active reservation IDs. `reserve` also accepts repeatable `--cache-root` and `--work-root` values so a later audit can distinguish attributed build outputs from active or interrupted work.

`audit --read-only` is strict: it builds its inventory in memory, prints a redacted summary, and creates no plan, output, or local state. `--read-only` and `--output` are mutually exclusive; a private plan is required only for `prepare` or `apply`.

The macOS profile inventories Xcode build residue, agent-related temporary candidates, simulator state, and possible duplicate or leftover app bundles. Simulator and app entries are inventory-only. For an app candidate, Build Steward reads only `CFBundleIdentifier`, `CFBundleShortVersionString`, and `CFBundleVersion` from `Contents/Info.plist`; it does not inspect the executable, resources, or user data.

## Deliberate v0.1 limits

Build Steward is a local skill plus an on-demand, standard-library Python CLI. It has no daemon, dashboard, hooks, MCP server, scheduler, telemetry, network client, account, or dependency download. It does not watch in the background, stop processes, manage simulators, alter installed apps, or delete session history.

## Install for local testing

OpenAI/Codex uses the repository marketplace at `.agents/plugins/marketplace.json`. Claude Code can load the package directly:

```sh
claude --plugin-dir ./plugins/build-steward
```

Or add this repository as a Claude marketplace and install `build-steward@build-steward`.

## Validate

```sh
python3 -m unittest discover -s tests -v
python3 tools/check_package.py
claude plugin validate .
```

The last command requires a current Claude Code installation. Public submission to OpenAI and Claude uses separate review flows even though the package shares its skill and implementation.

## Publisher and policies

Build Steward is published by [FibonacciAi](https://github.com/FibonacciAi). Source, support, and issue tracking are at [github.com/FibonacciAi/build-steward](https://github.com/FibonacciAi/build-steward), [privacy](https://github.com/FibonacciAi/build-steward/blob/main/docs/privacy.md), [terms](https://github.com/FibonacciAi/build-steward/blob/main/docs/terms.md), and [issues](https://github.com/FibonacciAi/build-steward/issues).

## Public-release boundary

The repository contains synthetic fixtures only. Publishing the repository, choosing publisher URLs, and submitting either marketplace listing are external actions and happen only after an explicit release approval.
