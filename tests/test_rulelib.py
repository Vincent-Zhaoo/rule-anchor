"""Unit tests for rulelib: parsing, rendering, ids, snapshots."""

import os
import unittest
from unittest import mock

from tests.support import HomeTestCase  # noqa: F401  (puts scripts/ on sys.path)

import rulelib


class ParseTests(unittest.TestCase):

    def test_classifies_every_line_kind(self):
        text = (
            "; a comment\n"
            "\n"
            "## 用词\n"
            "[R001] 用标准词\n"
            "没有编号的一条\n"
        )
        entries = rulelib.parse_rules(text)
        kinds = [entry.kind for entry in entries]
        self.assertEqual(kinds, ["comment", "blank", "heading", "rule", "rule"])
        self.assertEqual(entries[3].rule_id, "R001")
        self.assertEqual(entries[3].text, "用标准词")
        self.assertIsNone(entries[4].rule_id)
        self.assertEqual(entries[4].text, "没有编号的一条")

    def test_lowercase_id_is_normalised(self):
        entries = rulelib.parse_rules("[r007] something\n")
        self.assertEqual(entries[0].rule_id, "R007")

    def test_render_round_trip_keeps_ids_headings_and_order(self):
        text = "## 段落\n[R002] 第二条\n[R001] 第一条\n"
        self.assertEqual(rulelib.render_entries(rulelib.parse_rules(text)), text)

    def test_render_drops_trailing_blank_lines(self):
        text = "[R001] one\n\n\n"
        self.assertEqual(rulelib.render_entries(rulelib.parse_rules(text)), "[R001] one\n")

    def test_rule_entries_ignores_blank_and_comment(self):
        entries = rulelib.parse_rules("; note\n\n## H\n[R001] x\n")
        self.assertEqual([entry.text for entry in rulelib.rule_entries(entries)], ["x"])

    def test_next_id_starts_at_one_and_skips_gaps(self):
        self.assertEqual(rulelib.next_rule_id(rulelib.parse_rules("")), "R001")
        self.assertEqual(rulelib.next_rule_id(rulelib.parse_rules("[R001] a\n[R009] b\n")), "R010")

    def test_normalize_keeps_existing_ids_and_numbers_the_rest(self):
        text = "[R001] first\nplain one\n## H\nplain two\n"
        new_text, changed = rulelib.normalize_text(text)
        self.assertTrue(changed)
        self.assertEqual(new_text, "[R001] first\n[R002] plain one\n## H\n[R003] plain two\n")

    def test_normalize_is_idempotent(self):
        text = "[R001] first\n[R002] second\n"
        self.assertEqual(rulelib.normalize_text(text), (text, False))


