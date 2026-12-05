#!/usr/bin/env python3
"""
RuleAnchor injection hook (Claude Code and Codex UserPromptSubmit).

Reads the user's rules.txt and config.json, then prints one JSON object whose
additionalContext carries the rules for this turn. Nothing else happens here:
no network, no model call, no writes to rules.txt.

Each turn the script also overwrites last_inject.json with the outcome: when it
ran, how many rules went in, how many characters and tokens, whether the budget
forced any rule out, and why it skipped or failed. That record is what
`rules status` reads, because a hook that fails leaves no trace in the
conversation.

Exit code is always 0. Diagnostics use additionalContext when they fit the configured budgets, otherwise
stderr. State records are best-effort when the data directory is writable.
"""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rulelib  # noqa: E402  (path setup must come first)

WRAPPER = {
    "en": {
        "header": "[rule-anchor] Standing rules the user keeps for this and every later turn, "
                  "including long conversations after compaction.",
        "footer": "If this turn shows a clear, durable change in what the user expects (an "
                  "explicit long-term instruction, or the same correction repeated), you may call "
                  "the rule-anchor:capture-deviation skill to propose a rule change. The rule "
                  "file changes only after the user confirms.",
        "truncated": "[rule-anchor] rules.txt is over the injection budget: {chars} characters, "
                     "{tokens} tokens, against limits of {max_chars} characters and {max_tokens} "
                     "tokens. {kept} of {total} rules were injected; left out: {ids}. Review or "
                     "shorten rules, or adjust the chosen budgets. Omitted rules remain on disk.",
        "config_problem": "[rule-anchor] config.json problem: {problem}",
        "read_problem": "[rule-anchor] {problem}",
        "missing": "[rule-anchor] rules.txt is missing at {path}, so no rules were injected. "
                   "Ask the user to initialize rules with the rule-anchor:manage-rules skill or restore the file.",
    },
    "zh": {
        "header": "[rule-anchor] 用户自己维护的长期规则，在对话变长或上下文被压缩之后仍然适用。",
        "footer": "如果本轮出现明确的长期偏好（用户给出了长期指令，或反复纠正同一类行为），"
                  "可以调用 rule-anchor:capture-deviation 提出规则修改建议。"
                  "规则文件的任何修改都需要用户确认。",
        "truncated": "[rule-anchor] 规则文件超出注入预算：{chars} 字、{tokens} token，"
                     "上限为 {max_chars} 字、{max_tokens} token。本轮注入 {kept}/{total} 条，"
                     "未注入：{ids}。可审查或缩短规则，也可调整预算；未注入规则仍保留在磁盘上。",
        "config_problem": "[rule-anchor] config.json 存在问题：{problem}",
        "read_problem": "[rule-anchor] {problem}",
        "missing": "[rule-anchor] 找不到 {path}，本轮没有注入规则。"
                   "用户需要通过 rule-anchor:manage-rules 初始化规则，或恢复该文件。",
    },
}


def words_for(config):
    return WRAPPER[config["lang"]] if config["lang"] in WRAPPER else WRAPPER["en"]


def compose_body(entries, words):
    """Turn entries into injected text, without the diagnostic lines."""
    body = []
    for entry in entries:
        if entry.kind == "rule" and entry.text:
            # The [R###] prefix stays in rules.txt and is dropped here: the model
            # follows the sentence, not the number, and the number costs tokens
            # every turn. `rules list` shows both when a human needs the id.
            body.append(entry.text)
        elif entry.kind == "heading":
            if body:
                body.append("")
            body.append(entry.render())
    return "\n".join([words["header"], ""] + body + ["", words["footer"]])


def assemble(entries, words, notes, notice=None):
    """Put the diagnostic lines, if any, above the injected text."""
    context = compose_body(entries, words)
    prefix = list(notes)
    if notice:
        prefix.append(notice)
    if prefix:
        context = "\n".join(prefix) + "\n\n" + context
    return context


def entries_through(entries, kept):
    """Return the entries up to and including the last rule that was kept."""
    if not kept:
        return []
    last = kept[-1]
    for index, entry in enumerate(entries):
        if entry is last:
            return entries[:index + 1]
    return list(entries)


def omitted_ids(rules):
    """Name the rules left out, capped so the notice itself stays small."""
    ids = [entry.rule_id or "(unnumbered)" for entry in rules]
    if len(ids) > 10:
        return ", ".join(ids[:10]) + ", +%d more" % (len(ids) - 10)
    return ", ".join(ids)


