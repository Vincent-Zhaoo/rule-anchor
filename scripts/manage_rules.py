#!/usr/bin/env python3
"""
Deterministic rule management for RuleAnchor.

This script never interprets what the user wants: it only persists, validates
and backs up. Every write snapshots rules.txt into history/ first, so any change
can be rolled back.

Commands::

    manage_rules.py init
    manage_rules.py status [--json]
    manage_rules.py on | off
    manage_rules.py list
    manage_rules.py proposal
    manage_rules.py add {- | --file NAME | --proposal NAME | "rule text"} [--after R003]
    manage_rules.py edit R003 {- | --file NAME | --proposal NAME | "new rule text"}
    manage_rules.py remove R003 [R004 ...]
    manage_rules.py preview add {- | --file NAME | --proposal NAME | "rule text"} [--after R003]
    manage_rules.py preview edit R003 {- | --file NAME | --proposal NAME | "new rule text"}
    manage_rules.py preview remove R003 [R004 ...]
    manage_rules.py rollback [--to SNAPSHOT_FILE] [--list]
    manage_rules.py normalize
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rulelib  # noqa: E402

RED = "\033[31m"
RESET = "\033[0m"


def fail(message):
    sys.stderr.write("error: %s\n" % message)
    return 1


def load_entries_or_fail():
    text, read_error = rulelib.read_rules_text()
    if read_error:
        return None, read_error
    return rulelib.parse_rules(text), None


def fold_text(text):
    """
    Fold a multi-line text into one line.

    rules.txt holds one rule per line, so a line break inside the input would
    split one rule into two.
    """
    return " ".join(line.strip() for line in text.splitlines() if line.strip()).strip()


def resolve_text_path(value):
    """Resolve a --file argument; a relative name lives inside the RuleAnchor home."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = rulelib.home() / path
    return path


def resolve_proposal(value):
    """
    Resolve a --proposal path, refusing anything outside the proposals directory.

    :return: (path, error). Only files that resolve inside proposals_dir may be
        consumed, so a proposal can never delete something the user kept.
    """
    directory = rulelib.proposals_dir().resolve()
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = directory / path
    try:
        resolved = path.resolve()
    except OSError as exc:
        return None, "cannot resolve %s: %s" % (value, exc)
    if resolved != directory and directory not in resolved.parents:
        return None, "proposal must live inside %s" % directory
    if (resolved.parent != directory or path.is_symlink()
            or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}\.txt", resolved.name)
            or resolved.with_suffix(".rev").is_symlink()):
        return None, "proposal must be a generated .txt file directly inside %s" % directory
    return resolved, None


def rule_text(args):
    """
    Return the rule text for add, edit or preview.

    Sources, in order: --proposal, --file, "-" for stdin, the literal argument.

    --proposal names a scratch file created by the `proposal` command; it is the
    path the skills use, and it is removed after a successful write.
    --file is read-only input for anything else: the text is read and the file
    stays where it is, because a path the user typed may point at real work.

    :return: (text, error). The text is stripped and its line breaks folded.
    """
    proposal = getattr(args, "proposal", None)
    if proposal:
        path, error = resolve_proposal(proposal)
        if error:
            return "", error
        try:
            return fold_text(path.read_text(encoding="utf-8-sig")), None
        except (OSError, UnicodeError) as exc:
            return "", "cannot read %s: %s" % (path, exc)

    value = getattr(args, "text_file", None)
    if value:
        path = resolve_text_path(value)
        try:
            return fold_text(path.read_text(encoding="utf-8-sig")), None
        except (OSError, UnicodeError) as exc:
            return "", "cannot read %s: %s" % (path, exc)

    text = getattr(args, "text", None)
    if text is None:
        return "", None
    if text == "-":
        text = sys.stdin.read()
    return fold_text(text), None


def check_proposal_revision(args):
    """
    Return an error when rules.txt changed after the proposal was prepared.

    The revision was written by `proposal` next to the file. A mismatch means
    another session, or the user, edited the rule set in between, so applying
    the proposal could hit a different rule than the one the user approved.
    """
    value = getattr(args, "proposal", None)
    if not value:
        return None
    path, error = resolve_proposal(value)
    if error:
        return error
    try:
        expected = path.with_suffix(".rev").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "proposal revision is missing or unreadable; prepare a new proposal"
    if not expected:
        return "proposal revision is empty; prepare a new proposal"
    if expected != rulelib.rules_revision():
        return ("rules.txt changed after this proposal was prepared; nothing was written. "
                "Read the rules again and prepare a new proposal.")
    return None


