# Architecture — v0.1.0

[Design](DESIGN.md) · [Commands and configuration](usage.md) ·
[Budget and billing model](costs.md) · [Compatibility](COMPATIBILITY.md) ·
[Research evidence](research/README.md)

The Hook reads rules and adds them to the current request. The manager writes
confirmed changes. Both use the file operations in `rulelib.py`, and all persistent
data remains in local files.

## Components and production entrypoints

| Component | Source | Responsibility |
| --- | --- | --- |
| Claude Code adapter | [manifest](../.claude-plugin/plugin.json), [hooks.json](../hooks/hooks.json) | The configuration registers one UserPromptSubmit command using `CLAUDE_PLUGIN_ROOT`. |
| Codex adapter | [manifest](../.codex-plugin/plugin.json), [codex.json](../hooks/codex.json) | The configuration registers one UserPromptSubmit command using `PLUGIN_ROOT` and `additionalContextLimit: 0`. |
| Shared launcher | [launcher.sh](../scripts/launcher.sh) | The launcher tries `python3`, `python`, then `py -3`, and checks for a working Python 3.8+ interpreter. |
| Injection | [inject.py](../scripts/inject.py) | The script reads input, configuration and rules, selects the context, emits JSON and records the result. |
| Deterministic manager | [manage_rules.py](../scripts/manage_rules.py) | The script reads, previews, edits, imports, batches, snapshots and restores rules. |
| Shared helpers | [rulelib.py](../scripts/rulelib.py) | The module supplies paths, configuration parsing, rule parsing, atomic writes, locks, Token estimates, snapshots and status records. |
| Agent entrypoints | [manage-rules](../skills/manage-rules/SKILL.md), [Capture](../skills/capture-deviation/SKILL.md), [Review](../skills/review-rules/SKILL.md) | The Skills interpret management requests or propose rule changes. Their writes use the same manager. |

## Prompt execution flow

```mermaid
flowchart TD
    P[Submitted user prompt] --> H[UserPromptSubmit]
    H --> L[launcher.sh --hook or --codex-hook]
    L --> I[inject.main]
    I --> C[load_config and read_rules_text]
    C --> B[build_context: parse, measure, select prefix]
    B --> E[Emit hookSpecificOutput.additionalContext]
    E --> S[Record session and directory emission state]
    E --> M[Host supplies context to model]
```

`read_payload` consumes stdin and accepts a JSON object. Malformed input leaves
session metadata unavailable. `main` loads the configuration on each Prompt and
records a skip when injection is disabled. Missing or unreadable rules produce an
error diagnostic.

For readable rules, `build_context` retains the text and headings, removes IDs and
comments, and selects complete rules in file order within the character and
estimated Token budgets. If some rules do not fit, the notice identifies omitted
IDs while leaving the file unchanged. Empty rules produce no wrapper. A budget
that cannot hold even the omission notice produces no context and records a skip.

Before output, `emit` checks the complete string against both budgets, including
error diagnostics. Content that exceeds a budget is omitted from stdout, with the
reason reported through stderr and the status record. A failed status write also
uses stderr without emitting a second context. The [cost document](costs.md)
explains the budgets and counting method.

The JSON contains `hookEventName: UserPromptSubmit` and `additionalContext`.
The client controls message placement and long-string handling. Core ends its work
after injection and recording; it has no Stop Hook or answer-rewriting step.
`off` stops later injections, while earlier copies may remain in conversation
history. The plugin does not forward the main session's Hook text to child agents.

## Client adapters

Each manifest selects one Hook file containing a complete, quoted shell command.
Claude Code uses `CLAUDE_PLUGIN_ROOT` and `--hook`; Codex uses `PLUGIN_ROOT` and
`--codex-hook`. Both invoke the same launcher, Python script and management library.
The launcher selects `claude` for `--hook` and `codex` for `--codex-hook`, and the
status record identifies that client. Claude defaults to `~/.claude/rule-anchor`;
Codex defaults to `~/.codex/rule-anchor`. `RULE_ANCHOR_HOME` overrides either path.
Each default directory has independent rules, configuration, history, proposals,
session records and locks. The update does not move or copy existing data.

