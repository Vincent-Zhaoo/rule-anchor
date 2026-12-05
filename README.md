# RuleAnchor

[中文](README.zh.md) · v0.1.0 · MIT

RuleAnchor is a plugin that constrains the behavior of an AI Agent. The user keeps a set of rules in a local file, and the plugin adds them to the current context on every submitted prompt. The plugin supports Claude Code and Codex; both use the same management script, and each keeps its rules separately by default.

Users usually state collaboration requirements in `CLAUDE.md`, `AGENTS.md` or a system prompt. These requirements remain in the context. As the conversation grows, the early content sits further behind the current task, and the model may no longer follow it. The result is behavioral drift, and the correction has to be repeated.

RuleAnchor stores only the requirements that need restating on every turn, such as wording conventions, the checks required before a code change, and the range of operations that require confirmation. The plugin supplies these rules to the model in every prompt, so that the model reads them again while working on the current task.

## Quick start

RuleAnchor requires Python 3.8 or later and Bash (Git Bash on Windows). It works with the CLI and the VS Code extension of both Claude Code and Codex. DeepSeek Harness uses a different architecture and is not supported.

On Windows, the process that starts the client must find `bash` in its PATH. The default Git for Windows installation adds only `Git\cmd`, which does not contain `bash.exe`; add the `bin` directory of the Git installation to PATH, or start the client from Git Bash.

The plugin requires only the Python standard library. The optional `tiktoken` uses only a vocabulary cache that already exists on the machine and passes validation; when the cache is unavailable, the plugin estimates offline.

After downloading and extracting the repository, add its root as a local marketplace, then install the plugin:

```bash
claude plugin marketplace add "/absolute/path/to/rule-anchor"
claude plugin install rule-anchor@rule-anchor
```

Restart Claude Code and initialize in a new session:

```text
/rule-anchor:manage-rules init
```

Codex uses the same repository:

```bash
codex plugin marketplace add "/absolute/path/to/rule-anchor"
codex plugin add rule-anchor@rule-anchor
```

In a new Codex CLI session, `/hooks` lists `UserPromptSubmit`. Select the entry and press Enter to open the review panel, then press `t` to mark it Trusted. Initialization and status use:

```text
$rule-anchor:manage-rules init
$rule-anchor:manage-rules status
```

