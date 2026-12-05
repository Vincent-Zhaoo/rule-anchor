# Security and data handling

RuleAnchor provides text instructions and does not change the permission settings of the client. Which operations the agent can perform is determined by the client's permission mode, sandbox and system policies; this boundary is unchanged when a rule allows greater autonomy.

Whether greater autonomy is allowed is decided by the user. When a Skill proposes such a rule, it first states the permitted operations and the risk; the confirmation process is described in [high-risk operations](HIGH_RISK.md). The confirmation is carried out by the Skill guiding the agent; the management command line does not read the conversation and does not verify that the user has agreed. An editor or another local program can also modify the rule file.

## Where data goes

Rules, proposals and history records are stored on this machine. The Hook and the management scripts make no network requests and collect no telemetry. Injected rules are sent to the model provider with the request, so a rule file should not contain credentials. The network and telemetry behavior of the client is determined by the settings of Claude Code or Codex itself.

## Writes and recovery

Writes by the management script run in sequence, and a snapshot is saved before the rules are replaced. Each replacement completes in one step and does not produce an incomplete file; rules and configuration are written in two steps. A manual editor does not acquire the lock file of the management script, so writes by the two may overwrite each other.

Snapshots and atomic replacement handle common write failures. Other local programs, filesystem failures or a power failure can still leave the data inconsistent and require manual recovery.

## Reporting a problem

The current version is 0.1.0. A report of data loss or an abnormal file operation needs a minimal, reproducible example, with the versions of the plugin, the operating system, Python and the client. Real rule files, private logs and credentials should not be written into the report.

Report security issues through GitHub Private Vulnerability Reporting. Do not include vulnerability details, credentials, private rules or logs in a public issue.

[中文](SECURITY.zh.md)
