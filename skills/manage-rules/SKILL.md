---
name: manage-rules
description: Manages the user's RuleAnchor rules when the user asks about their state, contents, size or per-turn cost, or requests the rules to be enabled, paused, added, edited, deleted or restored.
argument-hint: init | status | on | off | list | add | edit | remove | rollback | normalize | batch | import
---

The agent runs the bundled management script for rule changes. All managed writes
go through this script. The agent must not use Read/Write/Edit to change
`rules.txt` or `config.json` when the script supports the operation.

Claude Code expands `${CLAUDE_PLUGIN_ROOT}` in the examples. In Codex, the agent
must resolve the plugin root from this loaded `SKILL.md` path: the root is two
levels above the skill's directory. The agent substitutes that absolute path
while keeping the quotes. A separate shell tool call may not inherit the Hook's
environment variables.

Every management call in this Skill must select the active client. The agent
replaces the bare `CLIENT` placeholder with `claude` in Claude Code or `codex` in
Codex before execution. The launcher rejects an unreplaced `CLIENT`. `--client`
belongs to `launcher.sh` and precedes the Python script path; it is not a
`manage_rules.py` option. A direct script call defaults to Claude when neither a flag nor
`RULE_ANCHOR_CLIENT` selects a client. Skill commands must still use the explicit
flag when managing Codex rules.

Claude defaults to `~/.claude/rule-anchor`, and Codex defaults to
`~/.codex/rule-anchor`. `RULE_ANCHOR_HOME` overrides either default. The files,
switches and budgets are independent unless the user explicitly points both
clients at the same directory. Existing rules are not moved or copied. A new
Codex directory requires explicit initialization with empty rules, a selected
template or a user-requested import.

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh" --client CLIENT \
  "${CLAUDE_PLUGIN_ROOT}/scripts/manage_rules.py" <command> [arguments]
```

The launcher probes for a working Python 3.8+ interpreter using the same logic as
the Hook. Bash must be on PATH; Windows uses Git Bash. A missing runtime must be
reported rather than bypassed.

`$ARGUMENTS` contains the user's request. The agent maps it to one command:

| The user wants | Run |
| :- | :- |
| first-time setup | The user chooses Empty, Starter or a file, and the language. The agent then runs `init --empty` or `init --template starter --lang en` / `zh`. A template must not be selected silently. |
| to know whether rules are on, how many, how big, what the last turn injected | `status` |
| rules on | `on` |
| rules off | `off` |
| to see the rules | `list` |
| a new rule | `add --proposal <path>` (see below) |
| to reword a rule | `edit R003 --proposal <path>` (see below) |
| to delete rules | `remove R003 R007 --proposal <path>` after preview and confirmation |
| multiple edits or imported rules | `preview batch --proposal <path>`, then `batch --proposal <path>` after approval; or explicit user file via `import --file <path>` |
| an earlier version back | `rollback --list`, then `rollback --to <snapshot>` |
| ids assigned to hand-typed rules | `normalize` |

Rule text is written to a file with the Write tool and read by the script,
without appearing as a shell argument. The sequence is:

1. The agent runs `proposal`, which returns a fresh path under the proposals directory.
2. The agent writes the text to that path exactly as supplied by the user.
3. The matching preview presents the exact rule text and cost delta. User confirmation is required before `add --proposal <path>` or `edit R003 --proposal <path>`. A direct request to persist exact wording counts as confirmation; a correction alone does not. Permission changes require the separate risk disclosure and exact-phrase confirmation defined in capture-deviation and review-rules. Silence is not approval.
4. After a successful write, the script deletes the generated proposal.

`--file` reads text while retaining the source. It applies when the user identifies
a file that must remain in place.

Quotes, backticks, `$` and shell-like lines remain file content. A fixed-delimiter
heredoc is prohibited because a matching line in the rule text would terminate
the heredoc and expose subsequent lines to the shell. A single-rule operation
folds line breaks into spaces, since `rules.txt` stores one rule per line.

`preview` uses the proposed command's arguments, for example
`preview add --proposal <path>`. It reports current and proposed Token counts
and their difference without writing rules. The agent uses these figures when
reporting a change's cost.

The response follows these requirements:

- A state question requires `status` before the response; counts must come from the script.
- After a write, the agent quotes the script's exact change line and snapshot name.
- The response includes the script's budget block: usage bar, Token count, character count and estimated per-turn cost. Omitted IDs must be reported. Review, shortening or a user-selected budget change may be proposed; raising `max_chars` beyond the host's direct-context threshold requires an explanation of file spilling. The agent must not change budgets or remove rules silently.
- The user's rule text passes through unchanged, without rewording, translation or summarization. If no text was supplied, the agent requests it instead of inventing wording.
- A nonzero script exit ends the operation. Its stderr is shown unchanged, and the agent must not substitute a manual file edit.
- `add` appends by default. `add --after R004 --proposal <path>` applies only to a user-requested position.
- The response uses the user's language and describes the change rather than the script's implementation.

For multiple changes, the Write tool places one JSON object with an `operations`
array in the generated proposal. Operations use `{"action":"add","text":"..."}`,
`{"action":"edit","id":"R003","text":"..."}` or
`{"action":"remove","ids":["R004"]}`. Preview and application must use the same
batch. The script validates it in full, writes once and saves one snapshot.
An intervening rule edit invalidates the proposal; the agent must reread the
rules and obtain approval for a revised plan.

Status separates the current configuration from a past Hook record. The default
record is the latest across sessions using the selected rule directory. It can be described as the current
session's result only when the IDs match; `status --session <id>` selects a
known session. An emission record does not establish model adherence. Manual
edits take effect on the next prompt without creating snapshots.