In VS Code, Claude Code opens Manage plugins through `/plugins`, and Codex opens Plugins through the settings button in the upper right corner. Both accept a local repository as a Marketplace and install from it. After Codex installation, the anchor icon opens Review hooks, which lists the Hooks awaiting review; the Hook runs only after RuleAnchor is selected and Allow selected is clicked. The [usage guide](docs/usage.md#installation-and-hook-review) gives the individual steps.

First initialization offers an empty rule set, the Starter template or custom rules. An empty rule set contains no preset preferences; a template is added only after an explicit choice, and existing rules are not overwritten. A custom file can be imported after initialization; the format is given in the [usage guide](docs/usage.md).

Once rules exist, a rule can be requested in natural language, for example:

```text
When reporting a code change, include the check command that was actually run and its result.
```

The management Skill first displays the complete text to be saved and the change in Tokens, and writes only after confirmation. The new rule is read on the next message. To inspect the status:

```text
/rule-anchor:manage-rules status
```

The status shows the size of the complete rule set, the number of rules and the estimated size for the next turn, and the most recent Hook record. By default it shows the latest record across all sessions; `status --session <id>` queries a specific session.

## Existing constraint mechanisms

Several common practices have separate roles, and each has limits.

- The system prompt is maintained by the platform or the client and holds the tool identity, permissions and security requirements. It is usually set through launch parameters, so changes are cumbersome, and a change in the middle of a session takes effect only after compaction or a new session. It is therefore unsuitable for collaboration habits that change often.

- `CLAUDE.md` and `AGENTS.md` can be stored at the user level or the project level and record project background, code conventions and long-term requirements. They are read at the start of a session or after compaction and are not read on every turn, so their influence on behavior weakens in long conversations.

- Memory plugins and similar implementations store development progress, past decisions and pending tasks for lookup on demand. The model does not read them on its own, so they cannot carry a per-turn constraint.

RuleAnchor handles only the part that must be restated on every turn, namely the rule set defined by the user. The plugin adds that rule set to the current context again. RuleAnchor does not replace the mechanisms above; a better arrangement would have all four working together.

## Rules are read again on every submitted prompt

When a prompt is submitted, Claude Code and Codex trigger `UserPromptSubmit`. RuleAnchor reads `rules.txt` and `config.json`, counts characters and estimates Tokens, and then selects, in file order, the rules that fit completely within the budget.

The selected content is added to the request for that turn through `additionalContext`. The files are read on every submitted prompt, so both manual edits and management commands take effect from the next turn.

When the total exceeds either budget, the script keeps only the rules that fit completely and lists the IDs that were not injected. The rules on disk remain unchanged. The [cost document](docs/costs.md) explains how the two budgets are calculated.

## The three components of the plugin

The plugin separates execution from analysis: the Hook and the management script read, measure and save, and the three Skills handle rule management, capture lasting preferences and review the rule set.

### Rule injection and management

The Hook reads the rules on every turn and produces the injected content. `manage-rules` turns settled requirements into management commands: initialization, status, enabling, disabling, listing, adding, editing, removing, importing and restoring a historical version.

Every write initiated by the model passes through the management script. The script checks IDs and the conditions for the change, and saves a snapshot before writing; a failed snapshot stops the write. Editing `rules.txt` directly also works, and the next turn reads the new content, but a save from an editor creates no snapshot.

### Capture Deviation: the model reports a change in preferences
`capture-deviation` catches long-term requirements that appear in the conversation. The model may make a proposal in the following cases:

- The user explicitly states a requirement to be followed from this point on.
- The same behavior is corrected repeatedly in the visible conversation.
- An existing rule has been followed and the user is still dissatisfied, which suggests that the rule does not reflect the preference accurately.

One-off task requests, project progress and technical decisions are not rules that need to be kept. An opinion that is vague or does not identify a specific behavior is not sufficient to support a proposal.

The model reads the existing rules first and decides whether the new requirement is already covered, can be merged, conflicts with an existing entry or is genuinely missing, and it prefers to edit an existing entry. It makes at most one proposal per turn and places it at the end of the reply after the current task is complete, listing the wording, the proposed change, the reason and the Token difference; the rule is saved only after confirmation.

### Review Rules: examining the existing rules

`review-rules` starts only on request. The model first states the conversation range it can read, and then checks whether the rules are missing, outdated, contradictory, duplicated, vague or long, and whether project information or temporary requests have been written as standing rules.

The review also covers the wording of the rule set itself. For example, if a rule requires formal written language and its own text contains colloquial expressions, the rule does not follow the requirement it states, and the review should point this out.

Each suggestion includes the rule text and its basis. The script calculates the Token count before and after the change; the management script writes only after a suggestion is chosen and confirmed.

## Rule files

Claude Code uses `~/.claude/rule-anchor/` by default and Codex uses `~/.codex/rule-anchor/`. In both directories, `rules.txt` holds the rules, `config.json` holds the switches, language and budgets, and `history/` holds pre-write snapshots; proposals and session records are also kept separately. Changes, enabling, disabling and rollback in one client do not affect the other by default. To make both clients use one rule set, set `RULE_ANCHOR_HOME` to the same path for both.

Rules are UTF-8 plain text, one rule per line. A comment beginning with a semicolon is not injected, `##` headings are kept, and `[R001]` IDs serve only for management; unnumbered rules also work, and `normalize` assigns IDs to them. Manual edits take effect on the next turn and create no snapshot.

```text
; Content beginning with a semicolon is a comment and is not injected.
## Collaboration
[R001] When reporting a code change, include the check command that was actually run and its result.
[R002] Inspect the existing implementation before changing it, to avoid rebuilding an existing function.
```

The management script saves a snapshot before every write and can restore any snapshot. `--file` reads the user's file and leaves it in place. An internal proposal records the rule revision when it is created, and the script deletes it after a successful write. The [usage guide](docs/usage.md) lists the command formats, batch changes, imports and restore.

## Cost and character limits

Every injection adds input Tokens. The default budgets are 10,000 characters and 2,500 estimated Tokens, including the rule text, headings and notices. When a budget is exceeded, complete rules are kept in file order; if the budget is too small to hold even the notice, the turn emits no context and records the reason. The rule file itself is unchanged.

The Token count comes from a local `tiktoken` or from an offline estimate, not from the provider's exact count, and is for reference only. `status` and `preview` show the count and the counting method. Caching, retained history and output volume all affect the bill; the [cost document](docs/costs.md) gives the calculation method and prices.

## Scope and limitations

RuleAnchor constrains the model through text instructions. The operations actually permitted are still determined by the client's permission mode, sandbox and system settings.

Rules that reduce confirmations or widen file or network access are decided by the user. Such a rule must first state the permitted operations and the risk, and is saved only after the user confirms it separately; the [high-risk definition](HIGH_RISK.md) gives the exact scope.

The Hook injects into the main session only. A subagent has its own context and does not automatically receive the rules of the main session. After the plugin is disabled, later requests no longer add rules; text injected earlier may remain in the historical context until compaction or the end of the session.

When a rule contradicts `CLAUDE.md` or `AGENTS.md`, RuleAnchor provides no additional priority, and the model decides between them. Write each requirement in one place only, so that an update does not leave another copy behind.

Whether Capture makes a proposal is the model's judgment; it may miss a long-term requirement or propose an unsuitable change. Review can use only the conversation it can currently read. Capture and Review both require confirmation before a change is saved. RuleAnchor does not check or rewrite the final answer of the model.

The CLI and the VS Code extension of both Claude Code and Codex are supported. The Hook mechanism of DeepSeek Harness is not compatible with this design, and it is not supported.

## Updating and uninstalling

An update keeps the rules, configuration and history. Installation, updating and Hook changes require a new session; changes to rules and configuration take effect on the next turn.

```bash
claude plugin marketplace update rule-anchor
claude plugin update rule-anchor@rule-anchor
claude plugin disable rule-anchor@rule-anchor
claude plugin enable rule-anchor@rule-anchor
claude plugin uninstall rule-anchor@rule-anchor
```

`off` pauses injection but keeps management available, and `on` resumes it. Uninstalling does not delete rules, configuration, proposals, session records or snapshots outside the plugin directory, and this data is not synchronized across devices. Codex uses `codex plugin add` and `codex plugin remove`; `/hooks` can disable a single Hook. The [usage guide](docs/usage.md) covers the remaining client steps.

## Related documents

The [usage guide](docs/usage.md) lists the commands for initialization, rule management, batch import, preview and history restore.

The [cost document](docs/costs.md) gives the calculation of Token estimates, budgets, caching and cost.

[Rule templates](templates/README.md) contains three optional rule packs: Starter, Coding and Writing.

The [high-risk definition](HIGH_RISK.md) sets out the operations that a permission change must describe and the confirmation it requires.

The [security policy](SECURITY.md), [support](SUPPORT.md) and [changelog](CHANGELOG.md) cover data handling, problem reports and version maintenance.

## License

RuleAnchor uses the [MIT License](LICENSE).