def remove_proposal(args):
    """Delete a consumed proposal and its revision file after a successful write."""
    value = getattr(args, "proposal", None)
    if not value:
        return
    path, error = resolve_proposal(value)
    if error:
        return
    for target in (path, path.with_suffix(".rev")):
        try:
            target.unlink()
        except OSError:
            pass


def duplicate_error(entries):
    """
    Return an error message when two rules share an id, else None.

    An ambiguous id would make edit and remove act on an arbitrary one of the
    duplicates, so the write is refused until the file is fixed by hand.
    """
    duplicates = rulelib.duplicate_rule_ids(entries)
    if not duplicates:
        return None
    details = "; ".join(
        "%s on lines %s" % (rule_id, ", ".join(str(line) for line in lines))
        for rule_id, lines in duplicates
    )
    return ("duplicate rule ids: %s. Edit rules.txt so each id names one rule; "
            "nothing was written." % details)


def remember_next_id(entries):
    """
    Raise config.next_id past every id currently in the file.

    Called before a write. Without this, deleting the highest id would let the
    next add hand the same number out again, and a proposal shown earlier would
    then point at a different rule.
    """
    config, _ = rulelib.load_config()
    highest = 0
    for entry in entries:
        if entry.rule_id:
            highest = max(highest, int(entry.rule_id[1:]))
    if highest + 1 > config["next_id"]:
        config["next_id"] = highest + 1
        rulelib.save_config(config)


def injected_stats(config, text):
    """
    Measure what build_context would inject for a rule file.

    :return: the stats dict from inject.build_context.
    """
    import inject

    _, problems = rulelib.load_config()
    _, stats = inject.build_context(text, config, problems)
    stats["selected_chars"] = stats["chars"]
    stats["selected_tokens"] = stats["tokens"]
    if not config["enabled"]:
        stats.update({"chars": 0, "tokens": 0})
    return stats


def format_money(value):
    """Format a price or a cost with enough decimals for the small ones."""
    head, _, tail = ("%.6f" % value).partition(".")
    tail = tail.rstrip("0")
    if len(tail) < 2:
        tail = tail.ljust(2, "0")
    return head + "." + tail


LABEL_WIDTH = 18
BAR_WIDTH = 24


def status_line(label, value=""):
    """Format one line with the label padded to the column the status output uses."""
    prefix = (label + ":") if label else ""
    return "%-*s%s" % (LABEL_WIDTH, prefix, value)


def usage_bar(ratio):
    """Draw a bar of BAR_WIDTH cells for a ratio, clamped to one full bar."""
    filled = int(round(max(0.0, min(ratio, 1.0)) * BAR_WIDTH))
    if ratio > 0 and filled == 0:
        filled = 1
    return "[" + "█" * filled + "░" * (BAR_WIDTH - filled) + "]"


def budget_lines(config, stats):
    """
    Return the budget block: usage bar, both limits and the rule count.

    The bar tracks the token budget because that is the limit that binds first
    for Chinese rules. The first line turns red when the set no longer fits,
    which is the only case where the next turn injects fewer rules than exist.
    """
    total_rules = stats["rules"] + stats["omitted"]
    ratio = stats["full_tokens"] / float(config["max_tokens"])
    method = stats["full_token_method"] or "estimate"
    first = status_line("budget", "%s %3.0f%%  %s of %s tokens (%s)" % (
        usage_bar(ratio), ratio * 100,
        format(stats["full_tokens"], ","), format(config["max_tokens"], ","), method))
    if stats["omitted"]:
        first += "; %d rules would not be injected" % stats["omitted"]
    second = status_line("", "%s of %s characters, %d rules" % (
        format(stats["full_chars"], ","), format(config["max_chars"], ","), total_rules))
    return [paint(first, bool(stats["omitted"])), second]


def paint(text, red):
    """Colour a line red only when writing to a terminal."""
    if red and sys.stdout.isatty():
        return RED + text + RESET
    return text


