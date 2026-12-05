# Support

RuleAnchor requires Python 3.8+, Bash and a supported client. Installation, updating and Hook changes require a new session; rule changes take effect on the next turn. Installation and management commands are given in the [usage guide](docs/usage.md).

## When a rule does not take effect, check in the following order

First, check whether a `UserPromptSubmit` Hook is registered in `/hooks`.

Second, run the status command to see the most recent record: `/rule-anchor:manage-rules status` in Claude Code and `$rule-anchor:manage-rules status` in Codex. The record carries a session ID, and the record may come from another session. A missing record may mean that the Hook did not run, or that the state write failed.

Third, confirm that the Hook and the management script point to the same rule directory: `~/.claude/rule-anchor` by default in Claude Code and `~/.codex/rule-anchor` in Codex. `RULE_ANCHOR_HOME` can override the default; the two clients share rules and configuration only when both are set to the same path.

Fourth, on Windows, if `/hooks` shows the Hook but status has no record, check that the process that started the client can find `bash`. The `bin` directory of the Git installation, which contains `bash.exe`, must be in that process's PATH; after a change, reload the client or start it from Git Bash. The conversation record may contain `Executable not found in $PATH: "bash"`.

When a management command is run directly, the client is selected with the launcher's `--client claude` or `--client codex` before the script path; the default behavior without this flag is described in the usage guide.

## The two clients store rules separately

Existing Claude rules remain in their original directory. When the Codex directory has not been initialized, the user chooses empty rules, selects a template or imports a specified file; an update does not copy the rules of the other client. The switches and budgets of the two clients are independent unless the user explicitly shares a rule directory.

## Installation and Hook review

The [installation instructions](docs/usage.md#installation-and-hook-review) cover the command line and the VS Code panels. In Codex, the settings menu in the upper right corner opens Plugins, and the anchor icon beside the input box opens Review hooks; an untrusted RuleAnchor Hook runs only after it is selected and Allow selected is clicked.

## What a problem report should contain

A report should contain the plugin version, the complete command, the expected result and the actual result, and a sample rule or configuration that reproduces the problem. Usernames, personal paths, session IDs and keys should be removed before submission. A problem with model behavior also requires a safe sample rule, the model ID, the readable range of the conversation and the actual deviation. Script output records the injection; whether the model follows the rules requires the conversation record.

The [security policy](SECURITY.md) describes how reports about sensitive data and lost files are made. The maintainer does not commit to a response time.

[中文](SUPPORT.zh.md)
