# Using RuleAnchor — v0.1.0

[中文](usage.zh.md) · [Product overview](../README.md)

## Launcher and commands

The management commands and the Hook use the same launcher. The complete form is:

```bash
bash <repo>/scripts/launcher.sh --client CLIENT <repo>/scripts/manage_rules.py <command>
```

Paths that contain spaces require quotation marks. `CLIENT` is a placeholder: in Claude Code it becomes `claude`, and in Codex it becomes `codex`. `--client` precedes the Python script path; it is not an option of `manage_rules.py`. An unreplaced `CLIENT` is rejected.

The launcher tries `python3`, `python` and `py -3` in that order and accepts only a working Python 3.8 or later. The scripts also require Bash, which on Windows means Git Bash. When the script is called directly without a client given by flag or by `RULE_ANCHOR_CLIENT`, it uses Claude.

When no Python is available, management commands report an error and exit with a nonzero status, while both Hook variants exit with 0. Claude Code receives a diagnostic context; Codex receives output on stderr only, because in that state the launcher cannot read the configuration or check the output budget. A failed startup of the Codex script likewise keeps stderr and exits with 0, so that the exit code from a missing Python does not block the current request. When Bash is missing, the launcher itself cannot run.

## Installation and Hook review

The CLI and the VS Code extension of both Claude Code and Codex are supported. DeepSeek Harness is not supported.

On Windows, the process that starts the client must find `bash` in its PATH. The default Git for Windows installation adds only `Git\cmd`, which does not contain `bash.exe`; add the `bin` directory of the Git installation to PATH, or start the client from Git Bash.

### Claude Code

The absolute path in the following commands points to the extracted release package or the repository root:

```bash
claude plugin marketplace add "/absolute/path/to/rule-anchor"
claude plugin install rule-anchor@rule-anchor
```

The plugin loads in a new session. `/rule-anchor:manage-rules init` performs initialization, and `/hooks` lists the UserPromptSubmit Hook. A temporary load uses `claude --plugin-dir "/absolute/path/to/rule-anchor"` and requires no prior installation.

In the Claude Code VS Code panel, `/plugins` opens Manage plugins. Marketplaces accepts the absolute path of the repository; after the marketplace is added, RuleAnchor is found and installed through Search plugins. If a newly added Marketplace does not appear in the plugin list immediately, closing and reopening Manage plugins displays it. The command menu of a new session lists `/rule-anchor:manage-rules`, `/rule-anchor:capture-deviation` and `/rule-anchor:review-rules`.

### Codex CLI

Codex CLI uses the following commands:

```bash
codex plugin marketplace add "/absolute/path/to/rule-anchor"
codex plugin add rule-anchor@rule-anchor
```

In a new session, `/hooks` lists the UserPromptSubmit entry of RuleAnchor. Pressing Enter opens the entry and shows the command, the scripts it references and the context limit; `t` marks it as trusted. The Hook runs only after it has been trusted; a change to the command or to the referenced content requires another review.

`$rule-anchor:manage-rules init` performs initialization. After the next message, `$rule-anchor:manage-rules status` checks the result and `$rule-anchor:review-rules` starts a rule review. Capture is proposed by the agent after it completes the current task, and a rule is still written only after the user confirms. Whether the model invokes a Skill depends on the model's judgment.

Claude Code reads `~/.claude/rule-anchor` by default and Codex reads `~/.codex/rule-anchor`. Each directory stores its own rules, configuration, history, proposals, session records and lock file, and each has its own switches and budgets. `RULE_ANCHOR_HOME` takes priority over the default directory; the two clients share a directory only when they are set to the same path. The Hook and the management script of the same client must point to the same directory. The VS Code extension process and the terminal process may use different client configuration directories.

The Codex VS Code extension opens Plugins through the settings button in the upper right corner. Source in Add accepts the absolute path of the repository; Git ref and Sparse paths are left empty for a local source. The added Marketplace appears under Personal. Install installs RuleAnchor and displays the three Skill switches. The anchor icon beside the input box opens Review hooks; after the UserPromptSubmit entry of RuleAnchor is selected and Allow selected is clicked, the Hook is trusted.

### Updating, disabling and uninstalling

Claude Code updates the marketplace first and then the plugin:

```bash
claude plugin marketplace update rule-anchor
claude plugin update rule-anchor@rule-anchor
```

Disabling, resuming and uninstalling use `claude plugin disable`, `claude plugin enable` and `claude plugin uninstall`, each with the plugin identifier `rule-anchor@rule-anchor`.

For a local Codex marketplace, after the source directory is replaced with the target version, running `codex plugin add rule-anchor@rule-anchor` again refreshes the installed copy. `codex plugin marketplace upgrade` only refreshes a Git marketplace and is not needed for a local source. An update loads in a new session, and a changed Hook requires another review. The removal command is:

```bash
codex plugin remove rule-anchor@rule-anchor
```

The management command `off` pauses injection for the current client, and `on` resumes it. When both clients share `RULE_ANCHOR_HOME`, the switch in that directory affects both. Installation, updating and uninstalling preserve the rules, configuration and history in the external directory. Changes to rules and configuration take effect on the next turn; installation or a Hook change requires reloading the client. After injection stops, rule text that has already entered the session may remain in the historical context.

## Initialization and data

`init --empty --lang zh` creates empty rules, and a plain `init` also starts from empty. `init --template starter --lang zh` explicitly selects the Chinese template and refuses to overwrite an existing rule file. On the first call to the management Skill, the choice is between empty rules, Starter and a custom file; the plugin does not choose a template on its own. A custom file can be added through the import command.

