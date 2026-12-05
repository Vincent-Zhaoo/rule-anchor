# Client compatibility — v0.1.0 RC

[Installation and hook review](usage.md#installation-and-hook-review) ·
[Architecture](ARCHITECTURE.md) · [Panel checks](release/2026-11-08-extension-panels.md)

The following results were obtained on 2026-11-08 under Linux/WSL. The
[directory checks](release/2026-11-08-harness-rule-directories.md) used local API
fixtures to test plugin loading, Hook execution, outgoing rules and separate user
files. The later [panel checks](release/2026-11-08-extension-panels.md) used both
actual VS Code interfaces. Claude Code called DeepSeek through a bounded local
relay; Codex used its ordinary OpenAI model after explicit authorization. These
short probes tested injection and saved-rule updates, rather than long-session
adherence. Earlier RC reports retain the results of their own test rounds.

## Current matrix

| Client | Version | Installation and adapter | Result | Remaining checks |
| --- | --- | --- | --- | --- |
| Claude Code CLI | 2.1.319 | The local marketplace loads `.claude-plugin/plugin.json` and `hooks/hooks.json`. | Installation, Hook execution, outgoing context, Skills, lifecycle and separate-default-directory checks passed. | Real-model skill use and adherence were not tested. |
| Claude Code VS Code Extension | 2.1.319; bundled backend 2.1.319 | `/plugins` opens Manage plugins; a local marketplace supplies RuleAnchor. | Panel installation, three Skill menu entries, injection, next-turn edits, off and on passed. The bundled backend also passed the earlier fixture checks. | Capture and Review workflows, including confirmation and saving, were not exercised through the panel. |
| Codex CLI | 0.167.0 | `codex plugin marketplace add <path>` and `codex plugin add rule-anchor@rule-anchor` load the compatibility manifest and `hooks/codex.json`. | Actual `codex exec` and app-server requests passed 20 fixture cases with 22 local requests, including separate default directories. | Real-model skill use and adherence were not tested. |
| Codex VS Code Extension | 26.1021.22027; bundled backend 0.164.0-alpha.11.1 | Settings → Plugins → Add accepts a local marketplace; Review hooks → Allow selected grants trust. | Panel installation, three Skill switches, persisted Hook trust, injection and same-session edits passed. The bundled backend also passed the earlier 20 fixture cases. | Panel off/on and full Capture/Review workflows were not exercised in this round. |
| DeepSeek Harness | This run did not record a version. | The package does not contain a supported adapter. | This Harness is currently unsupported. | No fresh DeepSeek Harness test was run for this change. |

Backend fixture checks and panel checks are recorded separately. In the panel
round, the user performed the interface actions and reported replies; local Hook
state and session records supplied the corresponding execution evidence.

## Official installation surfaces and measured scope

The official pages disagree about IDE availability. The
[plugin overview](https://learn.chatgpt.com/docs/plugins) says that the IDE
extension does not support plugins, while the
[2026-03-25 changelog entry](https://learn.chatgpt.com/docs/changelog?date=2026-10-15)
lists IDE extensions among the supported surfaces. The installed extension
26.1021.22027 exposes a Plugins page, and the user completed local marketplace
installation and Hook review there. The matrix uses that measured result; the
earlier statement that no IDE installation entry exists has been corrected.

The local marketplace commands were verified in Codex CLI 0.167.0:
`codex plugin marketplace add <path>` and `codex plugin add rule-anchor@rule-anchor`.
Installation of this package in the desktop app has not been tested.

## Hook and data flow

Claude Code's complete `command` uses `${CLAUDE_PLUGIN_ROOT}`, while Codex's uses
`${PLUGIN_ROOT}`. Each client registers one UserPromptSubmit Hook, receives its
JSON input on stdin and emits `hookSpecificOutput.hookEventName: UserPromptSubmit`
with `additionalContext`. The earlier `command: bash` with separate `args` failed
in Codex, so the current commands include their full quoted invocation.

Both commands run the same launcher and Python implementation. Claude defaults
to `~/.claude/rule-anchor`, while Codex defaults to `~/.codex/rule-anchor`. Each
contains independent rules, configuration, history, proposals, session records
and a management lock. Switches and budgets are independent. The three Skill
definitions and templates remain shared.

`RULE_ANCHOR_HOME` takes priority over either default. A user can explicitly share
a directory by setting the same path in both clients. Existing data is not moved
or copied, and an uninitialized Codex directory requires the user's choice of
empty rules, a template or an explicit import. `PLUGIN_DATA` is not used for rules.
Management commands select the client with `launcher.sh --client claude <script>`
or `launcher.sh --client codex <script>`. A direct script call defaults to Claude
when neither a flag nor `RULE_ANCHOR_CLIENT` selects a client. The Hook flags select their respective clients automatically.

Codex requires the installed Hook to be reviewed and trusted. In the tested CLI,
`/hooks` lists UserPromptSubmit; Enter opens the RuleAnchor command and context
limit, and `t` marks the Hook trusted. A changed definition or referenced script
requires another review. Backend fixtures record reviewed hashes only in their
isolated configurations. In the panel test, the user selected the Hook in Review
hooks and clicked Allow selected; a subsequent query returned `trusted`.
[Official Hook review and environment behavior](https://learn.chatgpt.com/docs/hooks).

The Codex Hook sets `additionalContextLimit: 0`. RuleAnchor selects complete rules
and checks the final output, including diagnostics, against the configured
character and estimated Token budgets. The 4,000-proxy-token fixture received the
entire selected block, including its final marker, rather than a file path and
preview. `max_chars` can still exceed 10,000. Claude Code's separate treatment of
long context is described in [Costs](costs.md#two-independent-budgets).

## Manifest selection

The manifest declares `author: {"name": "RuleAnchor contributors"}` and
`skills: "./skills/"`. The author matches the Claude manifest and MIT LICENSE,
and the directory contains the three shared Skills. The official
[manifest field table](https://developers.openai.com/plugins/deploy/submission)
requires an author object with `name` for Codex and accepts a relative directory
or path array for `skills`. Public catalog submission has further listing
requirements; the RC is distributed through a local marketplace.

Official OpenAI documentation recommends a root `plugin.json` with OpenAI settings
under `extensions.com.openai`. It also supports `.codex-plugin/plugin.json` as a
compatibility format. [Official packaging specification](https://developers.openai.com/plugins/build/plugins).

In the Codex CLI 0.167.0 and extension backend 0.164.0-alpha.11.1 tests, a root
portable manifest installed and exposed three Skills, but `hooks/list` returned
no Hooks. Removing the inline Hook declaration or placing a compatibility
manifest beside the root manifest did not restore discovery. After the root
manifest was removed, `.codex-plugin/plugin.json` selected `hooks/codex.json`,
and the Hook was discovered and executed.

The RC consequently contains the Codex compatibility manifest and the Claude
manifest, without a root portable manifest. Each client loads one Hook
configuration and uses the same rule-management implementation.

The official documentation currently permits manual installation of Hook-bearing
plugins rather than listing them in the public Plugins Directory. This package
was tested through a local marketplace. A GitHub source release does not also
establish public directory availability.

## Reproducing the checks

The repository contains one fixture script for each installed client:

```bash
python3 scripts/test_codex_integration.py
python3 scripts/test_claude_integration.py
```

Both scripts accept `--cli /absolute/path/to/bundled/backend` for extension
binaries. The Codex script also accepts `--probe-portable` for the manifest
comparison and `--output summary.json` for case names and counts. That summary
contains neither Prompt nor rule text. Each run creates its own client home,
local API server and external rule directory.

The Codex checks cover installation, one reviewed Hook, shared Skills, CLI
submission, same-thread edits, off/on, empty rules, complete-rule budget selection,
error diagnostics, malformed configuration and invalid UTF-8. Default-directory
checks confirm that Codex rules stay independent of `CODEX_HOME`, Claude rules and
explicit override data. A management edit takes effect on the next turn of the
same thread. Default-directory off/on, history, rollback, uninstall and reinstall
preserve the other client's files. Tests also cover intentional sharing through
an explicit `RULE_ANCHOR_HOME`.
Uninstall, reinstall and a version update in a disposable source copy must preserve
data. These checks verify loaded Skill text and script operations. Capture and
Review decisions still require a real-model test.

The [panel report](release/2026-11-08-extension-panels.md) records the manual
interface steps and execution checks. It includes the unsuccessful attempt to
open a fixture conversation, which was replaced by two authorized ordinary
Codex messages. That attempt is not counted as panel submission evidence.

The [original client report](release/2026-11-08-client-compatibility.md) records
the pre-adapter failure and temporary-copy experiments. Those are historical
results, separate from the current adapter checks.
