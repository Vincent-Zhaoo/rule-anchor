# Changelog

## 0.1.0 (2026-11-09)

First public release.

- In Claude Code and Codex, injects the selected rules into the current request on every turn, within two budgets: characters and estimated Tokens.
- Rules are UTF-8 plain text and can be edited by hand; a saved change takes effect on the next turn.
- Every management write saves a snapshot, and a rollback can restore any snapshot. A proposal records the rule revision at the time it was prepared; if the rules have changed in the meantime, the write is refused.
- An ID that has been used is not reused after deletion. Batch changes, imports, and three optional templates — Starter, Coding and Writing — are available, each in English and Chinese.
- `status` shows the complete rule set and the amount actually injected, records each session and reports the result of the most recent Hook execution.
- The Hook and the management commands use the same launcher, which checks for Python 3.8 or later at startup.
- Capture and Review only propose changes and require confirmation by the user. A rule that changes permissions also requires the user to reply separately with `I confirm` or `我确认`.
- The Hook and the management scripts read local files only, make no network requests and collect no telemetry.

Known limits: Token counts are local estimates; the permission mode of the client still determines the permitted operations; DeepSeek Harness is not supported.

[中文](CHANGELOG.zh.md)