def build_context(text, config, problems):
    """
    Compose the text injected for this turn.

    Rules are kept in file order until the budget is used up. A rule set over
    the limit is not sent whole: the platform applies its own truncation, so
    the tail is dropped here and the notice names the rules left out. The rule
    file is never modified.

    :return: (context, stats). Stats describes what is injected (chars, tokens,
        rules), what was left out (omitted) and the size before truncation
        (full_chars, full_tokens).
    """
    words = words_for(config)
    entries = rulelib.parse_rules(text)
    rules = rulelib.rule_entries(entries)
    notes = [words["config_problem"].format(problem=problem) for problem in problems]
    duplicates = rulelib.duplicate_rule_ids(entries)
    if duplicates:
        notes.append("[rule-anchor] duplicate rule IDs: %s; repair rules.txt before managing it."
                     % ", ".join(item[0] for item in duplicates))

    full_context = assemble(entries, words, notes) if rules else "\n".join(notes)
    full = rulelib.measure(full_context)
    stats = {
        "rules": len(rules),
        "chars": full["chars"],
        "tokens": full["tokens"],
        "token_method": full["token_method"],
        "omitted": 0,
        "over": False,
        "full_chars": full["chars"],
        "full_tokens": full["tokens"],
        "full_token_method": full["token_method"],
    }
    if not rules or rulelib.within_budget(full, config):
        return full_context, stats

    kept = []
    context = full_context
    for count in range(len(rules) - 1, -1, -1):
        kept = rules[:count]
        notice = words["truncated"].format(
            chars=full["chars"],
            tokens=full["tokens"],
            max_chars=config["max_chars"],
            max_tokens=config["max_tokens"],
            kept=count,
            total=len(rules),
            ids=omitted_ids(rules[count:]),
        )
        candidate = assemble(entries_through(entries, kept), words, notes, notice)
        if rulelib.within_budget(rulelib.measure(candidate), config):
            context = candidate
            break
    else:
        # Try the notice alone when an empty wrapper still does not fit.
        # If it too exceeds the budget, the final guard emits no context.
        kept = []
        context = "\n".join(notes + [words["truncated"].format(
            chars=full["chars"],
            tokens=full["tokens"],
            max_chars=config["max_chars"],
            max_tokens=config["max_tokens"],
            kept=0,
            total=len(rules),
            ids=omitted_ids(rules),
        )])

    if not rulelib.within_budget(rulelib.measure(context), config):
        # A diagnostic must not silently bypass a user-defined tiny budget.
        # The hook records the omission and reports it on stderr instead.
        context = ""
    measured = rulelib.measure(context)
    stats.update({
        "rules": len(kept),
        "chars": measured["chars"],
        "tokens": measured["tokens"],
        "token_method": measured["token_method"],
        "omitted": len(rules) - len(kept),
        "over": True,
    })
    return context, stats


def diagnose(message):
    """A closed diagnostic stream must not retry an already emitted context."""
    try:
        sys.stderr.write(message)
    except (OSError, ValueError):
        pass


def emit(context, config):
    """Emit at most one bounded additionalContext, including diagnostics.

    Token limits use rulelib's reported proxy counter; character limits count
    the actual final string. Both apply after all wrapper/notice composition.
    """
    if not context.strip():
        return False
    if not rulelib.within_budget(rulelib.measure(context), config):
        diagnose("[rule-anchor] final context exceeds configured budget; output omitted\n")
        return False
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": context,
        }
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return True


def read_payload():
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return {}
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def finish(state):
    # Recording happens after emission. Its failure must not produce a second
    # JSON object or turn a successfully emitted rule block into an error block.
    try:
        error = rulelib.write_state(state)
    except Exception as exc:  # noqa: BLE001 - diagnostics must not block a prompt
        error = "cannot record injection state (%s)" % type(exc).__name__
    if error:
        diagnose("[rule-anchor] %s\n" % error)


def report_error(state, problem, context, config):
    emitted = emit(context, config)
    measurement = rulelib.measure(context) if emitted else rulelib.measure("")
    state.update({"ok": False, "error": problem, "rules": 0,
                  "chars": measurement["chars"], "tokens": measurement["tokens"],
                  "skipped": None if emitted else "budget"})
    if not emitted:
        diagnose("[rule-anchor] %s\n" % problem)
    finish(state)


def main():
    started = time.time()
    payload = read_payload()  # drain stdin so the writer never blocks

    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    state = {"ts": stamp, "client": os.environ.get("RULE_ANCHOR_CLIENT", "unknown")}
    config = dict(rulelib.DEFAULT_CONFIG)
    # The state file is shared by every session. Keeping the id lets `status`
    # say which session the record belongs to, instead of leaving the reader to
    # guess whether the last injection was theirs.
    session = payload.get("session_id")
    if isinstance(session, str) and session:
        state["session_id"] = session

    try:
        config, problems = rulelib.load_config()
        state["enabled"] = bool(config["enabled"])
        state["rules_revision"] = rulelib.rules_revision()

        if not config["enabled"]:
            state.update({"ok": True, "skipped": "disabled", "rules": 0, "chars": 0})
            finish(state)
            return

        text, read_error = rulelib.read_rules_text()
        if not rulelib.rules_path().exists():
            context = words_for(config)["missing"].format(path=rulelib.rules_path())
            report_error(state, "rules.txt missing", context, config)
            return
        if read_error:
            problems = list(problems) + [read_error]
            if not text:
                context = words_for(config)["read_problem"].format(problem=read_error)
                report_error(state, read_error, context, config)
                return

        context, stats = build_context(text, config, problems)
        if not context.strip():
            state.update({"ok": True, "skipped": "budget" if stats["over"] else "empty",
                          "rules": 0, "chars": 0, "tokens": 0,
                          "rules_omitted": stats["omitted"], "over_budget": stats["over"]})
            if stats["over"]:
                diagnose("[rule-anchor] budget too small for rules or notice; no context emitted\n")
            finish(state)
            return

        emitted = emit(context, config)
        state.update({
            "ok": True,
            "skipped": None if emitted else "budget",
            "rules": stats["rules"] if emitted else 0,
            "chars": stats["chars"] if emitted else 0,
            "tokens": stats["tokens"] if emitted else 0,
            "token_method": stats["token_method"],
            "rules_omitted": stats["omitted"] + (0 if emitted else stats["rules"]),
            "over_budget": stats["over"] or not emitted,
            "ms": int((time.time() - started) * 1000),
        })
        finish(state)
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        problem = "%s: %s" % (type(exc).__name__, exc)
        try:
            report_error(state, problem, "[rule-anchor] injection failed: %s" % problem, config)
        except Exception:  # noqa: BLE001 - stdout may itself be closed
            pass



if __name__ == "__main__":
    main()
    sys.exit(0)
