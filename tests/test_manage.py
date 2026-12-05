"""Tests for manage_rules.py, the only writer of the rule files."""

import json
import unittest
from pathlib import Path

from tests.support import HomeTestCase


class InitTests(HomeTestCase):

    def test_init_creates_home_config_and_rules(self):
        result = self.manage("init")
        self.assertIn("initialised", result.stdout)
        self.assertTrue(self.config_file.exists())
        self.assertTrue(self.rules_file.exists())
        self.assertTrue(self.history_dir.exists())
        self.assertEqual(json.loads(self.config_file.read_text(encoding="utf-8"))["enabled"], True)

    def test_init_does_not_overwrite_existing_rules(self):
        self.write_rules("[R001] keep me\n")
        self.manage("init")
        self.assertIn("keep me", self.rules_text())


class AddTests(HomeTestCase):

    def test_add_assigns_sequential_ids(self):
        self.write_rules("; header\n## 用词\n")
        self.manage("add", "first rule")
        self.manage("add", "second rule")
        self.assertEqual(self.rules_text(), "; header\n## 用词\n[R001] first rule\n[R002] second rule\n")

    def test_add_after_puts_the_rule_in_place(self):
        self.write_rules("[R001] one\n[R002] two\n")
        self.manage("add", "between", "--after", "R001")
        self.assertEqual(self.rules_text(), "[R001] one\n[R003] between\n[R002] two\n")

    def test_add_after_unknown_id_fails_without_writing(self):
        self.write_rules("[R001] one\n")
        result = self.manage("add", "x", "--after", "R099", expect=1)
        self.assertIn("no rule with id R099", result.stderr)
        self.assertEqual(self.rules_text(), "[R001] one\n")

    def test_add_rejects_empty_text(self):
        self.write_rules("[R001] one\n")
        result = self.manage("add", "   ", expect=1)
        self.assertIn("empty", result.stderr)

    def test_add_snapshots_the_previous_version(self):
        self.write_rules("[R001] one\n")
        self.manage("add", "two")
        snapshots = list(self.history_dir.glob("*.txt"))
        self.assertEqual(len(snapshots), 1)
        self.assertIn("[R001] one", snapshots[0].read_text(encoding="utf-8"))
        self.assertNotIn("two", snapshots[0].read_text(encoding="utf-8"))


class EditRemoveTests(HomeTestCase):

    def test_edit_replaces_only_that_rule(self):
        self.write_rules("[R001] one\n[R002] two\n")
        self.manage("edit", "R002", "two, reworded")
        self.assertEqual(self.rules_text(), "[R001] one\n[R002] two, reworded\n")

    def test_edit_unknown_id_fails_without_writing(self):
        self.write_rules("[R001] one\n")
        self.manage("edit", "R404", "x", expect=1)
        self.assertEqual(self.rules_text(), "[R001] one\n")

    def test_remove_deletes_every_given_id(self):
        self.write_rules("[R001] one\n[R002] two\n[R003] three\n")
        self.manage("remove", "R001", "R003")
        self.assertEqual(self.rules_text(), "[R002] two\n")

    def test_remove_unknown_id_writes_nothing(self):
        self.write_rules("[R001] one\n")
        self.manage("remove", "R001", "R404", expect=1)
        self.assertEqual(self.rules_text(), "[R001] one\n")

    def test_remove_is_case_insensitive(self):
        self.write_rules("[R001] one\n")
        self.manage("remove", "r001")
        self.assertEqual(self.rules_text(), "")


class DuplicateIdTests(HomeTestCase):
    """An id that names two rules cannot be edited, removed or renumbered."""

    def test_edit_refuses_duplicate_ids(self):
        self.write_rules("[R001] one\n[R001] two\n")
        result = self.manage("edit", "R001", "changed", expect=1)
        self.assertIn("duplicate rule ids", result.stderr)
        self.assertIn("R001 on lines 1, 2", result.stderr)
        self.assertEqual(self.rules_text(), "[R001] one\n[R001] two\n")

    def test_add_refuses_duplicate_ids(self):
        self.write_rules("[R001] one\n[R001] two\n")
        result = self.manage("add", "three", expect=1)
        self.assertIn("duplicate rule ids", result.stderr)
        self.assertEqual(self.rules_text(), "[R001] one\n[R001] two\n")

    def test_remove_refuses_duplicate_ids(self):
        self.write_rules("[R001] one\n[R001] two\n")
        result = self.manage("remove", "R001", expect=1)
        self.assertIn("duplicate rule ids", result.stderr)
        self.assertEqual(self.rules_text(), "[R001] one\n[R001] two\n")

    def test_normalize_refuses_duplicate_ids(self):
        self.write_rules("[R001] one\n[R001] two\nplain\n")
        result = self.manage("normalize", expect=1)
        self.assertIn("duplicate rule ids", result.stderr)

    def test_reading_the_rules_still_works(self):
        self.write_rules("[R001] one\n[R001] two\n")
        self.assertIn("R001", self.manage("list").stdout)


