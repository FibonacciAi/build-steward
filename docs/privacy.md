# Privacy

Build Steward 0.2.0 runs locally and only when invoked. It makes no network requests and has no telemetry, remote service, account, daemon, dashboard, hooks, MCP server, scheduler, or background monitor.

Headroom reservations store local build bookkeeping: client type, workspace identity, expected peak and floor, outcome, timestamps, and any cache or work roots supplied by the caller. Audits read filesystem metadata needed for classification, including path identity, ownership, timestamps, allocation, file type, repository markers, mount boundaries, and activity checks. Apart from the limited app identity fields below, candidate payload contents are not read.

For possible duplicate or leftover app bundles, inventory opens only `Contents/Info.plist` and reads three identity fields: `CFBundleIdentifier`, `CFBundleShortVersionString`, and `CFBundleVersion`. It does not inspect app executables, resources, credentials, or user data, and it cannot modify an app bundle.

Exact paths stay in permission-restricted local reservation state, plans, approval reviews, and receipts. Normal conversational summaries use opaque item IDs, categories, reason codes, and byte counts. The private approval review shows exact selected paths locally so the user can make an informed choice; it should never be pasted into a chat or uploaded.

Strict `audit --read-only` creates no plan, output, or local state. It keeps the inventory in memory only and prints a redacted summary.

Users control their AI host’s own data handling separately. On a host without local shell and filesystem access, Build Steward provides guidance only and does not claim to inspect, reserve, or change the machine.

Publisher: [FibonacciAi](https://github.com/FibonacciAi). Report issues at [github.com/FibonacciAi/build-steward/issues](https://github.com/FibonacciAi/build-steward/issues).