class MeasurementTests(unittest.TestCase):

    def test_estimate_counts_chinese_at_point_six(self):
        self.assertEqual(rulelib.estimate_tokens(""), 0)
        self.assertEqual(rulelib.estimate_tokens("中文"), 2)
        self.assertEqual(rulelib.estimate_tokens("abcd"), 1)

    def test_measure_returns_chars_tokens_and_method(self):
        result = rulelib.measure("中文")
        self.assertEqual(result["chars"], 2)
        self.assertGreaterEqual(result["tokens"], 1)
        self.assertTrue(result["token_method"].startswith(("estimate", "tiktoken")))

    def test_both_limits_are_checked(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["max_tokens"] = 5
        config["max_chars"] = 100
        self.assertTrue(rulelib.within_budget({"chars": 10, "tokens": 5}, config))
        self.assertFalse(rulelib.within_budget({"chars": 10, "tokens": 6}, config))
        self.assertFalse(rulelib.within_budget({"chars": 101, "tokens": 1}, config))


class IdTests(unittest.TestCase):

    def test_duplicate_ids_are_reported_with_line_numbers(self):
        entries = rulelib.parse_rules("[R001] one\n[R002] two\n[R001] three\n")
        self.assertEqual(rulelib.duplicate_rule_ids(entries), [("R001", [1, 3])])

    def test_unique_ids_report_nothing(self):
        entries = rulelib.parse_rules("[R001] one\nplain\n")
        self.assertEqual(rulelib.duplicate_rule_ids(entries), [])

    def test_next_id_respects_the_floor(self):
        entries = rulelib.parse_rules("[R001] one\n")
        self.assertEqual(rulelib.next_rule_id(entries, 5), "R005")


class PriceTests(unittest.TestCase):

    def test_a_configured_price_overrides_the_table(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "anything"
        config["input_price"] = 3.0
        config["cached_input_price"] = 0.3
        self.assertEqual(rulelib.price_for(config)[1:], (3.0, 0.3, "$", "config"))

    def test_a_known_model_uses_the_table(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "deepseek-flash[1m]"
        price = rulelib.price_for(config)
        self.assertEqual(price[1], 0.30)
        self.assertEqual(price[2], 0.006)
        self.assertEqual(price[3], "$")

    def test_the_more_specific_pattern_wins(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "gemini-3.5-flash-lite-001"
        self.assertEqual(rulelib.price_for(config)[1], 0.30)
        config["model"] = "gemini-3.5-flash-001"
        self.assertEqual(rulelib.price_for(config)[1], 1.50)

    def test_gemini_4_is_priced(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "gemini-4-argon-001"
        self.assertEqual(rulelib.price_for(config)[1], 2.0)
        self.assertEqual(rulelib.price_for(config)[2], 0.10)

    def test_a_hyphenated_claude_id_is_priced(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "claude-haiku-5-5"
        self.assertEqual(rulelib.price_for(config)[1], 0.10)

    def test_an_unknown_model_has_no_price(self):
        config = dict(rulelib.DEFAULT_CONFIG)
        config["model"] = "some-local-model"
        self.assertIsNone(rulelib.price_for(config))


class SnapshotTests(HomeTestCase):

    def test_snapshot_copies_the_current_file_and_prunes(self):
        self.home.mkdir(parents=True, exist_ok=True)
        # The _004 assertion specifically exercises same-second collisions.
        with mock.patch.object(rulelib.time, "strftime", return_value="20261107-120000"):
            for index in range(4):
                self.write_rules("[R001] version %d\n" % index)
                rulelib.snapshot("change")
        snapshots = rulelib.list_snapshots()
        self.assertEqual(len(snapshots), 4)
        self.assertTrue(snapshots[0].name.endswith("change_004.txt"))
        rulelib.prune_history(2)
        self.assertEqual(len(rulelib.list_snapshots()), 2)

    def test_snapshot_of_missing_file_returns_none(self):
        self.assertIsNone(rulelib.snapshot("change"))

    def test_same_second_snapshots_do_not_overwrite(self):
        self.write_rules("[R001] x\n")
        first = rulelib.snapshot("add")
        self.write_rules("[R002] y\n")
        second = rulelib.snapshot("add")
        self.assertNotEqual(first.name, second.name)
        # The newer snapshot must sort first even when both share a timestamp.
        self.assertEqual(rulelib.list_snapshots()[0].name, second.name)

    def test_bom_is_stripped_when_reading(self):
        path = self.rules_file
        path.write_bytes("\ufeff[R001] first\n".encode("utf-8"))
        text, error = rulelib.read_rules_text()
        self.assertIsNone(error)
        self.assertFalse(text.startswith("\ufeff"))
        entries = rulelib.parse_rules(text)
        self.assertEqual(entries[0].rule_id, "R001")

    def test_read_state_tolerates_a_broken_file(self):
        (self.home / "last_inject.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(rulelib.read_state(), {})


class ConfigTests(HomeTestCase):

    def test_defaults_when_file_is_missing(self):
        config, problems = rulelib.load_config()
        self.assertEqual(problems, [])
        self.assertTrue(config["enabled"])
        self.assertEqual(config["max_chars"], rulelib.DEFAULT_CONFIG["max_chars"])

    def test_invalid_values_fall_back_with_a_problem(self):
        self.write_json("config.json", {"enabled": "yes", "lang": "fr", "max_chars": -3})
        config, problems = rulelib.load_config()
        self.assertEqual(len(problems), 3)
        self.assertTrue(config["enabled"])
        self.assertEqual(config["lang"], "en")

    def test_save_config_round_trip(self):
        config, _ = rulelib.load_config()
        config["enabled"] = False
        rulelib.save_config(config)
        self.assertFalse(rulelib.load_config()[0]["enabled"])


if __name__ == "__main__":
    unittest.main()
