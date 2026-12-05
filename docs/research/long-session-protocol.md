# A small long-session comparison

Prepared 2026-11-07. [Research index](README.md) · [Theory](theory.md)

The comparison uses the same rule in two conditions: once at the start of a
conversation, or again on every turn. No live-model result has been produced.
The RC client tests used a local API fixture to inspect outgoing requests; those
synthetic answers are outside this comparison.

## Comparison

In A, Initial-only, the rule block precedes the first user turn.
In B, Every-turn, the identical block precedes every user turn.

The following command generates the plan locally:

```bash
python3 scripts/experiment.py --model <explicit-model-id> --output /tmp/ra-plan
```

The default plan has two seeds, 18 turns per arm and 72 requests. Paired arms
use the same model, temperature 0, task sequence and rule text. Each seed
generates synthetic status-log tasks. Replies accumulate separately in each arm,
so differences in answer length also change later history. The arm order
alternates between seeds.

The script sends repeated instructions through an API. This approximates the
injection behavior; CLAUDE.md loading and host system-reminder formatting are not
reproduced in full.

## Measurements

The rules require an opening marker, at most 80 whitespace-separated words and no
lists. Results include each condition and the combined result, grouped by arm,
seed and the early, middle and late thirds. Each reported rate includes its
numerator and denominator. Task completion is assessed alongside these checks,
since a response can contain the marker without answering the task.

Later turns include the actual preceding model replies. Byte counts and provider
Token counts establish how much context the run used. A run with no violations
in the Initial-only arm cannot demonstrate a reduction. Failed and truncated
answers remain in the results, and an interrupted run records its stopping error
alongside the partial output.

The protocol performs no automatic compaction. Reaching the context limit ends
the run with that status recorded. A higher turn count defines a separate run.
The measurements cover the stated output requirements; code quality,
authorization decisions and recall of inaccessible conversations are outside
their scope.

## Running with a provider

A provider run requires a fresh output directory, an API key supplied through
the environment, an explicit model ID and current input/output rates:

```bash
python3 scripts/experiment.py --model <explicit-model-id> \
  --output /tmp/ra-live --execute --max-usd 1 \
  --input-usd-per-million <input-price> \
  --output-usd-per-million <output-price>
```

The default plan allows 72 requests and at most 256 output tokens per answer.
Before each request, a byte-based estimate checks the remaining budget and stops
the run when necessary. The provider does not enforce this estimate; an account
limit is required for a hard spending cap. The script makes no automatic retries
and excludes API keys from plans and results.

`plan.json` records the tasks, and `responses.jsonl` records completed
observations. The full run produces `summary.json`; a failed request leaves the
partial JSONL available for inspection. `tests.test_experiment` checks the scorer
with a valid answer and with answers that omit the marker, exceed the word limit
or contain a list.

## Manual Claude Code test

The manual comparison uses new temporary projects and separate rule directories.
Both arms use a fixed model and the plan's task sequence. A stores the rule text
in the project's CLAUDE.md with RuleAnchor off. B omits those rules from CLAUDE.md
and explicitly initializes RuleAnchor with them. The test records A's loaded
memory and B's Hook output. Other instructions remain the same, with any
differences documented.

Each run starts fresh sessions and alternates the arm order. The record includes
actual replies, timestamps, model IDs, Token usage and compaction events. Early,
middle and late answers are checked without adding reminders to either arm.
Assessment uses only history that remains accessible.

Capture and Review require separate tests in a real conversation. Capture must
finish the task before proposing a lasting preference, present the exact wording
and wait for confirmation. An autonomy expansion also requires the separate
exact-phrase confirmation. Review must start from a user request, state the
available conversation range and apply only selected changes. Loading Skill
text through a fixture does not test these decisions.

## Current result

The live-provider test and long-session A/B result remain **unavailable**. The RC
used a real client and local API fixture to check that rules reached requests,
without model charges. This experiment requires its own API key and explicit
prices; an existing CLI OAuth login has not been used to run it.

中文说明：两组使用相同的规则、模型和任务，分别在初始化时注入一次或每轮注入。记录包括不同阶段的表现、失败、截断和压缩事件。目前已验证客户端中的规则传递，长期会话效果尚无新数据。
