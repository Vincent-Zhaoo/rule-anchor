# Theory: context availability, position and instruction salience

[Design](../DESIGN.md) · [Architecture](../ARCHITECTURE.md) ·
[Research records](README.md) · [Paired evaluation protocol](long-session-protocol.md)

Updated 2026-11-08. A rule can remain in context while having little effect on an
answer. The following sections explain why that distinction matters, which
research findings relate to it, and what RuleAnchor still needs to measure.
Experiment methods and results remain in their separate reports.

## Autoregressive context processing

An autoregressive language model generates an answer through successive
conditional predictions:

```text
P(y1, ..., ym | context) = product_j P(yj | context, y1, ..., y(j-1))
```

In a typical causal Transformer decoder, masked self-attention can use preceding
positions. Positional information and learned attention affect how those
representations contribute to each prediction. The KV cache reuses computed
key/value states during generation, as described in the
[Transformers cache explanation](https://huggingface.co/docs/transformers/main/cache_explanation).
Adding text to a Prompt changes the prediction context without updating model
weights.

This describes common decoder inference rather than unpublished provider internals.
The original Transformer paper introduced attention and causal masking in an
encoder-decoder translation model.
[Vaswani et al., *Attention Is All You Need*, 2017](https://arxiv.org/abs/1706.03762).

## Information can be present without being used well

Rule adherence involves three separate conditions:

1. The client includes the instruction in the current request.
2. The model uses the information effectively at that position and for that task.
3. The generated behavior satisfies the instruction.

A loaded file or successful Hook can help verify the first condition. It does not
establish the other two. Contradictions, ambiguous wording, distracting material
and task demands can affect the answer even when the rule remains in context.
Compaction may remove or alter earlier text, which is a separate issue from how
the model uses text that is still present. Attention weights alone do not measure
rule adherence.

Position effects also vary. Both primacy and recency effects have been observed:
information near the beginning or end can be used more effectively than
information elsewhere. Their strength depends on the model, task and arrangement.
These findings do not establish a universal decline in attention with distance.

## Published evidence and its limits

| Primary source | What was investigated | Relevance and limit |
| --- | --- | --- |
| Liu et al., [*Lost in the Middle: How Language Models Use Long Contexts*](https://arxiv.org/abs/2307.03172), 2023 | The experiments varied information position in multi-document question answering and key/value retrieval. | Performance often favored the beginning or end over the middle. This motivates testing rule placement, but does not measure coding-agent adherence or every current model. |
| Hsieh et al., [*Found in the Middle: Calibrating Positional Attention Bias Improves Long Context Utilization*](https://arxiv.org/abs/2406.16008), 2024 | The study examined positional attention bias and a calibration method for using long contexts. | The attention patterns help explain the studied retrieval results. They do not establish a universal monotonic distance curve or guarantee that RuleAnchor improves adherence. |
| Zhou et al., [*Instruction-Following Evaluation for Large Language Models*](https://arxiv.org/abs/2311.07911), 2023 | The evaluation used verifiable instructions and reproducible scoring. | It supports evaluating explicit requirements against the generated answer. It does not test RuleAnchor or establish that repetition always helps. |

These studies provide reasons to test rule placement. Their tasks and measurements
differ from the standing rules and long coding conversations considered here.

## Host loading and RuleAnchor's intervention

Claude Code documents how it loads CLAUDE.md, including imports and scope.
The role and loading behavior of AGENTS.md depend on the client. Reading either
file puts its content into a conversation; following it remains a model behavior.
[Official Claude Code memory documentation](https://code.claude.com/docs/en/memory).

A `UserPromptSubmit` Hook can provide `hookSpecificOutput.additionalContext` before
Claude processes a Prompt. RuleAnchor reads the latest rule file at that time and
adds the complete rules selected within its budgets. The client determines message
formatting and placement. The text retains its role as a user preference rather
than acquiring System Prompt priority. For large outputs, a file path and preview
also deliver less direct text than the complete rule block.
[Official hooks reference](https://code.claude.com/docs/en/hooks).

RuleAnchor's hypothesis is that repeating important rules in the current turn
may make them more likely to affect the answer. This is the intended meaning of
**instruction salience** here. The proposed experiment measures behavior; the
project has not measured attention weights. Repetition also uses Tokens and can
increase contradictions, unnecessary confirmation, rigid formatting or answer
length. Some models or tasks may show little benefit, and adherence remains
uncertain.

## What RuleAnchor has and has not measured

[The research index](README.md) separates the initial 20-task writing study, the
later community/rule-block report and the long-session protocol that has not been
executed. Each document retains its methods, sample and limits. The
[dated RC report](../release/2026-11-07-rc-report.md) records client transport tests.
A local API fixture can verify that rules reach a request; its synthetic reply
cannot establish model reasoning or adherence.

The proposed comparison keeps rule text, model and task sequence fixed. One
condition supplies rules only at the start, while the other repeats them each
turn. It retains failed runs and examines early, middle and late stages, recording
task completion alongside rule violations. A baseline with no violations leaves
no observed improvement for repetition to demonstrate. The documentation migration
produced no live-model result for long sessions.

The original README described attention as decreasing with distance and made
unqualified claims about System Prompt snapshots. Those statements are not used
as current technical facts. Loading depends on client version. Published position effects motivate repeated
injection; the proposed RuleAnchor comparison tests whether it changes adherence.

中文摘要：规则进入请求、模型利用规则和回答满足规则是三个不同的结果。长上下文研究
说明了位置可能影响信息利用，为每轮重新注入提供了研究动机。RuleAnchor 尚无
长期会话中的规则遵从改善数据，具体实验与限制见[研究索引](README.md)。