Claude Code uses `~/.claude/rule-anchor` by default and Codex uses `~/.codex/rule-anchor`. `RULE_ANCHOR_HOME` overrides either default directory; `CODEX_HOME` does not change the RuleAnchor default directory of Codex. The Hook and the management script of the same client must read the same directory.

Existing rules remain where they are. An update does not migrate Claude rules to Codex and does not copy them there automatically. When the Codex directory has not been initialized, the user chooses empty rules or a template, or imports a specified file. Templates are shared examples and do not automatically replace the rules of the other client. Each directory contains the following files:

| File | Contents |
| --- | --- |
| `rules.txt` | The rule text, in UTF-8, one rule per line; a BOM is accepted. |
| `config.json` | Switches, language, budgets, history retention, the deployed IDs and optional prices. |
| `history/` | Complete rule snapshots taken before management writes. |
| `proposals/` | Each generated proposal and the rule revision at the time of generation. |
| `sessions/` | The latest Hook record of each session, with a filename derived from the session ID. |
| `last_inject.json` | The latest record among all sessions in this directory. |
| `.write.lock` | The management script's lock file, which must remain in place while a management command runs. |

The default configuration is `enabled=true`, `lang=en`, `max_tokens=2500`, `max_chars=10000`, `history_limit=50` (maximum 200) and `next_id=1`. The model and the prices are empty by default. Budgets can be adjusted, and `max_chars` can be higher than 10,000. Prices are in US dollars per million input Tokens. The management script maintains `next_id`; lowering it by hand can assign an old ID again.

When the configuration is corrupt, the Hook reports the problem and uses default values for invalid fields; the management script refuses to write. Because the default configuration enables injection, a corrupt file can re-enable it. In that case, only disabling the plugin reliably stops injection.

## Rule changes, confirmation and snapshots

`[R001] text` is a numbered rule, and a plain text line is also injected. A line beginning with `;` is a comment, and `## Heading` is a heading. `list` displays the complete rule set, and `normalize` assigns new IDs to unnumbered rules. When duplicate IDs exist, management writes are refused.

A manual edit takes effect on the next turn and creates no snapshot. Manual editing and management writes should be performed separately, so that one does not overwrite the other. An ID that has been used cannot be reused by hand. The management script records the IDs it has seen, and deletion or rollback does not make them available again; an ID that was added and deleted by hand and never read by the script is not recorded.

`add` and `edit R001` accept the rule text as an argument, from standard input with `-`, from `--file PATH` or from `--proposal PATH`. A line break within a single rule is folded into a space. `--file` only reads the source file and does not delete it. A relative path is resolved from the RuleAnchor user directory; a file elsewhere requires an absolute path.

The agent first runs `proposal` and writes the text to the returned path with the Write tool, then runs the matching `preview`. After the complete text to be written and the change in Tokens have been displayed and the user has confirmed, the agent performs the write. On success the script deletes only this generated proposal. Both the preview and the application refuse a missing or outdated rule revision. When a proposal is outdated, the agent must reread the rules, prepare a new proposal and obtain confirmation for it.

The Skill explains the change, judges whether it alters permissions and obtains confirmation. The command line does not read the user's conversation; running the write command applies the operation. A change to permissions must state the specific operations and the risk, and the rule text must also contain a clause requiring the model to report to the user after the operation. After the first agreement, the user must also reply separately with `我确认` or `I confirm`. Rule text must be passed to the script as data and must not be assembled into a shell command.

`remove R001 R002 --proposal PATH` deletes the group only after every specified ID has passed validation. The proposal text may describe the entries to be removed, and the IDs in the command must match the selection the user confirmed.

## Batches, import and restore

Several changes or merges can be placed in one proposal in JSON:

```json
{
  "operations": [
    {"action": "edit", "id": "R001", "text": "Report the check that was actually run."},
    {"action": "remove", "ids": ["R002"]},
    {"action": "add", "text": "Keep the output format specified by the user."}
  ]
}
```

`preview batch --proposal PATH` calculates the result of the whole batch. After the user confirms, `batch --proposal PATH` validates every operation first, then replaces the rules in a single step and saves one snapshot of the state before the write. An added rule can use `after` to specify its position. An ID that is added and then removed within the same batch is also not assigned again. `batch --file PATH` reads a JSON file supplied by the user directly.

`preview import --file PATH` and `import --file PATH` import rules line by line, skip comments and headings, and assign new local IDs. Duplicate IDs in the input and an empty import are refused, and the source file is kept. Templates use the same import method.

`rollback --list` lists the history, `rollback --to NAME.txt` restores the specified snapshot, and a plain `rollback` restores the most recent pre-write snapshot. A rollback first backs up the current rules; IDs that have been used are not released, and the history is pruned to the configured count. The history stores rules only, not configuration; a snapshot that contains duplicate IDs cannot be restored.

## Status and the limits of measurement

In `status --json`, `full_*` describes the complete rule block, `selected_*` the content selected within the budget, and `injected_*` the amount actually emitted on the next turn under the current switch. When injection is disabled, the expected amount and the corresponding cost for the next turn are zero.

The default record comes from the latest Hook execution in the current rule directory, and `--session ID` queries the specified session in that directory. Without a record, the result of the execution is unknown. Each session keeps one small file until the user deletes it. A record contains the client identifier, the session ID, the rule revision, the text size and the time; it does not contain the prompt or the rule text. A failed write of the record is reported on stderr, and the current task continues.

`preview` does not delete rules or proposals. When the set is over budget or injection is disabled, the output states both the complete rule set and the change in the content actually injected. The same text, counter and configuration produce the same result; different machines have different tokenizers available, so the result can differ. The calculation of Tokens and cost is given in the [cost document](costs.md).