class StdinTextTests(HomeTestCase):
    """Rule text arrives on stdin so the shell cannot mangle it."""

    def test_add_keeps_quotes_backticks_and_dollar_signs(self):
        self.write_rules("[R001] one\n")
        text = '使用 "双引号"、`反引号` 和 $HOME'
        self.manage("add", "-", input=text)
        self.assertIn(text, self.rules_text())

    def test_edit_keeps_quotes_backticks_and_dollar_signs(self):
        self.write_rules("[R001] one\n")
        text = '改为 $PATH `x` "y"'
        self.manage("edit", "R001", "-", input=text)
        self.assertIn(text, self.rules_text())

    def test_line_breaks_in_stdin_are_folded(self):
        self.manage("add", "-", input="first line\nsecond line\n")
        self.assertIn("[R001] first line second line", self.rules_text())


class FileTextTests(HomeTestCase):
    """Rule text written to a file cannot be altered by shell syntax."""

    def test_add_reads_the_text_from_a_file_and_leaves_it_alone(self):
        self.write_rules("[R001] one\n")
        text = '第一行 "引号" `反引号` $HOME\n第二行'
        (self.home / "notes.txt").write_text(text, encoding="utf-8")
        self.manage("add", "--file", "notes.txt")
        self.assertIn('第一行 "引号" `反引号` $HOME 第二行', self.rules_text())
        self.assertTrue((self.home / "notes.txt").exists())

    def test_edit_reads_the_text_from_a_file(self):
        self.write_rules("[R001] one\n")
        (self.home / "proposal.txt").write_text("改后 $PATH `x`", encoding="utf-8")
        self.manage("edit", "R001", "--file", "proposal.txt")
        self.assertIn("[R001] 改后 $PATH `x`", self.rules_text())

    def test_a_missing_file_fails_without_writing(self):
        self.write_rules("[R001] one\n")
        result = self.manage("add", "--file", "nope.txt", expect=1)
        self.assertIn("cannot read", result.stderr)
        self.assertEqual(self.rules_text(), "[R001] one\n")

    def test_a_failed_write_keeps_the_file(self):
        self.write_rules("[R001] one\n")
        (self.home / "proposal.txt").write_text("text", encoding="utf-8")
        self.manage("add", "--file", "proposal.txt", "--after", "R099", expect=1)
        self.assertTrue((self.home / "proposal.txt").exists())


class ProposalTests(HomeTestCase):
    """A proposal owns a unique name and the rules revision it was based on."""

    def prepare(self, text):
        path = Path(self.manage("proposal").stdout.strip().splitlines()[-1])
        path.write_text(text, encoding="utf-8")
        return path

    def test_add_consumes_the_proposal_and_its_revision(self):
        self.write_rules("[R001] one\n")
        path = self.prepare("来自提案的规则")
        self.manage("add", "--proposal", str(path))
        self.assertIn("来自提案的规则", self.rules_text())
        self.assertFalse(path.exists())
        self.assertFalse(path.with_suffix(".rev").exists())

    def test_two_proposals_get_different_names(self):
        first = self.manage("proposal").stdout.strip()
        second = self.manage("proposal").stdout.strip()
        self.assertNotEqual(first, second)

    def test_a_proposal_outside_the_directory_is_refused(self):
        self.write_rules("[R001] one\n")
        outside = self.home / "outside.txt"
        outside.write_text("text", encoding="utf-8")
        result = self.manage("add", "--proposal", str(outside), expect=1)
        self.assertIn("proposal must live inside", result.stderr)
        self.assertTrue(outside.exists())

    def test_a_changed_rules_file_refuses_the_proposal(self):
        self.write_rules("[R001] one\n")
        path = self.prepare("two")
        self.write_rules("[R001] one\n[R002] other\n")
        result = self.manage("add", "--proposal", str(path), expect=1)
        self.assertIn("changed after this proposal", result.stderr)
        self.assertNotIn("two", self.rules_text())
        self.assertTrue(path.exists())


