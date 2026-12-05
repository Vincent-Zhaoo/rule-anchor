# The cost of repeating rules

[Usage guide](usage.md) · [中文](costs.zh.md)

Every injection adds the rules to the current request. If this rule set remains in the context history, later requests may send it again. The cost therefore depends on the copy added in the current turn, the copies retained in the history, caching and any change in the volume of model output. The following calculations use example rates, in US dollars per million Tokens unless stated otherwise.

## Cost is calculated from the injected text

Let `n` be the Token count of the injected text, including the notice, the selected rules, the headings and the diagnostic information; comments and rule IDs are not counted. Let the rule lengths be `l_i` and the fixed overhead be `b`; then `n = b + sum(l_i)`. The number of rules alone does not determine this value.

The offline estimate is `ceil(CJK characters * 0.6 + other characters * 0.25)`. When tiktoken and a validated vocabulary cache already exist on the machine, the counting method is recorded as `tiktoken:o200k_base` or `tiktoken:cl100k_base`; the plugin does not download a missing vocabulary. These numbers are estimates of the size of the text and are not the exact counts of the Anthropic, DeepSeek or Codex models, so they are for reference only. The request format and tool definitions also add Tokens beyond the rule text. The same counter, cache and configuration produce repeatable estimates, and the provider's usage record determines the actual cost.

For a Chinese rule set of 43 rules, the injected text is about 1,534 estimated Tokens, an average of about 35.7 per rule. The average includes the wording of this rule set and the fixed overhead; it differs for another rule set or another language. `status` shows the actual count for the current rule set.

## Two budgets, counted in characters and in Tokens

The default limits for one injection are 10,000 characters and 2,500 estimated Tokens.

The plugin selects rules one by one in file order. If the next rule would exceed either limit, that rule and every rule after it are not injected in this turn. The beginning of the injected text states the number and the IDs of the rules not injected, listing at most 10 IDs. The rule file on disk remains unchanged.

