# Design

[Product overview](../README.md) · [Theory](research/theory.md) ·
[Architecture](ARCHITECTURE.md) · [Costs](costs.md)

RuleAnchor separates two tasks: reminding the model of an existing rule and
deciding whether that rule should change. This document explains that choice and
the responsibilities of the three components in v0.1.0. The
[Research](research/README.md) documents retain the experiments and their results.

## Why the user has to repeat a preference

An agent may use the wrong format, ask again about an agreed workflow, or keep
following a rule after the user's preference has changed. Repeating the same
correction takes time and interrupts the work. RuleAnchor stores lasting
requirements in a rule file for each Harness and reads that file again on each
submitted Prompt.

A rule may remain in conversation history while having less effect on a later
answer. Position is one possible reason; unclear wording, contradictory
instructions and a difficult task can produce the same result. RuleAnchor
controls when rules are read and helps maintain their wording. It does not
identify the cause of each failure to follow an instruction.

## Complement existing instruction mechanisms

The original design proposed the following division of responsibilities. The
arrangement can vary with the client and the user's workflow.

| Mechanism | Useful responsibility | Boundary |
| --- | --- | --- |
| Host system instructions and permissions | The host defines tool identity, platform policy and execution permissions. | RuleAnchor adds text within those controls. |
| CLAUDE.md / AGENTS.md or client equivalents | These files record project conventions, collaboration requirements and background. | Each client determines when it loads and rereads them. |
| Project memory or notes | These record decisions, environment details, progress and other project information. | A requirement from one task does not automatically become a lasting preference. |
| RuleAnchor | The rule file records behavioral requirements selected for repetition on each Prompt. | Each injection uses context and depends on the model following the text. |

This division keeps project information separate from preferences that may apply
across projects. Within a Harness, a requirement is easier to maintain in one
place. Several copies
with different wording can contradict each other, and RuleAnchor gives its copy
no additional System Prompt priority.

## Why refresh on each submitted prompt

`UserPromptSubmit` runs when the user submits a message. RuleAnchor reads the
current file at that point, so a saved edit becomes available on the next Prompt.
The update does not depend on the model deciding to reread the file or the client
compacting the conversation. The Hook reads the file, selects complete rules
within the budgets and emits context without calling a model.

Repeated injection adds input Tokens and may leave several copies in the retained
history. Short rules therefore leave more context for the task. Whether refreshing
those rules improves adherence requires a [separate test](research/theory.md).

## Why three components and two layers

Reading files and applying budgets can be handled by a script. Interpreting a
correction requires the conversation and the user's decision. The two layers
keep those tasks separate.

- **RuleAnchor Core** contains the Hook and the manager used by `manage-rules`.
  It reads rules, applies budgets, handles switches, reports status and writes
  approved changes.
- **DeviationCapture** checks a clear lasting instruction or repeated correction
  against existing rules. It finishes the current task, then places at most one
  proposed change at the end of the reply.
- **RuleReview** starts at the user's request. It checks the current rules for
  omissions, outdated requirements, contradictions, repetition, ambiguity,
  unnecessary length and scope. It also checks whether a rule's own wording
  follows the standard that the rule requires.

Capture addresses a particular correction; Review examines the complete set and
interactions between rules. Within a Harness, both read its selected rule file
and use the same manager for
writes. Claude Code and Codex share the implementation and templates, but use
separate rule directories by default. Rules, budgets and switches can differ
between the two Harnesses. An explicit `RULE_ANCHOR_HOME` can still select a shared
directory. Existing data is neither moved nor copied, and a new Codex set requires
an explicit initialization choice. Review can use only the conversation currently available to the agent,
including any limits caused by compaction or unavailable earlier sessions.

## User authority and confirmation

The user decides which preferences to keep. Empty rules remain an option, and a
template is loaded only after explicit selection. Reports of common community
problems can motivate investigation, but their frequency alone does not justify
adding a rule.

Before proposing a change, the analysis Skill reads the existing rules. A covered
preference needs no addition; a refinement normally changes an existing rule.
A contradiction requires revising, narrowing or deleting the conflicting text.
The proposal shows the current text, proposed text, supporting conversation and
Token change calculated by the script. Writing waits for confirmation. The CLI
executes the operation supplied to it; confirmation is the agent's responsibility.

Rules that grant greater autonomy remain the user's decision. For these changes,
the Skills explain the permitted operations and a concrete risk, include the
required reporting clause and obtain initial agreement. The agent then repeats
the exact rule and risk and waits for a separate standalone `I confirm` /
`我确认`. The [existing high-risk definition](../HIGH_RISK.md) determines the
operations covered by this process. The host's permission mode, sandbox and
system policies continue to control execution.

## Quality, size and cost are coupled

A useful rule states when it applies and what would violate it. Repeated
requirements can be merged, broad wording can be narrowed, and an outdated rule
can be removed after approval. This keeps the file focused on requirements that
continue to matter.

Rule count alone does not determine size. A few long rules can use more Tokens
than many short rules, and the wrapper and notices also use the budget. `status`
and `preview` show the selected amount. The seven-rule Starter is an optional
template, not a tested minimum. The [template documentation](../templates/README.md)
explains its choices and possible side effects.

The original README suggested “10–20 rules” and estimated that “over 60 cannot
fit.” Actual selection depends on wording and the configured budgets. The
[cost model](costs.md) therefore compares the cost of repeating a rule with the
cost of the problem it is intended to reduce. A productivity gain still requires
measurement.