def cost_lines(config, stats):
    """
    Return the cost block: per turn, per 100 turns, and the price behind them.

    The cost is multiplied by the tokens that are actually injected, not by the
    full rule set. When the budget drops rules, charging for all of them would
    report a cost the next turn never pays.

    This is an uncached input estimate. Tokenization, cache placement, cache
    writes and provider pricing can change the actual charge.
    """
    price = rulelib.price_for(config)
    if price is None:
        return [status_line("cost", "model unknown; set \"model\" or \"input_price\" in config.json")]

    model, miss, hit, currency, source = price
    per_turn = stats["tokens"] * miss / 1000000.0
    first = status_line("cost", "%s%s per turn   %s%s per 100 turns" % (
        currency, format_money(per_turn), currency, format_money(per_turn * 100)))
    price_note = "input miss %s%s per million, %s (%s)" % (
        currency, format_money(miss), model or "unknown", source)
    if stats["omitted"]:
        basis = "%s of %s tokens injected, %s" % (
            format(stats["tokens"], ","), format(stats["full_tokens"], ","), price_note)
    else:
        basis = price_note
    lines = [first, status_line("", basis)]
    if source == "table":
        lines.append(status_line("warning", "legacy bundled price is unverified; set input_price from your provider"))
    lines.append(status_line("", "estimate only; actual tokenization and cache billing depend on the host"))
    if hit is not None:
        lines.append(status_line("", "configured cached input %s%s per million; savings depend on cache hits" % (
            currency, format_money(hit))))
    return lines


def describe(entries):
    rules = rulelib.rule_entries(entries)
    unnumbered = [entry for entry in rules if not entry.rule_id]
    return rules, unnumbered


def clone_entries(entries):
    """Return an independent copy, so a preview cannot share state with a write."""
    return rulelib.parse_rules(rulelib.render_entries(entries))


def apply_add(entries, text, after=None):
    """
    Return (new_entries, new_id, error) with one rule inserted.

    The entries are copied first; the caller's list is left untouched.
    """
    entries = clone_entries(entries)
    config, _ = rulelib.load_config()
    new_id = rulelib.next_rule_id(entries, config["next_id"])
    placement = len(entries)
    if after:
        wanted = after.upper()
        index = _index_of(entries, wanted)
        if index is None:
            return None, None, "no rule with id %s" % wanted
        placement = index + 1
        while placement < len(entries) and entries[placement].kind in ("blank", "comment"):
            placement += 1

    entry = rulelib.Entry("rule", text=text, rule_id=new_id, raw="")
    if placement >= len(entries) and entries and entries[-1].kind == "rule":
        entries.append(entry)
    else:
        entries.insert(placement, entry)
    return entries, new_id, None


def apply_edit(entries, rule_id, text):
    """
    Return (new_entries, old_line, new_line, error) with one rule reworded.
    """
    entries = clone_entries(entries)
    wanted = rule_id.upper()
    index = _index_of(entries, wanted)
    if index is None:
        return None, None, None, "no rule with id %s" % wanted
    old = entries[index].render()
    entries[index].text = text
    return entries, old, entries[index].render(), None


def apply_remove(entries, rule_ids):
    """Return (new_entries, removed_lines, error) with the named rules deleted."""
    entries = clone_entries(entries)
    indexes = []
    for target in [item.upper() for item in rule_ids]:
        index = _index_of(entries, target)
        if index is None:
            return None, None, "no rule with id %s" % target
        if index not in indexes:
            indexes.append(index)
    removed = [entries[index].render() for index in sorted(indexes)]
    for index in sorted(indexes, reverse=True):
        del entries[index]
    return entries, removed, None


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def command_init(args):
    directory = rulelib.home()
    directory.mkdir(parents=True, exist_ok=True)
    config, _ = rulelib.load_config()
    path = rulelib.rules_path()
    if getattr(args, "template", None) and path.exists():
        return fail("rules.txt already exists; import a template explicitly instead")
    if getattr(args, "lang", None):
        config["lang"] = args.lang
    rulelib.save_config(config)
    if not path.exists():
        rulelib.write_text_atomic(
            path,
            "; RuleAnchor rules. One rule per line. `[R001] text` carries a stable id.\n"
            "; Lines starting with ; are comments and are never injected.\n"
            "; Headings like ## Section are kept for reading.\n"
            "\n",
        )
    if getattr(args, "template", None):
        template = Path(__file__).resolve().parents[1] / "templates" / config["lang"] / (args.template + ".txt")
        text = template.read_text(encoding="utf-8")
        rulelib.write_text_atomic(path, text)
        remember_next_id(rulelib.parse_rules(text))
    rulelib.history_dir().mkdir(parents=True, exist_ok=True)
    print("initialised %s" % directory)
    print("rules file: %s" % path)
    text, _ = rulelib.read_rules_text()
    stats = injected_stats(config, text)
    for line in budget_lines(config, stats):
        print(line)
    if stats["full_tokens"]:
        for line in cost_lines(config, stats):
            print(line)
    return 0