The two limits correspond to the limits of the two clients. Claude Code limits by characters: above 10,000 characters, the client writes the whole text into a session file, and the model receives only the file path and a preview of at most 2,000 characters ([Hook reference](https://code.claude.com/docs/en/hooks)). Raising `max_chars` therefore cannot bypass this limit. Codex limits by Tokens, about 2,500 by default ([Hook reference](https://learn.chatgpt.com/docs/hooks), setting `additionalContextLimit`); the plugin checks both budgets so that the client does not truncate the text itself.

If the rule set is so large that even the notice at the beginning does not fit, no rules are injected in this turn, a skip is recorded, and `status` displays it.

The number of rules that fit has no fixed value. At the same 2,500 Tokens, short rules allow several dozen entries and long rules only about a dozen; which of the character budget and the Token budget is exhausted first also depends on the rule length.

## Estimate for the next turn's input

Let the enabled injection be `n` estimated Tokens and the uncached input rate be `p`:

```text
additional input cost for this turn = n * p / 1,000,000
cost of 100 turns of the same injection = 100 * n * p / 1,000,000
```

The management script calculates this cost for the next injection. The table below uses example rates and does not represent current provider prices or model recommendations.

| Selected Tokens | At $0.30 per million | At $2 per million | At $10 per million |
| ---: | ---: | ---: | ---: |
| 250 | $0.000075 | $0.0005 | $0.0025 |
| 1,000 | $0.0003 | $0.002 | $0.01 |
| 1,780 | $0.000534 | $0.00356 | $0.0178 |
| 2,500 | $0.00075 | $0.005 | $0.025 |

Multiplying the cost of one turn by the number of turns with the same injection gives the total cost of these additional copies. When injection is disabled, the cost for the next turn is zero. Rules that are not injected add no Tokens, but the notice itself is counted as part of the injected text.

## Retained history and prompt caching

A copy of the rules may remain in the history and be sent again. Let there be `T` turns with `n` new Tokens per turn, with no compaction and no deletion; request `j` then contains `j*n` rule Tokens, and the total is:

```text
cumulative rule input = n * sum(j, j=1..T) = n * T * (T+1) / 2
```

This calculation depends on a particular history policy. The client may compact or trim earlier text. Multiplying the cost of the copy added in the current turn by `T` omits the copies that are sent again from the history. Cache rates can reduce the cost of these copies, but cached text still occupies context when it is included in a request.

According to the usage categories of the provider, the cost of one request is:

```text
cost = (U*p_uncached + H*p_cache_read + W*p_cache_write + O*p_output) / 1,000,000
```

`U`, `H`, `W` and `O` are the uncached input, cache-read input, cache-write input and output Tokens. Cache writes are counted once only when these categories match the provider's accounting. When two configurations are compared, the differences for every request must be added, including the difference in output volume. Rules may shorten an answer or lead to more explanation and more tool calls, so comparing input growth alone is not sufficient.

Caching depends on prefix matching, text position, configuration and provider policy. An earlier copy of the rules may lie in a reusable prefix, while the newest copy may not. A single edit may also change the reusable prefix of later requests. The Claude API [cache documentation](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) gives the categories and the rules for prefix reuse. Estimating the cost of a specific session requires that session's actual requests and usage records.

## Worked example

The following example fixes a set of assumptions in order to show how the cost items relate; it does not represent the price of any current model. The input rate is assumed to be $10 per million, the output rate $50 per million, the input per turn 39,062 Tokens, the output 1,500 Tokens and the rule injection 1,780 Tokens:

```text
C0 = (39,062*10 + 1,500*50) / 1,000,000 = $0.46562
D  = 1,780*10 / 1,000,000               = $0.0178
C1 = C0 + D                             = $0.48342
```

The additional copy accounts for `1,780 / 40,842 = 4.36%` of the request input. Its cost raises the original total by `D/C0 = 3.82%` and accounts for `D/C1 = 3.68%` of the new total. The two denominators describe different quantities, and the same percentage cannot serve as both. A budget of $100 corresponds to 214 and to 206 requests, a difference of 8 after rounding. This calculation holds the output volume fixed and neither includes caching nor the copies accumulated in earlier turns.

## Opportunity cost of the context window

Let `W` be the context space available after the instructions and tool overhead are reserved, `G` the context added in each turn when the rules are not refreshed, and `n` the copy of the rules added in each turn. With no compaction, a fixed output size and a retained history:

```text
turns available without refresh = floor(W/G)
turns available with refresh    = floor(W/(G+n))
```

The baseline adds no new copy of the rules. A comparison that counts the initial injection only must also deduct the initial rules from the available space. The example uses `W=1,000,000` and `n=1,780`:

| Baseline addition G per turn | Without refresh | With refresh | Rule share of added context |
| ---: | ---: | ---: | ---: |
| 1,600 | 625 | 295 | 52.7% |
| 5,000 | 200 | 147 | 26.3% |
| 10,000 | 100 | 84 | 15.1% |
| 20,000 | 50 | 45 | 8.2% |

The actual length of a session also depends on tool output, changes in answer length, compaction and the way the client handles text that it has written to a file. The one-million-Token window is an assumption used in the example, not the actual capacity of any model.

## Break-even point

Refreshing the rules has an additional cost, and the rework it avoids may offset that cost, but the required reduction depends on the original rework rate. Let `T` be the number of ordinary turns, `C` the baseline cost, `D_total` the added total cost, `f` the rework frequency, `m` the number of ordinary turns that one rework is equivalent to, and `z` the fraction of rework avoided:

```text
value of rework avoided = T * f * z * m * C
break-even condition    = T * f * z * m * C >= D_total
let r = D_total / (T*C): z >= r / (f*m)
```

Substituting the single-request assumptions of the example above, with `r=3.82286%` and `m=1.3`:

| Baseline rework frequency f | Required reduction z |
| ---: | ---: |
| 5% | 58.8% |
| 10% | 29.4% |
| 20% | 14.7% |

This corresponds to about 2.94 fewer reworks per 100 ordinary turns. These numbers do not indicate that a saving in rework has been measured. Changes in output, retention in the history, caching, human time and the actual rework rate all alter `D_total`, `m` or `C`.

## Inspecting and reducing actual usage

Claude Code shows usage through `/rule-anchor:manage-rules status`, Codex through `$rule-anchor:manage-rules status`, and either client through `status --json`; the [usage guide](usage.md) gives the command. Claude Code and Codex use different rule and configuration directories by default, so their budgets, models and prices are independent. When a management command is run directly, the client is selected with the launcher's `--client claude` or `--client codex` before the Python script path; `RULE_ANCHOR_HOME` overrides the choice of directory, and setting the same path for both clients explicitly shares the rules and the price settings.

The relevant fields are `full_tokens`, `selected_tokens`, `injected_tokens`, `rules_omitted`, `token_method`, the enabled state and the source of the price. `full_*` describes the complete rule block, `selected_*` the part selected within the budgets, and `injected_*` the amount enabled for the next turn. A saved Hook record describes an earlier execution.

`input_price` and the optional `cached_input_price` accept the current prices of the chosen provider. The model name is taken from `model` in the configuration, or from `ANTHROPIC_MODEL` when that field is empty. When the model is unknown and no price is configured, no monetary estimate is displayed. The command line calculates only the cost of uncached input and does not measure cache hits, changes in output or the cost of a whole session. `price_verified` does not mean that the provider has verified the price, and the same applies to a price supplied by the user.

Merging duplicate rules reduces the text without losing a requirement. Outdated rules can be deleted after confirmation, and Review can examine the interaction between rules. Stable wording helps prefix reuse. Compaction can reduce the copies retained in the history, at a cost and with an effect that depend on the client. Later turns still add a copy within the configured budgets.