class PreviewTests(HomeTestCase):
    """preview reports the size change and touches nothing."""

    def test_preview_add_reports_the_delta_and_writes_nothing(self):
        self.write_rules("[R001] one\n")
        result = self.manage("preview", "add", "two")
        self.assertIn("current:", result.stdout)
        self.assertIn("proposed:", result.stdout)
        self.assertIn("delta:", result.stdout)
        self.assertEqual(self.rules_text(), "[R001] one\n")
        self.assertEqual(list(self.history_dir.glob("*.txt")), [])

    def test_preview_remove_still_shows_the_rule(self):
        text = "[R001] 一条较长的规则，用来产生可比较的 token 差量\n"
        self.write_rules(text)
        result = self.manage("preview", "remove", "R001")
        self.assertIn("delta:", result.stdout)
        self.assertEqual(self.rules_text(), text)

    def test_preview_reports_both_sizes_when_over_budget(self):
        rules = "".join("[R%03d] 规则内容测试 %d\n" % (i, i) for i in range(1, 201))
        self.write_rules(rules)
        self.write_json("config.json", {"max_tokens": 300})
        result = self.manage("preview", "add", "新增一条")
        self.assertIn("injected", result.stdout)
        self.assertIn("delta:", result.stdout)

    def test_preview_does_not_delete_the_input_file(self):
        self.write_rules("[R001] one\n")
        (self.home / "proposal.txt").write_text("two", encoding="utf-8")
        self.manage("preview", "add", "--file", "proposal.txt")
        self.assertTrue((self.home / "proposal.txt").exists())


class IdReuseTests(HomeTestCase):
    """Deleting a rule must not let its id be handed to a different rule."""

    def test_a_deleted_id_is_not_handed_out_again(self):
        self.write_rules("[R001] one\n[R002] two\n")
        self.manage("remove", "R002")
        self.manage("add", "three")
        self.assertIn("[R003] three", self.rules_text())

    def test_a_hand_typed_high_id_moves_the_counter(self):
        self.write_rules("[R009] nine\n")
        self.manage("add", "ten")
        self.assertIn("[R010] ten", self.rules_text())