def command_status(args):
    config, problems = rulelib.load_config()
    text, read_error = rulelib.read_rules_text()
    entries = rulelib.parse_rules(text) if text else []
    rules, unnumbered = describe(entries)
    state = rulelib.read_state(getattr(args, "session", None))
    snapshots = rulelib.list_snapshots()
    path = rulelib.rules_path()
    stats = injected_stats(config, text)
    price = rulelib.price_for(config)
    cost = None
    if price is not None and stats["full_tokens"]:
        model, miss, hit, currency, source = price
        # The charge follows the tokens that are injected; rules dropped by the
        # budget are never sent, so they cost nothing.
        per_turn = stats["tokens"] * miss / 1000000.0
        cost = {
            "model": model,
            "currency": currency,
            "input_price": miss,
            "cached_input_price": hit,
            "price_source": source,
            "price_verified": False,
            "billing_basis": "uncached input estimate; actual cache billing may differ",
            "per_turn": per_turn,
            "per_100_turns": per_turn * 100,
        }

    payload = {
        "enabled": config["enabled"],
        "home": str(rulelib.home()),
        "rules_file": str(path),
        "rules_file_exists": path.exists(),
        "rule_count": len(rules),
        "unnumbered": len(unnumbered),
        "rules_file_chars": len(text),
        "revision": rulelib.rules_revision(),
        "full_chars": stats["full_chars"],
        "full_tokens": stats["full_tokens"],
        "selected_chars": stats["selected_chars"],
        "selected_tokens": stats["selected_tokens"],
        "injected_rule_count": stats["rules"] if config["enabled"] else 0,
        "state_scope": "session" if getattr(args, "session", None) else "latest across all sessions",
        "duplicate_ids": rulelib.duplicate_rule_ids(entries),
        "injected_chars": stats["chars"],
        "injected_tokens": stats["tokens"],
        "token_method": stats["full_token_method"],
        "max_chars": config["max_chars"],
        "max_tokens": config["max_tokens"],
        "over_budget": stats["over"],
        "rules_omitted": stats["omitted"],
        "cost": cost,
        "lang": config["lang"],
        "history_snapshots": len(snapshots),
        "latest_snapshot": snapshots[0].name if snapshots else None,
        "last_inject": state,
        "config_problems": problems,
        "read_problem": read_error,
        "python": "%s (%s)" % (sys.version.split()[0], sys.executable),
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("enabled:          %s" % ("yes" if config["enabled"] else "no"))
    print("home:             %s" % payload["home"])
    print("rules file:       %s%s" % (path, "" if path.exists() else "  (missing)"))
    print("rules:            %d%s" % (len(rules), "" if not unnumbered
                                      else "  (%d without an id, run normalize)" % len(unnumbered)))
    print("rules file size:  %d chars" % len(text))
    for line in budget_lines(config, stats):
        print(line)
    if config["max_chars"] > rulelib.CLAUDE_DIRECT_CONTEXT_CHARS:
        print("warning:          max_chars %s is above Claude Code's %s character threshold;"
              " if additionalContext exceeds it, the whole block is spilled to a session file"
              " and the model receives its path and a preview (up to 2,000 characters)"
              % (format(config["max_chars"], ","),
                 format(rulelib.CLAUDE_DIRECT_CONTEXT_CHARS, ",")))
    if stats["full_tokens"]:
        for line in cost_lines(config, stats):
            print(line)
    print("next injection:   %d rules, %d chars, %d tokens (current configuration)" % (
        payload["injected_rule_count"], stats["chars"], stats["tokens"]))
    print("record scope:     %s; emission is not proof of model compliance" % payload["state_scope"])
    if payload["duplicate_ids"]:
        print("warning:          duplicate rule IDs; fix rules.txt before writing")
    if state:
        print("record client:    %s" % state.get("client", "unknown (older record)"))
        if state.get("rules_revision") and state["rules_revision"] != payload["revision"]:
            print("record stale:     rules have changed since this hook result")
        if state.get("ok"):
            skipped = state.get("skipped")
            detail = "%s rules, %d chars" % (state.get("rules", 0), state.get("chars", 0))
            if state.get("tokens") is not None:
                detail += ", %d tokens" % state["tokens"]
            if state.get("rules_omitted"):
                detail += ", %d rules omitted" % state["rules_omitted"]
            stamp = state.get("ts") or "unknown time"
            session = state.get("session_id")
            if session:
                stamp += " [session %s]" % session[:8]
            print("last injection:   %s, %s%s"
                  % (stamp, detail,
                     "  (skipped: %s)" % skipped if skipped else ""))
        else:
            print("last injection:   FAILED at %s" % state.get("ts"))
            print("                  %s" % state.get("error"))
    else:
        print("last injection:   no record available (not proof that the hook never ran)")
    print("history:          %d snapshots%s"
          % (len(snapshots), "" if not snapshots else " (newest %s)" % snapshots[0].name))
    if unnumbered:
        print("warning:          %d rules have no [R###] id. They are injected as written;"
              " run `normalize` to assign ids." % len(unnumbered))
    for problem in problems:
        print("config problem:   %s" % problem)
    if read_error:
        print("read problem:     %s" % read_error)
    return 0


def command_switch(args, enabled):
    config, problems = rulelib.load_config()
    if config["enabled"] == enabled:
        print("already %s" % ("on" if enabled else "off"))
        return 0
    config["enabled"] = enabled
    rulelib.save_config(config)
    print("injection %s from the next turn" % ("on" if enabled else "off"))
    for problem in problems:
        print("config problem ignored: %s" % problem)
    return 0


def command_list(args):
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    printed = 0
    for entry in entries:
        if entry.kind == "heading":
            print(entry.render())
        elif entry.kind == "rule" and entry.text:
            printed += 1
            print("%-8s %s" % (entry.rule_id or "(none)", entry.text))
    print("--")
    print("%d rules in %s" % (printed, rulelib.rules_path()))
    return 0


def command_proposal(args):
    """
    Create a uniquely named, empty proposal file and print its path.

    The name carries a timestamp and a random suffix, so two sessions preparing
    proposals at the same time cannot overwrite each other. The current rules
    revision is stored beside it, and the write refuses when rules.txt changes
    before the proposal is applied.
    """
    directory = rulelib.proposals_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    while True:
        path = directory / ("%s-%s.txt" % (stamp, os.urandom(3).hex()))
        if not path.exists():
            break
    rulelib.write_text_atomic(path, "")
    rulelib.write_text_atomic(path.with_suffix(".rev"), rulelib.rules_revision() + "\n")
    print(path)
    return 0


def command_add(args):
    text, error = rule_text(args)
    if error:
        return fail(error)
    if not text:
        return fail("rule text is empty")
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    error = check_proposal_revision(args)
    if error:
        return fail(error)

    remember_next_id(entries)
    plan, new_id, error = apply_add(entries, text, args.after)
    if error:
        return fail(error)

    result = _commit(plan, "add", "+ [%s] %s" % (new_id, text))
    remove_proposal(args)
    return result


def command_edit(args):
    text, error = rule_text(args)
    if error:
        return fail(error)
    if not text:
        return fail("rule text is empty")
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    error = check_proposal_revision(args)
    if error:
        return fail(error)
    remember_next_id(entries)
    plan, old, new, error = apply_edit(entries, args.rule_id, text)
    if error:
        return fail(error)
    result = _commit(plan, "edit", "- %s\n+ %s" % (old, new))
    remove_proposal(args)
    return result


def command_remove(args):
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    remember_next_id(entries)
    plan, removed, error = apply_remove(entries, args.rule_ids)
    if error:
        return fail(error)
    result = _commit(plan, "remove", "\n".join("- %s" % line for line in removed))
    remove_proposal(args)
    return result


def command_preview_add(args):
    text, error = rule_text(args)
    if error:
        return fail(error)
    if not text:
        return fail("rule text is empty")
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    plan, new_id, error = apply_add(entries, text, args.after)
    if error:
        return fail(error)
    print("+ [%s] %s" % (new_id, text))
    return _print_preview(entries, plan)


def command_preview_edit(args):
    text, error = rule_text(args)
    if error:
        return fail(error)
    if not text:
        return fail("rule text is empty")
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    plan, old, new, error = apply_edit(entries, args.rule_id, text)
    if error:
        return fail(error)
    print("- %s\n+ %s" % (old, new))
    return _print_preview(entries, plan)


def command_preview_remove(args):
    entries, error = load_entries_or_fail()
    if error:
        return fail(error)
    error = duplicate_error(entries)
    if error:
        return fail(error)
    plan, removed, error = apply_remove(entries, args.rule_ids)
    if error:
        return fail(error)
    print("\n".join("- %s" % line for line in removed))
    return _print_preview(entries, plan)



def batch_plan(entries, operations):
    """Validate the entire batch in memory; a bad operation changes nothing."""
    if not isinstance(operations, list) or not operations:
        raise ValueError("operations must be a non-empty JSON array")
    plan = clone_entries(entries)
    summaries = []
    allocated = int(rulelib.next_rule_id(entries, rulelib.load_config()[0]["next_id"])[1:])
    for op in operations:
        if not isinstance(op, dict):
            raise ValueError("each operation must be an object")
        action = op.get("action")
        if action in ("add", "edit"):
            value = op.get("text")
            if not isinstance(value, str) or not fold_text(value):
                raise ValueError("%s requires non-empty text" % action)
            text = fold_text(value)
            if action == "add":
                # Keep a batch-local floor even if a later op removes this ID.
                new_id = "R%03d" % allocated
                allocated += 1
                after = op.get("after")
                index = _index_of(plan, str(after).upper()) if after else len(plan) - 1
                if after and index is None:
                    raise ValueError("no rule with id %s" % after)
                plan.insert(index + 1, rulelib.Entry("rule", text=text, rule_id=new_id))
                summaries.append("+ [%s] %s" % (new_id, text))
            else:
                plan, old, changed, error = apply_edit(plan, str(op.get("id", "")), text)
                if error:
                    raise ValueError(error)
                summaries.append("- %s\n+ %s" % (old, changed))
        elif action == "remove":
            ids = op.get("ids")
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                raise ValueError("remove requires a non-empty ids array")
            plan, removed, error = apply_remove(plan, ids)
            if error:
                raise ValueError(error)
            summaries.extend("- %s" % line for line in removed)
        else:
            raise ValueError("unknown batch action: %s" % action)
    return plan, summaries, allocated


def command_batch(args):
    source = getattr(args, "proposal", None)
    if source:
        path, error = resolve_proposal(source)
        if error:
            return fail(error)
    else:
        path = resolve_text_path(args.text_file)
    entries, error = load_entries_or_fail()
    if error or duplicate_error(entries):
        return fail(error or duplicate_error(entries))
    raw = path.read_text(encoding="utf-8-sig")
    if getattr(args, "import_rules", False):
        imported = rulelib.parse_rules(raw)
        error = duplicate_error(imported)
        if error:
            return fail(error)
        operations = [{"action": "add", "text": e.text} for e in rulelib.rule_entries(imported)]
    else:
        payload = json.loads(raw)
        operations = payload.get("operations") if isinstance(payload, dict) else payload
    plan, summaries, allocated = batch_plan(entries, operations)
    if args.command == "preview":
        print("\n".join(summaries))
        return _print_preview(entries, plan)
    # Reserve every observed ID, including removed and intermediate batch IDs.
    remember_next_id(entries + [rulelib.Entry("rule", text="reserved", rule_id="R%03d" % (allocated - 1))])
    result = _commit(plan, "batch", "\n".join(summaries) + "\n%d operations applied atomically" % len(operations))
    remove_proposal(args)
    return result


def command_normalize(args):
    text, read_error = rulelib.read_rules_text()
    if read_error:
        return fail(read_error)
    entries_before = rulelib.parse_rules(text)
    error = duplicate_error(entries_before)
    if error:
        return fail(error)
    remember_next_id(entries_before)
    config, _ = rulelib.load_config()
    new_text, changed = rulelib.normalize_text(text, config["next_id"])
    if not changed:
        print("no change: every rule already has an id")
        return 0
    entries = rulelib.parse_rules(new_text)
    added = [entry for entry in entries if entry.kind == "rule" and entry.rule_id]
    return _commit(entries, "normalize", "%d rules now carry ids, highest %s"
                   % (len(added), rulelib.next_rule_id(entries)))


def command_rollback(args):
    snapshots = rulelib.list_snapshots()
    if args.list:
        if not snapshots:
            print("no snapshots yet")
            return 0
        for snapshot in snapshots:
            print(snapshot.name)
        return 0
    if not snapshots:
        return fail("no snapshots yet, nothing to roll back to")

    if args.to:
        name = args.to
        if name != Path(name).name or not name.endswith(".txt"):
            return fail("snapshot name must be a plain .txt file name inside history/")
        directory = rulelib.history_dir().resolve()
        target = (directory / name).resolve()
        if target.parent != directory:
            return fail("snapshot name must stay inside history/")
        if not target.exists():
            return fail("snapshot not found: %s" % args.to)
    else:
        target = snapshots[0]

    restored = target.read_text(encoding="utf-8-sig")
    error = duplicate_error(rulelib.parse_rules(restored))
    if error:
        return fail(error)
    current, error = load_entries_or_fail()
    if error:
        return fail(error)
    previous = rulelib.snapshot("pre-rollback")
    remember_next_id(current + rulelib.parse_rules(restored))
    rulelib.write_text_atomic(rulelib.rules_path(), restored)
    config, _ = rulelib.load_config()
    rulelib.prune_history(config["history_limit"])
    print("restored %s into %s" % (target.name, rulelib.rules_path()))
    if previous:
        print("previous state saved as %s" % previous.name)
    text, _ = rulelib.read_rules_text()
    stats = injected_stats(config, text)
    for line in budget_lines(config, stats):
        print(line)
    if stats["full_tokens"]:
        for line in cost_lines(config, stats):
            print(line)
    return 0


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _index_of(entries, rule_id):
    for index, entry in enumerate(entries):
        if entry.kind == "rule" and entry.rule_id == rule_id:
            return index
    return None


def _size_text(stats):
    """Describe a rule set by full size, and by injected size when they differ."""
    text = "%s tokens" % format(stats["full_tokens"], ",")
    if stats["omitted"]:
        text += " (%s injected)" % format(stats["tokens"], ",")
    return "%s, %d rules" % (text, stats["rules"] + stats["omitted"])


def _print_preview(before, after):
    """
    Print the size change a write would make. Nothing is written.

    Both sizes come from the same measurement the injection uses. When the set
    is over budget, the full size and the injected size differ, and the delta
    line reports both: a rule added past the cut costs nothing per turn.
    """
    config, _ = rulelib.load_config()
    current = injected_stats(config, rulelib.render_entries(before))
    proposed = injected_stats(config, rulelib.render_entries(after))
    delta_full = proposed["full_tokens"] - current["full_tokens"]
    delta_injected = proposed["tokens"] - current["tokens"]
    print(status_line("current", _size_text(current)))
    print(status_line("proposed", _size_text(proposed)))
    if proposed["omitted"] or current["omitted"] or not config["enabled"]:
        print(status_line("delta", "%+d tokens full, %+d injected per turn"
                          % (delta_full, delta_injected)))
    else:
        print(status_line("delta", "%+d tokens per turn, %+d per 100 turns"
                          % (delta_full, delta_full * 100)))
    if proposed["omitted"]:
        print(status_line("warning", "%d rules would not be injected at this size"
                          % proposed["omitted"]))
    return 0


def _commit(entries, reason, summary):
    """Snapshot, then write the rendered entries and report what changed."""
    config, _ = rulelib.load_config()
    snapshot = rulelib.snapshot(reason)
    remember_next_id(entries)
    text = rulelib.render_entries(entries)
    rulelib.write_text_atomic(rulelib.rules_path(), text)
    rulelib.prune_history(config["history_limit"])
    print(summary)
    print("--")
    print("saved %s" % rulelib.rules_path())
    if snapshot:
        print("snapshot %s" % snapshot.name)
    stats = injected_stats(config, text)
    for line in budget_lines(config, stats):
        print(line)
    if stats["full_tokens"]:
        for line in cost_lines(config, stats):
            print(line)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="manage_rules.py",
        description="Manage RuleAnchor rules. Writes snapshot rules.txt first.",
    )
    sub = parser.add_subparsers(dest="command")

    init = sub.add_parser("init", help="create the home directory and an empty rules file")
    initial = init.add_mutually_exclusive_group()
    initial.add_argument("--empty", action="store_true", help="choose empty rules (default)")
    initial.add_argument("--template", choices=("starter", "coding", "writing"))
    init.add_argument("--lang", choices=("en", "zh"))
    init.set_defaults(func=command_init)

    status = sub.add_parser("status", help="show switch, rules, sizes and the last injection")
    status.add_argument("--json", action="store_true", help="print machine readable JSON")
    status.add_argument("--session", help="read the hook record for this exact session ID")
    status.set_defaults(func=command_status)

    on = sub.add_parser("on", help="inject rules from the next turn")
    on.set_defaults(func=lambda args: command_switch(args, True))

    off = sub.add_parser("off", help="stop injecting rules")
    off.set_defaults(func=lambda args: command_switch(args, False))

    listing = sub.add_parser("list", help="print every rule with its id")
    listing.set_defaults(func=command_list)

    add = sub.add_parser("add", help="append a rule, or insert it after another rule")
    add.add_argument("text", nargs="?",
                     help="rule text, or - to read stdin; omit when using --file")
    add.add_argument("--file", dest="text_file",
                     help="read the text from this file; the file is left in place")
    add.add_argument("--proposal", help="read and consume a file made by the proposal command")
    add.add_argument("--after", help="insert right after this rule id")
    add.set_defaults(func=command_add)

    edit = sub.add_parser("edit", help="replace the text of one rule")
    edit.add_argument("rule_id")
    edit.add_argument("text", nargs="?",
                      help="rule text, or - to read stdin; omit when using --file")
    edit.add_argument("--file", dest="text_file",
                      help="read the text from this file; the file is left in place")
    edit.add_argument("--proposal", help="read and consume a file made by the proposal command")
    edit.set_defaults(func=command_edit)

    remove = sub.add_parser("remove", help="delete one or more rules")
    remove.add_argument("rule_ids", nargs="+")
    remove.add_argument("--proposal", help="revision-bearing approval file; its text is not applied")
    remove.set_defaults(func=command_remove)

    normalize = sub.add_parser("normalize", help="assign ids to rules that lack one")
    normalize.set_defaults(func=command_normalize)

    proposal = sub.add_parser("proposal", help="create a proposal file and print its path")
    proposal.set_defaults(func=command_proposal)

    preview = sub.add_parser("preview",
                             help="show the size change a write would make, without writing")
    preview_actions = preview.add_subparsers(dest="preview_action")

    preview_add = preview_actions.add_parser("add")
    preview_add.add_argument("text", nargs="?",
                             help="rule text, or - to read stdin; omit when using --file")
    preview_add.add_argument("--file", dest="text_file")
    preview_add.add_argument("--proposal")
    preview_add.add_argument("--after")
    preview_add.set_defaults(func=command_preview_add)

    preview_edit = preview_actions.add_parser("edit")
    preview_edit.add_argument("rule_id")
    preview_edit.add_argument("text", nargs="?",
                              help="rule text, or - to read stdin; omit when using --file")
    preview_edit.add_argument("--file", dest="text_file")
    preview_edit.add_argument("--proposal")
    preview_edit.set_defaults(func=command_preview_edit)

    preview_remove = preview_actions.add_parser("remove")
    preview_remove.add_argument("rule_ids", nargs="+")
    preview_remove.add_argument("--proposal", help="check the revision of an approval file")
    preview_remove.set_defaults(func=command_preview_remove)

    rollback = sub.add_parser("rollback", help="restore a previous rules.txt")
    rollback.add_argument("--to", help="snapshot file name inside history/")
    rollback.add_argument("--list", action="store_true", help="list snapshots and exit")
    rollback.set_defaults(func=command_rollback)

    for commands, name in ((sub, "batch"), (preview_actions, "batch"),
                           (sub, "import"), (preview_actions, "import")):
        batch = commands.add_parser(name, help="apply an atomic batch or import one rule per line")
        sources = batch.add_mutually_exclusive_group(required=True)
        sources.add_argument("--file", dest="text_file", help="read-only input file")
        sources.add_argument("--proposal", help="revision-bearing generated proposal")
        batch.set_defaults(func=command_batch, import_rules=(name == "import"))

    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (OSError, ValueError):
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    sources = [getattr(args, "text", None) is not None,
               bool(getattr(args, "text_file", None)), bool(getattr(args, "proposal", None))]
    if sum(sources) > 1:
        return fail("choose only one text source: literal/stdin, --file, or --proposal")
    try:
        # One transaction spans read/plan/revision check/snapshot/write. Read-only
        # commands stay usable even when the home directory cannot be written.
        if args.command in ("status", "list") or (args.command == "rollback" and args.list):
            return args.func(args)
        with rulelib.write_lock():
            error = check_proposal_revision(args)
            if error:
                return fail(error)
            config, problems = rulelib.load_config()
            if problems and args.command != "preview":
                return fail("config.json must be repaired before writing: " + "; ".join(problems))
            return args.func(args)
    except (OSError, UnicodeError, ValueError) as exc:
        return fail(str(exc))


if __name__ == "__main__":
    sys.exit(main())
