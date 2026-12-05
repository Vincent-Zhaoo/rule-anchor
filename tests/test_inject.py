"""Tests for inject.py, the UserPromptSubmit hook."""

import json
import shutil
import subprocess
import unittest

from tests.support import HomeTestCase, SCRIPTS

import rulelib


class InjectTests(HomeTestCase):

    def test_injects_every_rule_with_a_header(self):
        self.write_rules("[R001] 用标准词\n[R002] 先说事实\n")
        context = self.injected_context()
        self.assertIn("[rule-anchor]", context)
        self.assertIn("用标准词", context)
        self.assertIn("先说事实", context)

    def test_ids_stay_out_of_the_injected_text(self):
        self.write_rules("## 用词\n[R001] 用标准词\n")
        context = self.injected_context()
        self.assertNotIn("R001", context)
        self.assertIn("## 用词", context)

    def test_output_is_valid_hook_json(self):
        self.write_rules("[R001] one\n")
        payload = json.loads(self.inject().stdout)
        self.assertEqual(payload["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")

    def test_comments_and_blank_lines_are_not_injected(self):
        self.write_rules("; internal note\n[R001] one\n\n\n[R002] two\n")
        context = self.injected_context()
        self.assertNotIn("internal note", context)
        self.assertNotIn("\n\n\n", context)

    def test_silent_when_disabled(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", {"enabled": False})
        self.assertEqual(self.inject().stdout.strip(), "")
        self.assertEqual(self.last_state().get("skipped"), "disabled")

    def test_silent_when_the_rule_file_has_no_rules(self):
        self.write_rules("; nothing yet\n")
        self.assertEqual(self.inject().stdout.strip(), "")
        self.assertEqual(self.last_state().get("skipped"), "empty")

    def test_missing_rule_file_is_reported_to_the_model(self):
        self.assertFalse(self.rules_file.exists())
        context = self.injected_context()
        self.assertIn("rules.txt is missing", context)
        self.assertFalse(self.last_state().get("ok"))

    def test_corrupt_config_still_injects_and_says_why(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", "{broken")
        context = self.injected_context()
        self.assertIn("config.json problem", context)
        self.assertIn("one", context)

    def test_over_the_token_budget_drops_the_tail_and_names_it(self):
        rules = "".join("[R%03d] rule %d %s\n" % (i, i, "x" * 20) for i in range(1, 21))
        self.write_rules(rules)
        self.write_json("config.json", {"max_tokens": 200})
        context = self.injected_context()
        self.assertIn("left out", context)
        state = self.last_state()
        self.assertTrue(state["over_budget"])
        self.assertGreater(state["rules_omitted"], 0)
        self.assertLess(state["rules"], 20)

    def test_the_injected_text_stays_within_the_token_limit(self):
        rules = "".join("[R%03d] rule %d %s\n" % (i, i, "x" * 20) for i in range(1, 21))
        self.write_rules(rules)
        self.write_json("config.json", {"max_tokens": 200})
        context = self.injected_context()
        self.assertLessEqual(rulelib.measure(context)["tokens"], 200)

    def test_over_the_character_budget_also_truncates(self):
        rules = "".join("[R%03d] rule %d %s\n" % (i, i, "x" * 60) for i in range(1, 11))
        self.write_rules(rules)
        self.write_json("config.json", {"max_chars": 400})
        context = self.injected_context()
        self.assertIn("left out", context)
        self.assertLessEqual(len(context), 400)

    def test_a_rule_set_that_fits_is_injected_whole(self):
        self.write_rules("[R001] one\n[R002] two\n")
        context = self.injected_context()
        self.assertNotIn("left out", context)
        self.assertFalse(self.last_state()["over_budget"])

    def test_state_records_the_session_id(self):
        self.write_rules("[R001] one\n")
        self.inject(payload=json.dumps({"prompt": "hello", "session_id": "abc123def"}))
        self.assertEqual(self.last_state()["session_id"], "abc123def")

    def test_state_records_the_token_count_and_method(self):
        self.write_rules("[R001] 用标准词\n")
        self.inject()
        state = self.last_state()
        self.assertGreater(state["tokens"], 0)
        self.assertIn(state["token_method"], ("estimate", "tiktoken:o200k_base",
                                              "tiktoken:cl100k_base"))

    def test_chinese_language_wrapper(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", {"lang": "zh"})
        self.assertIn("用户自己维护的长期规则", self.injected_context())

    def test_the_same_prompt_twice_injects_twice(self):
        self.write_rules("[R001] one\n")
        first = self.inject(prompt="same prompt")
        self.assertTrue(first.stdout.strip())
        second = self.inject(prompt="same prompt")
        self.assertTrue(second.stdout.strip())

    def test_a_new_prompt_right_after_injects_again(self):
        self.write_rules("[R001] one\n")
        self.assertTrue(self.inject(prompt="first").stdout.strip())
        self.assertTrue(self.inject(prompt="second").stdout.strip())

    def test_state_records_only_the_last_turn(self):
        self.write_rules("[R001] one\n")
        self.inject(prompt="first")
        self.inject(prompt="second")
        state = self.last_state()
        self.assertTrue(state["ok"])
        self.assertEqual(state["rules"], 1)
        self.assertNotIn("turn", state)

    def test_editing_the_file_takes_effect_on_the_next_turn(self):
        self.write_rules("[R001] old text\n")
        self.assertIn("old text", self.injected_context(prompt="turn one"))
        self.write_rules("[R001] new text\n")
        context = self.injected_context(prompt="turn two")
        self.assertIn("new text", context)
        self.assertNotIn("old text", context)

    def test_garbage_stdin_does_not_stop_the_injection(self):
        self.write_rules("[R001] one\n")
        result = self.inject(payload="this is not json")
        self.assertIn("one", result.stdout)

    def test_empty_stdin_does_not_stop_the_injection(self):
        self.write_rules("[R001] one\n")
        result = self.inject(payload="")
        self.assertIn("one", result.stdout)


class WrapperTests(HomeTestCase):
    """hooks/hooks.json points at launcher.sh, which picks a working interpreter."""

    def launcher(self):
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash is not available")
        return [bash, str(SCRIPTS / "launcher.sh"), "--hook", str(SCRIPTS / "inject.py")]

    def test_the_launcher_injects_through_a_working_interpreter(self):
        self.write_rules("[R001] 用标准词\n")
        completed = subprocess.run(
            self.launcher(), input=json.dumps({"prompt": "hello"}),
            capture_output=True, text=True, encoding="utf-8", env=self.env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertIn("用标准词", payload["hookSpecificOutput"]["additionalContext"])

    def test_the_launcher_is_silent_when_injection_is_off(self):
        self.write_rules("[R001] one\n")
        self.write_json("config.json", {"enabled": False})
        completed = subprocess.run(
            self.launcher(), input=json.dumps({"prompt": "hello"}),
            capture_output=True, text=True, encoding="utf-8", env=self.env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout.strip(), "")


class AwkwardPathTests(HomeTestCase):
    """A home directory with spaces and non-ASCII characters must work."""

    home_name = "规则 锚点 rule anchor"

    def test_injects_and_writes_state_from_an_awkward_path(self):
        self.write_rules("[R001] 用标准词\n")
        self.assertIn("用标准词", self.injected_context())
        self.assertTrue((self.home / "last_inject.json").exists())


if __name__ == "__main__":
    unittest.main()