The stdin object contains `session_id`, `hook_event_name` and the submitted Prompt.
Core uses the session ID to identify the record and does not save the Prompt.
Both adapters emit `hookSpecificOutput.additionalContext`. Disabled injection and
empty rules produce no rule context. Codex uses `additionalContextLimit: 0`, so
RuleAnchor's final character and estimated Token checks determine the output size.
The local Token counter remains an estimate of the model's count.

In the Codex CLI 0.167.0 test, the root portable manifest described in OpenAI's
documentation installed and exposed Skills, but `hooks/list` returned no Hooks.
The package therefore uses the supported `.codex-plugin/plugin.json` compatibility
manifest and omits root `plugin.json`. The
[compatibility document](COMPATIBILITY.md#manifest-selection) records the tested
versions and distribution limits.

The three Skill definitions and templates remain shared. Their management commands
call `launcher.sh --client CLIENT <script> [arguments]`. The agent replaces `CLIENT`
with `claude` in Claude Code or `codex` in Codex; the launcher rejects an unreplaced
placeholder. The flag belongs to the launcher, before the Python script path.
Without a flag or `RULE_ANCHOR_CLIENT`, a direct script call defaults to Claude
for compatibility. Claude Code
expands the plugin-root placeholder, while Codex resolves it from the loaded
`SKILL.md` path. The management command explicitly selects the client because a
later shell tool call need not inherit the Hook's environment.

## Data relationships

The [configuration section](usage.md#initialization-and-configuration) lists the
files and defaults. The selected client determines the default data directory;
an explicit `RULE_ANCHOR_HOME` takes priority. A new Codex directory is initialized
only after the user chooses empty rules, a template or an import. Existing Claude
rules remain untouched. Both clients can deliberately share a directory by setting
the same override, in which case they also share its switch, budgets and history.
A managed change uses the files in that selected directory as follows:

```mermaid
flowchart LR
    R[rules.txt] --> V[Rule revision]
    V --> P[proposal.txt plus .rev]
    P --> K[Preview and revision check]
    K --> A[Approved manager operation]
    R --> S[Pre-change history snapshot]
    S --> A
    A --> N[Replaced rules.txt]
    S --> RB[rollback]
    RB --> N
    C[config.json: next_id and settings] --> A
```

- **Rules** reside in `rules.txt`. The parser accepts UTF-8 BOM and unnumbered
  lines. Duplicate IDs cause a Hook warning and prevent managed edits.
- **Revision** is `sha256(rules_file_bytes)[:16]`, stored as `rules_revision`.
  A missing file uses the digest of empty bytes. A changed digest identifies
  changed rule bytes; restoring identical bytes restores the same revision.
  The digest identifies rule bytes; it covers neither configuration nor user approval.
- **Proposal** is a newly allocated timestamp/random `.txt` under `proposals/`,
  accompanied by a `.rev` file containing the revision at allocation time.
  `resolve_proposal` accepts generated filenames directly within that directory
  and rejects symlinks or paths outside it. A missing, empty or changed revision
  prevents preview and application. The host Write tool writes the proposal text;
  the text is never inserted into a Shell command. `--file` reads a separate user
  file and retains it.
- **ID reservation** uses `next_id` and IDs found in the rules. Deletion,
  normalization, rollback and intermediate batch removals retain the highest
  observed allocation. An ID manually added and removed before any manager read
  cannot be remembered. Imports assign fresh local IDs.
- **Snapshot** contains the rules before a managed write and resides in `history/`.
  Rollback saves the current rules before restoring a snapshot. Configuration is
  outside this history, and manual editor saves do not create snapshots.

The agent obtains approval before invoking add, edit, remove or batch operations.
The CLI performs the requested write without independently verifying that approval.
The [security policy](../SECURITY.md) and [high-risk classification](../HIGH_RISK.md)
describe those responsibilities; the revision check detects changes to the file.

## Concurrent managers and write failures

`manage_rules.main` holds `rulelib.write_lock` while planning, checking revisions
and applying changes, including proposal allocation and previews. The lock uses
`fcntl.flock` on POSIX and a byte lock through `msvcrt` on Windows, with a bounded
wait. `status`, `list` and history listing do not acquire it, so they may observe
different stages of a concurrent write.

`batch_plan` validates all selected changes in memory. `_commit` then snapshots
the rules, reserves IDs and replaces `rules.txt` once. `write_text_atomic` writes a
unique temporary file in the same directory, flushes and fsyncs it, then calls
`os.replace`. Failure removes the temporary file when possible.

Snapshot failure stops replacement. Replacement failure retains the original
rules and proposal. ID reservation may already have advanced when a later step
fails, so gaps are permitted. A successful write consumes the internal proposal
and its sidecar; failed cleanup or history pruning can leave older files behind.
These steps do not form one multi-file transaction and cannot guarantee recovery
from every power loss. Manual editors do not acquire the manager lock, so editor
saves and managed writes should not run concurrently.

## Multiple sessions and diagnostic state

After emission, the Hook may write a hashed-session record in `sessions/` and
`last_inject.json` within the selected rule directory. Unique temporary filenames
prevent concurrent writes from sharing a temporary file. These records do not use the manager lock and are
written separately. Concurrent sessions can therefore leave the directory's latest
record different from an individual session's record. A failed write is reported through stderr.

`status --session ID` reads that session's record in the selected directory.
Default Status reads that directory's latest record and labels its scope. Separate
client defaults do not share records; an explicitly shared override does. Status
distinguishes complete rules, selected rules and the amount enabled for the next
injection, and marks a changed revision
as stale. Each record contains the client, session ID, sizes, revision and result,
without the submitted Prompt or rule text. A record confirms what the script
emitted; host receipt and model adherence require separate evidence. A missing
record does not identify whether the Hook ran or failed before saving.

## Failure handling and boundaries

| Condition | Current behavior |
| --- | --- |
| No working Python 3.8+ | Both Hook modes exit zero. Claude receives the existing diagnostic context; Codex reports stderr because the launcher cannot read or measure the configured budget without Python. Manager mode exits nonzero. Missing Bash prevents the launcher from running. |
| Invalid config | The Hook reports invalid fields and uses their defaults; the manager refuses writes. A damaged enabled field can fall back to enabled. |
| Invalid UTF-8 / unreadable rules | The Hook reports an error, and the manager refuses writes that require reading the rules. |
| Duplicate rule IDs | Injection warns, and managed edits refuse the ambiguous IDs. |
| Stale/missing proposal revision | Preview and application refuse the proposal and retain it for inspection. |
| Snapshot or rules replacement failure | The manager preserves the original rules, reports the failure and retains the proposal input. |
| History-pruning / proposal-cleanup failure | Cleanup proceeds when possible; older local files may remain. |

`inject.py` exits zero even after an internal failure. Its JSON, stderr and
recorded `ok` / `skipped` fields describe the result. Injected rules reach the model
provider with the Prompt. Hook and manager code make no model API calls or network
requests; optional experiment scripts use a separate, explicitly enabled live mode.

## Compatibility and verification

The [compatibility matrix](COMPATIBILITY.md) records client versions, installation
methods and test results. Local API fixtures check loading, Hook execution,
outgoing requests and file operations. They do not test real-model adherence.
Extension backend tests are separate from panel interaction and native
Windows/macOS tests. The [panel checks](release/2026-11-08-extension-panels.md)
also verified local marketplace installation, Skill discovery, injection and
next-turn edits in both VS Code extensions. Codex Hook review was completed in
the actual interface. Capture and Review workflows remain outside those checks.

The [historical client report](release/2026-11-08-client-compatibility.md) records
the original failure and temporary-copy tests before the adapter was added.
[Usage](usage.md#installation-and-hook-review) describes installation and lifecycle
commands, and [Contributing](../CONTRIBUTING.md) lists reproducible offline checks.
[build_release.py](../scripts/build_release.py) packages only the declared public
files, including both manifests, both Hook files and the shared Skills.