class BudgetDisplayTests(HomeTestCase):

    def test_a_write_reports_the_token_budget(self):
        result = self.manage("add", "one rule")
        self.assertIn("budget:", result.stdout)
        self.assertIn("of 2,500 tokens", result.stdout)
        self.assertIn("█", result.stdout)

    def test_status_reports_tokens_in_json(self):
        self.write_rules("[R001] one\n")
        payload = json.loads(self.manage("status", "--json").stdout)
        self.assertGreater(payload["injected_tokens"], 0)
        self.assertEqual(payload["max_tokens"], 2500)
        self.assertFalse(payload["over_budget"])

    def test_status_marks_a_rule_set_that_does_not_fit(self):
        self.write_rules("[R001] " + "x" * 6000 + "\n")
        self.write_json("config.json", {"max_tokens": 100})
        payload = json.loads(self.manage("status", "--json").stdout)
        self.assertTrue(payload["over_budget"])
        self.assertGreater(payload["rules_omitted"], 0)

    def test_status_warns_above_the_platform_character_limit(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", {"max_chars": 20000})
        self.assertIn("above Claude Code", self.manage("status").stdout)

    def test_status_is_quiet_at_the_default_character_limit(self):
        self.write_rules("[R001] one\n")
        self.assertNotIn("above Claude Code", self.manage("status").stdout)

    def test_cost_uses_the_injected_tokens_not_the_full_set(self):
        rules = "".join("[R%03d] 规则内容测试 %d\n" % (i, i) for i in range(1, 201))
        self.write_rules(rules)
        self.write_json("config.json", {"max_tokens": 300, "model": "deepseek-flash"})
        payload = json.loads(self.manage("status", "--json").stdout)
        self.assertGreater(payload["rules_omitted"], 0)
        self.assertLess(payload["injected_tokens"], 300)
        expected = payload["injected_tokens"] * 0.30 / 1000000.0
        self.assertAlmostEqual(payload["cost"]["per_turn"], expected, places=12)

    def test_status_shows_the_session_of_the_last_injection(self):
        self.write_json("last_inject.json", {
            "ts": "2026-11-05T10:00:00", "ok": True, "rules": 1, "chars": 10,
            "session_id": "abcdef1234567890",
        })
        self.assertIn("[session abcdef12]", self.manage("status").stdout)

    def test_status_prices_a_known_model(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", {"model": "deepseek-flash"})
        self.assertIn("per turn", self.manage("status").stdout)

    def test_status_says_when_the_model_is_unknown(self):
        self.write_rules("[R001] one\n")
        self.env.pop("ANTHROPIC_MODEL", None)
        self.assertIn("model unknown", self.manage("status").stdout)


class ReadOnlyTests(HomeTestCase):

    def test_list_prints_ids_and_total(self):
        self.write_rules("## 段落\n[R001] one\n[R002] two\n")
        result = self.manage("list")
        self.assertIn("R001", result.stdout)
        self.assertIn("2 rules", result.stdout)

    def test_status_reports_counts_and_paths(self):
        self.write_rules("[R001] one\n[R002] two\n")
        result = self.manage("status")
        self.assertIn("enabled:          yes", result.stdout)
        self.assertIn("rules:            2", result.stdout)
        self.assertIn(str(self.rules_file), result.stdout)

    def test_status_json_is_parseable(self):
        self.write_rules("[R001] one\n")
        payload = json.loads(self.manage("status", "--json").stdout)
        self.assertEqual(payload["rule_count"], 1)
        self.assertTrue(payload["rules_file_exists"])
        self.assertTrue(payload["enabled"])

    def test_status_reports_missing_rules_file(self):
        result = self.manage("status")
        self.assertIn("(missing)", result.stdout)

    def test_status_surfaces_a_corrupt_config(self):
        self.write_json("config.json", "{broken")
        result = self.manage("status")
        self.assertIn("config problem", result.stdout)

    def test_list_reports_unnumbered_rules(self):
        self.write_rules("plain rule\n")
        result = self.manage("status")
        self.assertIn("1 rules have no [R###] id", result.stdout)


class SwitchTests(HomeTestCase):

    def test_off_then_on(self):
        self.assertTrue(self.manage("off").stdout)
        self.assertFalse(json.loads(self.config_file.read_text(encoding="utf-8"))["enabled"])
        self.manage("on")
        self.assertTrue(json.loads(self.config_file.read_text(encoding="utf-8"))["enabled"])

    def test_repeated_switch_says_already(self):
        self.manage("off")
        self.assertIn("already off", self.manage("off").stdout)


class RollbackTests(HomeTestCase):

    def test_rollback_restores_the_previous_version(self):
        self.write_rules("[R001] original\n")
        self.manage("add", "added")
        self.assertIn("added", self.rules_text())
        self.manage("rollback")
        self.assertEqual(self.rules_text(), "[R001] original\n")

    def test_rollback_saves_the_state_it_replaced(self):
        self.write_rules("[R001] v1\n")
        self.manage("add", "v2")
        before = set(path.name for path in self.history_dir.glob("*.txt"))
        self.manage("rollback")
        after = set(path.name for path in self.history_dir.glob("*.txt"))
        self.assertEqual(len(after - before), 1)
        newest = sorted(after - before)[0]
        self.assertIn("pre-rollback", newest)

    def test_rollback_list_shows_snapshots(self):
        self.write_rules("[R001] v1\n")
        self.manage("add", "v2")
        result = self.manage("rollback", "--list")
        self.assertIn("_add.txt", result.stdout)

    def test_rollback_without_history_fails(self):
        self.manage("rollback", expect=1)

    def test_rollback_also_prunes_history(self):
        self.write_json("config.json", {"history_limit": 2})
        self.write_rules("[R001] v1\n")
        self.manage("add", "v2")
        self.manage("add", "v3")
        self.manage("rollback")
        self.manage("rollback")
        self.assertLessEqual(len(list(self.history_dir.glob("*.txt"))), 2)

    def test_rollback_to_rejects_parent_paths(self):
        self.write_rules("[R001] v1\n")
        self.manage("add", "v2")
        result = self.manage("rollback", "--to", "../config.json", expect=1)
        self.assertIn("history", result.stderr)
        self.assertIn("v2", self.rules_text())

    def test_rollback_to_rejects_absolute_paths(self):
        self.write_rules("[R001] v1\n")
        self.manage("add", "v2")
        result = self.manage("rollback", "--to", "C:/Windows/win.ini", expect=1)
        self.assertIn("history", result.stderr)
        self.assertIn("v2", self.rules_text())


class NormalizeTests(HomeTestCase):

    def test_normalize_numbers_hand_typed_rules(self):
        self.write_rules("## 段落\n第一条\n第二条\n")
        self.manage("normalize")
        self.assertEqual(self.rules_text(), "## 段落\n[R001] 第一条\n[R002] 第二条\n")

    def test_normalize_does_not_reuse_a_deleted_id(self):
        self.write_rules("[R001] one\n")
        self.manage("remove", "R001")
        self.write_rules("plain rule\n")
        self.manage("normalize")
        self.assertIn("[R002] plain rule", self.rules_text())

    def test_add_does_not_renumber_hand_typed_lines(self):
        self.write_rules("第一条\n")
        self.manage("add", "第二条")
        self.assertEqual(self.rules_text(), "第一条\n[R001] 第二条\n")

    def test_remove_duplicate_ids_deletes_once(self):
        self.write_rules("[R001] one\n[R002] two\n")
        self.manage("remove", "R001", "R001")
        self.assertEqual(self.rules_text(), "[R002] two\n")

    def test_status_reports_injection_size(self):
        self.write_rules("[R001] one\n")
        payload = json.loads(self.manage("status", "--json").stdout)
        self.assertGreater(payload["injected_chars"], payload["rules_file_chars"])


if __name__ == "__main__":
    unittest.main()
